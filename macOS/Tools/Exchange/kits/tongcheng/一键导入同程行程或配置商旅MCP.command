#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMPORTS_ROOT="$HOME/Documents/Oddot-Imports"
TARGET_DIR="$HOME/Documents/Oddot-Imports/tongcheng"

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
echo "  Oddot · 同程旅行与商旅双模式助手"
echo "  Oddot · Tongcheng Personal Import & Enterprise TMC MCP Helper"
echo "================================================================"
echo ""
echo "请选择模式 / Choose mode (严格隔离 / Strictly separated):"
echo "  [1] 个人行程离线导入 (Personal Mode: 导入同程确认单到 $TARGET_DIR)"
echo "  [2] 企业同程商旅 MCP 配置指引 (Enterprise TMC Mode: 复制官方或本机代理 MCP 地址)"
echo ""
MODE_CHOICE=""
if ! read -r -p "请输入 1 或 2 (默认 1) > " MODE_CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
MODE_CHOICE="${MODE_CHOICE:-1}"

if [[ "$MODE_CHOICE" == "2" ]]; then
  echo ""
  echo "企业同程商旅模式说明 / Enterprise TMC Mode:"
  echo "  - 仅支持官方 HTTPS 端点 (https://tmc.ly.com/... 或 https://open.tmc.ly.com/...)"
  echo "    或本机/局域网同程商旅代理 (例如 http://127.0.0.1:8088/mcp)。"
  echo "  - 租户凭据请直接在奇异点 (Oddot) 安全密钥输入框填写，本脚本绝不保存任何凭据。"
  echo "  - 凡涉及预订、出票或支付的 MCP 工具均自动标记为写入操作并需二次弹窗确认。"
  echo ""
  TMC_URL=""
  read -r -p "输入商旅 MCP 地址 (回车默认 https://tmc.ly.com/mcp) > " TMC_URL || TMC_URL=""
  TMC_URL="$(clean_path "${TMC_URL:-https://tmc.ly.com/mcp}")"
  if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
    printf '%s' "$TMC_URL" | pbcopy >/dev/null 2>&1 || true
    echo "已将商旅 MCP 地址复制到剪贴板 / TMC MCP URL copied:"
    echo "  $TMC_URL"
  fi
  echo ""
  echo "下一步 / Next step:"
  echo "  打开奇异点 (Oddot) -> 同程旅行与商旅 -> 粘贴该 MCP 地址并填写企业租户凭据 -> 点「连接并同步」。"
  exit 0
fi

echo ""
echo "个人行程导入目录 / Personal import folder:"
echo "  $TARGET_DIR"
echo ""

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "$TARGET_DIR" >/dev/null 2>&1 || true
fi

echo "请将同程确认单文件 (.eml / .html / .json / .jsonl / .csv / .txt) 或文件夹拖入此窗口后回车，"
echo "或直接回车以复制内置示例文件 (sample-tongcheng.json):"
echo "(Drop Tongcheng confirmation files/folder here, or press Enter for sample)"
INPUT_PATH=""
if ! read -r -p "> " INPUT_PATH; then echo "已退出（无交互输入）。"; exit 0; fi
INPUT_PATH="$(clean_path "$INPUT_PATH")"

if [[ -z "$INPUT_PATH" ]]; then
  if [[ -f "$SCRIPT_DIR/sample-tongcheng.json" && ! -L "$SCRIPT_DIR/sample-tongcheng.json" ]]; then
    safe_copy_file "$SCRIPT_DIR/sample-tongcheng.json"
    echo "已复制示例确认单到: $TARGET_DIR/sample-tongcheng.json"
  else
    echo "未找到示例文件，请直接将确认单放入已打开的目录: $TARGET_DIR"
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
          eml|EML|html|HTML|htm|HTM|json|JSON|jsonl|JSONL|ndjson|NDJSON|csv|CSV|txt|TXT)
            safe_copy_file "$f"
            count=$((count + 1))
            ;;
        esac
      fi
    done
    echo "已从目录安全导入 ${count} 份同程确认单到: $TARGET_DIR"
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
echo "  打开奇异点「同程旅行与商旅」（已自动检测导入目录，或点「自动检测导入目录」（留空凭据即个人离线模式））→ 勾选确认 → 点「连接并同步」。"

echo ""
pause_if_tty
