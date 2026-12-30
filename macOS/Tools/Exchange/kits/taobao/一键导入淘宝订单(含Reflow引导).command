#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — Taobao / Tmall Offline Order Importer (with Reflow guide)
# Saves user-provided CSV/XLSX/JSON/JSONL/TXT exports into ~/Documents/Oddot-Imports/taobao/

CONNECTOR_ID="taobao"
IMPORTS_ROOT="$HOME/Documents/Oddot-Imports"
DEST_DIR="$IMPORTS_ROOT/$CONNECTOR_ID"
TAOBAO_URL="https://buyertrade.taobao.com/trade/itemlist/list_bought_items.htm"
REFLOW_URL="https://github.com/FaustDream/Reflow"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAX_BYTES=67108864

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-file-or-folder-path]"
  echo "Stages local Taobao/Tmall order exports (.json/.jsonl/.csv/.xlsx/.txt) into $DEST_DIR."
  exit 0
fi

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$DEST_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
if [[ -L "$IMPORTS_ROOT" ]]; then
  echo "安全拦截：导入根目录不能是软链接 / Security check: $IMPORTS_ROOT cannot be a symlink." >&2
  exit 1
fi
if [[ -e "$IMPORTS_ROOT" && ! -d "$IMPORTS_ROOT" ]]; then
  echo "安全拦截：导入根目录路径不是文件夹 / Security check: $IMPORTS_ROOT is not a directory." >&2
  exit 1
fi
if [[ -L "$DEST_DIR" ]]; then
  echo "安全拦截：目标导入目录不能是软链接 / Security check: $DEST_DIR cannot be a symlink." >&2
  exit 1
fi
if [[ -e "$DEST_DIR" && ! -d "$DEST_DIR" ]]; then
  echo "安全拦截：目标导入路径不是文件夹 / Security check: $DEST_DIR is not a directory." >&2
  exit 1
fi

mkdir -p "$DEST_DIR"
chmod 700 "$DEST_DIR"

clean_path() {
  local raw="${1:-}"
  raw="${raw#"${raw%%[![:space:]]*}"}"
  raw="${raw%"${raw##*[![:space:]]}"}"
  if [[ "$raw" == \'*\' && ${#raw} -ge 2 ]]; then
    raw="${raw#\'}"
    raw="${raw%\'}"
  elif [[ "$raw" == \"*\" && ${#raw} -ge 2 ]]; then
    raw="${raw#\"}"
    raw="${raw%\"}"
  else
    local out="" i=0 len=${#raw} ch next
    while (( i < len )); do
      ch="${raw:i:1}"
      if [[ "$ch" == "\\" && $((i + 1)) -lt $len ]]; then
        next="${raw:i+1:1}"
        out+="$next"
        i=$((i + 2))
      else
        out+="$ch"
        i=$((i + 1))
      fi
    done
    raw="$out"
  fi
  if [[ "$raw" == "~" ]]; then
    raw="$HOME"
  elif [[ "$raw" == "~/"* ]]; then
    raw="$HOME/${raw:2}"
  fi
  printf '%s' "$raw"
}

is_allowed_ext() {
  local ext
  ext="$(printf '%s' "${1##*.}" | tr '[:upper:]' '[:lower:]')"
  case "$ext" in
    json|jsonl|ndjson|csv|xlsx|txt) return 0 ;;
    *) return 1 ;;
  esac
}

copy_one_file() {
  local src="$1"
  if [[ -L "$src" ]]; then
    echo "安全拦截：拒绝软链接文件 / Security check: symlinks are rejected ($src)"
    return 1
  fi
  if [[ ! -f "$src" ]]; then
    echo "错误：未找到有效文件 / File not found: $src"
    return 1
  fi
  if ! is_allowed_ext "$src"; then
    echo "格式不支持（仅支持 .json/.jsonl/.csv/.xlsx/.txt）：$src"
    return 1
  fi
  local sz
  sz="$(stat -f%z "$src" 2>/dev/null || stat -c%s -- "$src")"
  if (( sz > MAX_BYTES )); then
    echo "安全拦截：单文件超过 64 MiB 上限 / Exceeds 64 MiB cap: $src"
    return 1
  fi
  local base dest tmp src_dir dest_real
  base="$(basename "$src")"
  dest="$DEST_DIR/$base"
  if [[ -L "$dest" ]]; then
    echo "安全拦截：目标路径为软链接，拒绝覆盖：$dest" >&2
    return 1
  fi
  if [[ -e "$dest" && "$src" -ef "$dest" ]]; then
    echo "  已在目标目录中，跳过重复复制 / Already in target folder: $dest"
    return 2
  fi
  src_dir="$(cd "$(dirname "$src")" && pwd -P)"
  dest_real="$(cd "$DEST_DIR" && pwd -P)"
  if [[ "$src_dir" == "$dest_real" || "$src_dir" == "$dest_real/"* ]]; then
    echo "  已在目标目录中，跳过重复复制 / Already inside target folder: $src"
    return 2
  fi
  if [[ -e "$dest" ]]; then
    dest="$DEST_DIR/$(date +%Y%m%d-%H%M%S)-$base"
  fi
  tmp="${dest}.tmp.$$"
  cp -p "$src" "$tmp"
  chmod 600 "$tmp"
  mv -f "$tmp" "$dest"
  echo "  已导入 / Imported: $dest"
  return 0
}

stage_target() {
  local raw_in="$1"
  local src
  src="$(clean_path "$raw_in")"
  if [[ -z "$src" || ! -e "$src" ]]; then
    echo "未找到文件或文件夹 / Path not found: $src" >&2
    return 1
  fi
  if [[ -L "$src" ]]; then
    echo "安全拦截：奇异点拒绝软链接 / Symlinks are rejected." >&2
    return 1
  fi
  local copied=0
  local already=0
  local rc=0
  if [[ -d "$src" ]]; then
    while IFS= read -r -d '' f; do
      rc=0
      copy_one_file "$f" || rc=$?
      if (( rc == 0 )); then
        copied=$((copied + 1))
      elif (( rc == 2 )); then
        already=$((already + 1))
      fi
    done < <(find "$src" -maxdepth 2 -type f ! -type l \
      \( -iname '*.json' -o -iname '*.jsonl' -o -iname '*.ndjson' -o -iname '*.csv' -o -iname '*.xlsx' -o -iname '*.txt' \) -print0)
  else
    rc=0
    copy_one_file "$src" || rc=$?
    if (( rc == 0 )); then
      copied=1
    elif (( rc == 2 )); then
      already=1
    fi
  fi
  if (( copied > 0 || already > 0 )); then
    if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
      printf '%s' "$DEST_DIR" | pbcopy || true
    fi
    echo ""
    echo "======================================================================"
    if (( copied > 0 )); then
      echo "  已成功整理 $copied 个淘宝订单文件 / Staged $copied file(s)!"
    else
      echo "  目录中已有 $already 个就绪文件（已跳过重复复制）/ $already file(s) already staged."
    fi
    echo "  目录 / Folder: $DEST_DIR"
    echo "  （目录路径已复制到剪贴板 / Folder path copied to clipboard）"
    echo "======================================================================"
    echo "下一步在奇异点 Oddot 中："
    echo "  1. 打开奇异点「淘宝 / 天猫订单」详情页（已自动检测导入目录，或点「自动检测导入目录」）；"
    echo "  2. 点「连接并同步」（纯离线解析，无需登录淘宝账号）。"
    return 0
  else
    echo "未找到或未复制任何符合格式的淘宝订单文件（支持 .json/.jsonl/.csv/.xlsx/.txt）。/ No supported files matched." >&2
    return 1
  fi
}

scan_downloads() {
  local candidate=""
  if [[ -d "$HOME/Downloads" ]]; then
    candidate="$(
      find "$HOME/Downloads" -maxdepth 2 -type f ! -type l \
        \( -iname '*taobao*' -o -iname '*tmall*' -o -iname '*reflow*' -o -iname '*淘宝*' -o -iname '*天猫*' \) \
        \( -iname '*.json' -o -iname '*.jsonl' -o -iname '*.csv' -o -iname '*.xlsx' -o -iname '*.txt' \) \
        -print0 2>/dev/null \
      | xargs -0 ls -t 2>/dev/null | head -n 1 || true
    )"
  fi
  printf '%s' "$candidate"
}

if [[ -n "${1:-}" ]]; then
  stage_target "$1"
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 淘宝 / 天猫订单 一键导入助手（含 Reflow 引导）
  Oddot One-Click Importer · Taobao / Tmall Orders (Offline Only)
======================================================================
BANNER
echo ""
echo "隐私与安全说明 / Privacy & Safety:"
echo "  - 100% 本地离线整理：不登录淘宝、不读取 Cookie、不抓包、零封号风险。"
echo "  - 兼容手工表格 (.csv/.xlsx) 及第三方开源工具 FaustDream/Reflow 导出的 JSON。"
echo "  - 提示：Reflow 为独立第三方开源项目，在奇异点之外由你自主选择运行。"
echo "  - Target folder: $DEST_DIR"
echo ""

FOUND="$(scan_downloads)"
if [[ -n "$FOUND" ]]; then
  echo "检测到「下载」目录中的近期淘宝导出文件："
  echo "  $FOUND"
  echo ""
fi

while true; do
  echo "请选择操作 / Choose an action:"
  echo "  [1] 拖入本地淘宝导出文件或文件夹 (.csv/.xlsx/.json/.jsonl/.txt)"
  echo "      Drag & drop a local Taobao export file or folder"
  if [[ -n "$FOUND" ]]; then
    echo "  [2] 直接导入上方检测到的下载文件"
    echo "      Import the detected file from ~/Downloads"
  else
    echo "  [2] 打开淘宝网页端「已买到的宝贝」"
    echo "      Open Taobao Bought Items page in browser"
  fi
  echo "  [3] 查看第三方开源导出工具 FaustDream/Reflow（GitHub）"
  echo "      Open third-party open-source exporter FaustDream/Reflow"
  echo "  [4] 复制内置示例 sample-taobao.json 立即体验离线解析"
  echo "      Copy sample-taobao.json to preview offline parsing"
  echo "  [0] 退出 / Exit"
  echo ""
  read -r -p "请输入选项 [0-4]: " CHOICE || break
  case "${CHOICE:-0}" in
    1)
      read -r -p "请将导出文件或文件夹拖到此窗口并按回车 / Drag path here: " USER_PATH || true
      stage_target "$USER_PATH" || true
      ;;
    2)
      if [[ -n "$FOUND" ]]; then
        stage_target "$FOUND" || true
      else
        open "$TAOBAO_URL" 2>/dev/null || true
        echo "已在浏览器打开淘宝订单页：$TAOBAO_URL"
      fi
      ;;
    3)
      echo "第三方免责声明：FaustDream/Reflow 为社区开源项目，与奇异点无隶属关系，请核对代码与平台规则。"
      open "$REFLOW_URL" 2>/dev/null || true
      ;;
    4)
      stage_target "$SCRIPT_DIR/sample-taobao.json" || true
      ;;
    0)
      echo "已退出。/ Bye."
      break
      ;;
    *)
      echo "无效选项，请输入 0-4。"
      ;;
  esac
  echo ""
done

pause_if_tty
