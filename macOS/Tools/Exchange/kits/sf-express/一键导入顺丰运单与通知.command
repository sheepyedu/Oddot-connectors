#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — SF Express Offline Waybill & Notice Importer
# Saves clipboard SMS/waybills (pbpaste) or a dropped file into ~/Documents/Oddot-Imports/sf-express/

CONNECTOR_ID="sf-express"
IMPORTS_ROOT="$HOME/Documents/Oddot-Imports"
DEST_DIR="$IMPORTS_ROOT/$CONNECTOR_ID"
SF_PORTAL="https://www.sf-express.com/chn/sc/waybill"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAX_BYTES=$((64 * 1024 * 1024))
MAX_CLIP_BYTES=$((1024 * 1024))

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-path-to-file.json|.jsonl|.csv|.txt]"
  echo "Imports SF Express waybills or SMS notifications into $DEST_DIR for Oddot."
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 顺丰速运运单与通知 一键导入助手
  Oddot One-Click Importer for SF Express (Offline Local Parser)
======================================================================
BANNER
echo ""
echo "说明 / Info:"
echo "  - 纯本地离线整理顺丰运单号（SF 开头）及寄件/派送/签收通知，零抓包、不联网。"
echo "  - 奇异点会自动脱敏手机号（138****8000），按运单号合并去重。"
echo "  - Target folder: $DEST_DIR"
echo ""

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

# Security guard: reject symlinks on imports root or target dir BEFORE mkdir/chmod
if [[ -L "$HOME/Documents/Oddot-Imports" || -L "$DEST_DIR" ]]; then
  echo "安全拦截：导入目录或其父目录为软链接（symlink），已中止以防越权写入。"
  exit 1
fi
if [[ -e "$IMPORTS_ROOT" && ! -d "$IMPORTS_ROOT" ]]; then
  echo "错误：$IMPORTS_ROOT 已存在但不是目录。"
  exit 1
fi
if [[ -e "$DEST_DIR" && ! -d "$DEST_DIR" ]]; then
  echo "错误：$DEST_DIR 已存在但不是目录。"
  exit 1
fi

mkdir -p "$DEST_DIR"
chmod 700 "$DEST_DIR"

unescape_terminal_path() {
  local p="$1"
  p="$(printf '%s' "$p" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e "s/^'//" -e "s/'$//" -e 's/^"//' -e 's/"$//')"
  p="$(printf '%s' "$p" | sed -e 's/\\ / /g' -e 's/\\(/(/g' -e 's/\\)/)/g' -e 's/\\\[/[/g' -e 's/\\\]/]/g')"
  printf '%s' "$p"
}

import_local_file() {
  local src_file
  src_file="$(unescape_terminal_path "$1")"

  if [[ -z "$src_file" || ! -e "$src_file" ]]; then
    echo "错误：未找到文件：$src_file"
    return 1
  fi
  if [[ -L "$src_file" ]]; then
    echo "安全拦截：奇异点拒绝软链接文件（symlink），请选择真实文件。"
    return 1
  fi
  if [[ ! -f "$src_file" ]]; then
    echo "错误：请选择单个 .json / .jsonl / .csv / .txt 文件。"
    return 1
  fi

  local file_size
  file_size="$(stat -f%z "$src_file" 2>/dev/null || wc -c < "$src_file" | tr -d '[:space:]')"
  if [[ "$file_size" -gt "$MAX_BYTES" ]]; then
    echo "安全拦截：文件超过 64 MiB 大小限制。"
    return 1
  fi

  local ext="${src_file##*.}"
  local ext_lower
  ext_lower="$(printf '%s' "$ext" | tr '[:upper:]' '[:lower:]')"
  case "$ext_lower" in
    json|jsonl|ndjson|csv|txt) ;;
    *)
      echo "错误：不支持的格式 .${ext_lower}（支持 .json / .jsonl / .csv / .txt）。"
      return 1
      ;;
  esac

  local base_name stem ext_part dest_file
  base_name="$(basename "$src_file")"
  stem="${base_name%.*}"
  ext_part="${base_name##*.}"
  dest_file="$DEST_DIR/$base_name"

  if [[ -L "$dest_file" ]]; then
    echo "安全拦截：目标路径存在软链接文件，已中止导入。"
    return 1
  fi
  if [[ -e "$dest_file" ]]; then
    local stamp idx=1
    stamp="$(date +%Y%m%d-%H%M%S)"
    dest_file="$DEST_DIR/${stem}-${stamp}.${ext_part}"
    while [[ -e "$dest_file" || -L "$dest_file" ]]; do
      dest_file="$DEST_DIR/${stem}-${stamp}-${idx}.${ext_part}"
      idx=$((idx + 1))
    done
    echo "提示：目录中已存在同名文件，已自动另存为 $(basename "$dest_file") 以避免覆盖。"
  fi

  local tmp_file="$dest_file.tmp.$$"
  cp -p "$src_file" "$tmp_file"
  chmod 600 "$tmp_file"
  mv -n "$tmp_file" "$dest_file"
  IMPORTED_PATH="$dest_file"
  return 0
}

import_from_clipboard() {
  if ! command -v pbpaste >/dev/null 2>&1; then
    echo "错误：当前系统未检测到 pbpaste 命令。"
    return 1
  fi
  local stamp dest_file tmp_file idx=1
  stamp="$(date +%Y%m%d-%H%M%S)"
  dest_file="$DEST_DIR/sf-clipboard-$stamp.txt"
  while [[ -e "$dest_file" || -L "$dest_file" ]]; do
    dest_file="$DEST_DIR/sf-clipboard-${stamp}-${idx}.txt"
    idx=$((idx + 1))
  done
  tmp_file="$dest_file.tmp.$$"

  pbpaste | head -c $((MAX_CLIP_BYTES + 1)) > "$tmp_file" || true
  local clip_bytes
  clip_bytes="$(wc -c < "$tmp_file" | tr -d '[:space:]')"
  if [[ "$clip_bytes" -gt "$MAX_CLIP_BYTES" ]]; then
    rm -f "$tmp_file"
    echo "安全拦截：剪贴板内容超过 1 MiB 上限，请分段复制或改用本地文件导入。"
    return 1
  fi
  if [[ ! -s "$tmp_file" ]] || ! grep -q '[^[:space:]]' "$tmp_file"; then
    rm -f "$tmp_file"
    echo "剪贴板为空：请先复制顺丰运单号（如 SF1608...）或顺丰短信，再重试。"
    return 1
  fi

  chmod 600 "$tmp_file"
  mv -n "$tmp_file" "$dest_file"
  IMPORTED_PATH="$dest_file"
  return 0
}

IMPORTED_PATH=""

if [[ -n "${1:-}" ]]; then
  if ! import_local_file "$1"; then
    pause_if_tty
    exit 1
  fi
else
  echo "请选择导入方式 / Choose an option:"
  echo "  [1] 一键从剪贴板导入刚复制的顺丰运单号或短信（推荐 / Paste via pbpaste）"
  echo "  [2] 拖入本地运单/通知文件（.json / .jsonl / .csv / .txt）"
  echo "  [3] 复制内置示例 sample-sf-express.json 体验离线解析"
  echo "  [4] 在浏览器打开顺丰速运官方查件页"
  echo ""
  if ! read -r -p "请选择 [1/2/3/4]（默认 1）: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    1)
      if ! import_from_clipboard; then
        pause_if_tty
        exit 1
      fi
      ;;
    2)
      read -r -p "请将文件拖到此窗口并按回车 / Drag file here: " USER_FILE || true
      if ! import_local_file "$USER_FILE"; then
        pause_if_tty
        exit 1
      fi
      ;;
    3)
      if ! import_local_file "$SCRIPT_DIR/sample-sf-express.json"; then
        pause_if_tty
        exit 1
      fi
      ;;
    4)
      open "$SF_PORTAL" 2>/dev/null || true
      echo "已在浏览器打开顺丰官方查件页：$SF_PORTAL"
      pause_if_tty
      exit 0
      ;;
    *)
      echo "已取消 / Cancelled."
      exit 0
      ;;
  esac
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$DEST_DIR" | pbcopy || true
fi

echo ""
echo "======================================================================"
echo "  顺丰运单导入文件已就绪 / Import Ready!"
echo "  本次保存 / Saved file : $IMPORTED_PATH"
echo "  导入目录 / Folder     : $DEST_DIR"
echo "  （目录路径已自动复制到剪贴板 / Folder path copied to clipboard）"
echo "======================================================================"
echo ""
echo "下一步在奇异点 Oddot 中仅需 2 步："
echo "  1. 打开奇异点 →「顺丰速运」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」（纯本地离线，无需密钥）。"
echo ""
pause_if_tty
