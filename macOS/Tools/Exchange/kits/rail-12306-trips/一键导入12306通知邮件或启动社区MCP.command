#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET_DIR="$HOME/Documents/Oddot-Imports/rail-12306-trips"
pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$TARGET_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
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

copy_if_different() {
  local src="$1"
  local dest="$2"
  if [[ -L "$src" ]]; then
    echo "安全拦截：不允许导入符号链接 / Symlinks are rejected: $src" >&2
    pause_if_tty
    exit 1
  fi
  if [[ -L "$dest" ]]; then
    echo "安全拦截：目标文件为软链接，拒绝覆盖 / Refusing symlink destination: $dest" >&2
    pause_if_tty
    exit 1
  fi
  if [[ -e "$dest" && "$src" -ef "$dest" ]]; then
    echo "文件已在目标目录中，无需重复复制 / File already in target folder: $dest"
    return 0
  fi
  local tmp="${dest}.tmp.$$"
  cp -p -- "$src" "$tmp"
  chmod 600 "$tmp"
  mv -f "$tmp" "$dest"
}

echo "================================================================"
echo "  Oddot · 12306 我的铁路行程助手 (邮件导入 / 本机社区 MCP)"
echo "  Oddot · 12306 Personal Trips Helper (Email Import / Local MCP)"
echo "================================================================"
echo ""
echo "请选择模式 / Choose mode:"
echo "  [1] 导入 12306 购票/改签/退票通知邮件 (.eml/.txt/.json/.csv)"
echo "      Import 12306 ticket notification files into $TARGET_DIR"
echo "  [2] 在本机启动社区只读 MCP (Joooook/12306-mcp via npx)"
echo "      Start local community Joooook/12306-mcp server on 127.0.0.1"
echo ""
if ! read -r -p "请输入选项 [1/2] (默认 1): " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
CHOICE="${CHOICE:-1}"

if [[ "$CHOICE" == "2" ]]; then
  echo ""
  echo "提示 / Notice:"
  echo "  - Joooook/12306-mcp 为第三方社区开源桥接，仅限本机只读查询中转、经停与筛选。"
  echo "  - 若出现空结果或异常，请务必前往铁路 12306 官方渠道重新核验。"
  echo ""
  MCP_PORT="${ODDOT_12306_MCP_PORT:-8080}"
  if ! [[ "$MCP_PORT" =~ ^[0-9]+$ ]] || (( MCP_PORT < 1024 || MCP_PORT > 65535 )); then
    echo "端口无效：ODDOT_12306_MCP_PORT 必须是 1024-65535 之间的数字 / Invalid port: $MCP_PORT" >&2
    exit 1
  fi
  MCP_URL="http://127.0.0.1:${MCP_PORT}/mcp"
  if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
    printf '%s' "$MCP_URL" | pbcopy
    echo "已将本机 MCP 地址复制到剪贴板 / Local MCP URL copied to clipboard:"
    echo "  $MCP_URL"
  else
    echo "请在奇异点中填入本机 MCP 地址 / Enter this local MCP URL in Oddot:"
    echo "  $MCP_URL"
  fi
  echo ""
  if command -v 12306-mcp >/dev/null 2>&1; then
    echo "检测到本机已安装 12306-mcp，正在启动 (按 Ctrl+C 停止) / Starting installed 12306-mcp..."
    exec 12306-mcp --port "$MCP_PORT" --host 127.0.0.1
  fi
  if ! command -v npx >/dev/null 2>&1; then
    echo "未检测到本机 12306-mcp 或 Node.js / npx。请先安装 Node.js (https://nodejs.org) 后重试。" >&2
    exit 1
  fi
  echo "本机尚未预装 12306-mcp，将通过 npx 从 npm 拉取社区开源包 12306-mcp (Joooook/12306-mcp)。"
  echo "12306-mcp is not pre-installed locally. Proceed to run community package via npx?"
  read -r -p "确认继续？/ Confirm [y/N]: " CONFIRM_NPX || CONFIRM_NPX="n"
  if [[ ! "$CONFIRM_NPX" =~ ^[Yy]$ ]]; then
    echo "已取消启动 / Launch cancelled."
    exit 0
  fi
  echo "正在通过 npx 启动 12306-mcp (按 Ctrl+C 停止) / Starting 12306-mcp..."
  exec npx 12306-mcp --port "$MCP_PORT" --host 127.0.0.1
fi

echo ""
echo "导入目录 / Import folder:"
echo "  $TARGET_DIR"
echo ""
echo "请拖入 12306 通知邮件 (.eml / .txt / .json / .csv) 或包含邮件的目录后回车，"
echo "或直接回车以复制内置示例（含购票+退票演示，验证退票优先合并）："
echo "(Drag 12306 .eml/text files or folder here, or press Enter for samples)"
if ! read -r -p "> " INPUT_PATH; then echo "已退出（无交互输入）。"; exit 0; fi
INPUT_PATH="$(clean_path "$INPUT_PATH")"

if [[ -z "$INPUT_PATH" ]]; then
  copied=0
  for sample in "sample-12306-booking.eml" "sample-12306-refund.eml"; do
    if [[ -f "$SCRIPT_DIR/$sample" ]]; then
      copy_if_different "$SCRIPT_DIR/$sample" "$TARGET_DIR/$sample"
      copied=$((copied + 1))
    fi
  done
  echo "已复制 ${copied} 份示例通知邮件到: $TARGET_DIR"
else
  if [[ -L "$INPUT_PATH" ]]; then
    echo "安全拦截：不允许导入符号链接 / Symlinks are rejected for safety." >&2
    exit 1
  fi
  if [[ -f "$INPUT_PATH" ]]; then
    copy_if_different "$INPUT_PATH" "$TARGET_DIR/$(basename "$INPUT_PATH")"
    echo "已就绪 / Ready at: $TARGET_DIR/$(basename "$INPUT_PATH")"
  elif [[ -d "$INPUT_PATH" ]]; then
    count=0
    for f in "$INPUT_PATH"/*; do
      if [[ -f "$f" && ! -L "$f" ]]; then
        case "${f##*.}" in
          eml|EML|txt|TXT|json|JSON|jsonl|JSONL|ndjson|NDJSON|csv|CSV)
            copy_if_different "$f" "$TARGET_DIR/$(basename "$f")"
            count=$((count + 1))
            ;;
        esac
      fi
    done
    echo "已从目录安全导入 ${count} 份通知文件到: $TARGET_DIR"
  else
    echo "路径不存在 / Path not found: $INPUT_PATH" >&2
    exit 1
  fi
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$TARGET_DIR" | pbcopy
  echo ""
  echo "已将导入目录路径复制到剪贴板 / Folder path copied to clipboard:"
  echo "  $TARGET_DIR"
fi

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "$TARGET_DIR"
fi

echo ""
echo "下一步 / Next step:"
echo "  打开奇异点「12306 我的铁路行程」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"

echo ""
pause_if_tty
