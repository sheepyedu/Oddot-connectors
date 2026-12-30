#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — Suning Appliances & Warranty Offline Importer Helper
# Safely stages personal Suning appliance orders, invoices & warranty docs in ~/Documents/Oddot-Imports/suning/

CONNECTOR_ID="suning"
DEST_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
SAMPLE_NAME="sample-suning.json"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAX_BYTES=$((64 * 1024 * 1024))

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-file-or-folder-path]"
  echo "Stages personal Suning appliance orders, invoices & warranties into $DEST_DIR (100% offline)."
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 苏宁家电与保修单 一键离线导入助手
  Oddot One-Click Offline Importer for Suning Appliances & Warranty
======================================================================
BANNER
echo ""
echo "说明 / Info:"
echo "  - 100% 本地离线整理：零账号登录、零联网抓取、零封号风险。"
echo "  - 按（型号 + 订单号）关联订单、电子发票与保修单；"
echo "    缺失保修期或安装日期时一律明标「缺项（待补充凭证）」，绝不臆测补全。"
echo "  - 支持格式 / Formats: .json / .jsonl / .csv / .xlsx / .txt / .md"
echo "  - 目标目录 / Target:  $DEST_DIR"
echo ""

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

BASE_IMPORTS_DIR="$HOME/Documents/Oddot-Imports"
if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$DEST_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为符号链接（symlink），已拒绝写入。"
  exit 1
fi
mkdir -p "$DEST_DIR"
chmod 700 "$DEST_DIR"

unescape_path() {
  local p="$1"
  p="$(printf '%s' "$p" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  if [[ "$p" == \'*\' && ${#p} -ge 2 ]]; then
    p="${p:1:${#p}-2}"
  elif [[ "$p" == \"*\" && ${#p} -ge 2 ]]; then
    p="${p:1:${#p}-2}"
  else
    p="$(printf '%s' "$p" | sed -E 's/\\([] ()[&;'\''",])/\1/g')"
  fi
  printf '%s' "$p"
}

is_supported_ext() {
  local ext="${1##*.}"
  ext="$(printf '%s' "$ext" | tr '[:upper:]' '[:lower:]')"
  case "$ext" in
    json|jsonl|ndjson|csv|xlsx|txt|md|markdown) return 0 ;;
    *) return 1 ;;
  esac
}

stage_file() {
  local src="$1"
  if [[ -L "$src" ]]; then
    echo "安全拦截：跳过符号链接（symlink）：$src"
    return 1
  fi
  if [[ ! -f "$src" ]]; then
    echo "跳过非普通文件：$src"
    return 1
  fi
  if ! is_supported_ext "$src"; then
    echo "跳过不支持的格式：$src"
    return 1
  fi
  local size
  size="$(stat -f%z "$src" 2>/dev/null || stat -c%s "$src" 2>/dev/null || echo 0)"
  if (( size > MAX_BYTES )); then
    echo "安全拦截：文件超过 64 MiB 上限：$src"
    return 1
  fi
  local base stem ext dest n tmp
  base="$(basename "$src")"
  dest="$DEST_DIR/$base"
  if [[ -L "$dest" ]]; then
    echo "安全拦截：目标路径存在符号链接（symlink），拒绝覆盖：$dest"
    return 1
  fi
  if [[ -e "$dest" ]]; then
    if [[ "$src" -ef "$dest" ]]; then
      echo "  [OK] 文件已在目标目录中（跳过重复复制）：$dest"
      return 0
    fi
    stem="${base%.*}"
    ext="${base##*.}"
    n=2
    while true; do
      dest="$DEST_DIR/${stem}-${n}.${ext}"
      if [[ -L "$dest" ]]; then
        n=$((n + 1))
        continue
      fi
      if [[ ! -e "$dest" ]]; then
        break
      fi
      if [[ "$src" -ef "$dest" ]]; then
        echo "  [OK] 文件已在目标目录中（跳过重复复制）：$dest"
        return 0
      fi
      n=$((n + 1))
    done
  fi
  tmp="$dest.tmp.$$"
  cp -p "$src" "$tmp"
  chmod 600 "$tmp"
  mv -f "$tmp" "$dest"
  echo "  [OK] 已归档：$dest"
  return 0
}

find_latest_download() {
  local cand=""
  if [[ -d "$HOME/Downloads" ]]; then
    cand="$(
      find "$HOME/Downloads" -maxdepth 2 -type f ! -type l \
        \( -iname "*suning*" -o -iname "*苏宁*" -o -iname "*保修*" -o -iname "*家电*" \) \
        \( -iname "*.json" -o -iname "*.jsonl" -o -iname "*.csv" -o -iname "*.xlsx" -o -iname "*.txt" -o -iname "*.md" \) \
        -print0 2>/dev/null \
      | xargs -0 ls -t 2>/dev/null | head -n 1 || true
    )"
  fi
  printf '%s' "$cand"
}

SRC_PATH="${1:-}"
COPIED=0

if [[ -z "$SRC_PATH" ]]; then
  CANDIDATE="$(find_latest_download)"
  if [[ -n "$CANDIDATE" ]]; then
    echo "在「下载」文件夹中找到最新的苏宁家电/保修文件："
    echo "  $CANDIDATE"
    echo ""
    if ! read -r -p "直接按回车导入该文件，或输入 m 查看更多选项 [Enter/m]: " PICK; then echo "已退出（无交互输入）。"; exit 0; fi
    if [[ -z "$PICK" ]]; then
      SRC_PATH="$CANDIDATE"
    fi
  fi
fi

if [[ -z "$SRC_PATH" ]]; then
  echo "请选择导入方式 / Choose an option:"
  echo "  [1] 拖入本地苏宁家电订单/发票/保修单文件或文件夹"
  echo "  [2] 复制内置示例文件 ($SAMPLE_NAME) 体验型号关联与缺项检查"
  echo "  [3] 在访达打开目标归档目录 ($DEST_DIR)"
  echo ""
  if ! read -r -p "请输入选项 [1/2/3]: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    1)
      read -r -p "请将文件或文件夹拖到此窗口并按回车 / Drag file or folder here: " SRC_PATH || true
      ;;
    2)
      SRC_PATH="$SCRIPT_DIR/$SAMPLE_NAME"
      ;;
    3)
      if [[ -t 0 && -t 1 ]]; then open "$DEST_DIR" 2>/dev/null || true; fi
      if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
        printf '%s' "$DEST_DIR" | pbcopy || true
      fi
      echo "已打开归档目录并复制路径到剪贴板：$DEST_DIR"
      pause_if_tty
      exit 0
      ;;
    *)
      echo "已取消 / Cancelled."
      exit 0
      ;;
  esac
fi

SRC_PATH="$(unescape_path "$SRC_PATH")"

if [[ -z "$SRC_PATH" || ! -e "$SRC_PATH" ]]; then
  echo "错误：未找到路径：$SRC_PATH"
  pause_if_tty
  exit 1
fi

if [[ -L "$SRC_PATH" ]]; then
  echo "安全拦截：奇异点拒绝软链接（symlink），请选择真实文件或文件夹。"
  pause_if_tty
  exit 1
fi

if [[ -d "$SRC_PATH" ]]; then
  while IFS= read -r -d '' f; do
    if stage_file "$f"; then
      COPIED=$((COPIED + 1))
    fi
  done < <(find "$SRC_PATH" -maxdepth 2 -type f ! -type l -print0 2>/dev/null)
else
  if stage_file "$SRC_PATH"; then
    COPIED=1
  fi
fi

if (( COPIED == 0 )); then
  echo "未导入任何有效文件（支持 .json/.jsonl/.csv/.xlsx/.txt/.md）。"
  pause_if_tty
  exit 1
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$DEST_DIR" | pbcopy || true
fi

echo ""
echo "======================================================================"
echo "  苏宁家电与保修单归档目录已就绪 / Ready ($COPIED file(s) staged)"
echo "  路径 / Path: $DEST_DIR"
echo "  （路径已自动复制到剪贴板 / Path copied to clipboard）"
echo "======================================================================"
echo ""
echo "下一步在奇异点 Oddot 中仅需 2 步："
echo "  1. 打开奇异点 →「苏宁家电与保修单」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」（全程离线，缺失保修字段一目了然）。"
echo ""
pause_if_tty
