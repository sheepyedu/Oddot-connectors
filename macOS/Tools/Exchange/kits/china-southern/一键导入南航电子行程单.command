#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMPORTS_ROOT="$HOME/Documents/Oddot-Imports"
TARGET_DIR="$HOME/Documents/Oddot-Imports/china-southern"

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$TARGET_DIR" ]]; then
  echo "安全拦截：导入目录路径含符号链接 / Symlinked import directory rejected." >&2
  exit 1
fi
mkdir -p "$TARGET_DIR"
chmod 700 "$TARGET_DIR"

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

safe_copy_file() {
  local src="$1"
  local base dst
  if [[ -L "$src" ]]; then
    echo "安全拦截：不允许导入符号链接 / Symlinks are rejected: $src" >&2
    exit 1
  fi
  base="$(basename -- "$src")"
  dst="$TARGET_DIR/$base"
  if [[ -L "$dst" ]]; then
    echo "安全拦截：目标路径为符号链接 / Symlinked destination rejected: $dst" >&2
    exit 1
  fi
  if [[ -e "$dst" && "$src" -ef "$dst" ]]; then
    echo "文件已在导入目录中，跳过重复复制 / Already in import folder: $dst"
    return 0
  fi
  cp -f -- "$src" "$dst"
}

echo "================================================================"
echo "  Oddot · 南方航空电子行程单离线导入助手"
echo "  Oddot · China Southern E-Itinerary Offline Import Helper"
echo "================================================================"
echo ""
echo "说明 / Notice:"
echo "  - 100% 本地离线解析南航出票/改签通知与 784 电子客票行程单 (.eml / .txt / .json / .csv / .xml / .ofd)。"
echo "  - 自动按 (票号尾号, 日期) 对账，校验 784 前缀并显式标记代理出票或国际客票。"
echo ""
echo "导入目录 / Import folder:"
echo "  $TARGET_DIR"
echo ""

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "$TARGET_DIR" >/dev/null 2>&1 || true
fi

echo "请将南航通知或电子行程单文件/文件夹拖入此窗口后回车，"
echo "或直接回车以复制内置示例文件 (sample-china-southern.json):"
echo "(Drop China Southern files/folder here, or press Enter for sample)"
INPUT_PATH=""
if ! read -r -p "> " INPUT_PATH; then echo "已退出（无交互输入）。"; exit 0; fi
INPUT_PATH="$(clean_path "$INPUT_PATH")"

if [[ -z "$INPUT_PATH" ]]; then
  if [[ -f "$SCRIPT_DIR/sample-china-southern.json" && ! -L "$SCRIPT_DIR/sample-china-southern.json" ]]; then
    safe_copy_file "$SCRIPT_DIR/sample-china-southern.json"
    echo "已复制示例行程单到: $TARGET_DIR/sample-china-southern.json"
  else
    echo "未找到示例文件，请直接将行程单放入已打开的目录: $TARGET_DIR"
  fi
else
  if [[ -L "$INPUT_PATH" ]]; then
    echo "安全拦截：不允许导入符号链接 / Symlinks are rejected for safety." >&2
    exit 1
  fi
  if [[ -f "$INPUT_PATH" ]]; then
    safe_copy_file "$INPUT_PATH"
    echo "已安全导入文件到: $TARGET_DIR/$(basename -- "$INPUT_PATH")"
  elif [[ -d "$INPUT_PATH" ]]; then
    count=0
    for f in "$INPUT_PATH"/*; do
      if [[ -f "$f" && ! -L "$f" ]]; then
        case "${f##*.}" in
          eml|EML|txt|TXT|json|JSON|jsonl|JSONL|ndjson|NDJSON|csv|CSV|xml|XML|ofd|OFD)
            safe_copy_file "$f"
            count=$((count + 1))
            ;;
        esac
      fi
    done
    echo "已从目录安全导入 ${count} 份南航通知/行程单到: $TARGET_DIR"
  else
    echo "路径不存在 / Path not found: $INPUT_PATH" >&2
    exit 1
  fi
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$TARGET_DIR" | pbcopy >/dev/null 2>&1 || true
  echo ""
  echo "已将导入目录路径复制到剪贴板 / Folder path copied to clipboard:"
  echo "  $TARGET_DIR"
fi

echo ""
echo "下一步 / Next step:"
echo "  打开奇异点「南方航空电子行程单」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"

echo ""
pause_if_tty
