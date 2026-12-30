#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 微信 一键导入与整理助手
# Oddot · WeChat Export / Bridge Local Import Helper
# ==============================================================================

CONNECTOR_ID="wechat-export"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="$SCRIPT_DIR/sample-wechat-export.jsonl"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-export-path]"
  echo "Prepares WeChat Export / Bridge (wechat-export) files in $IMPORT_DIR for Oddot."
  exit 0
fi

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

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

find_latest_download() {
  local candidate=""
  if [[ -d "$HOME/Downloads" ]]; then
    candidate="$(
      find "$HOME/Downloads" -maxdepth 2 -type f ! -type l \
        \( -iname "*wechat*.csv" -o -iname "*wechat*.json" -o -iname "*wechat*.jsonl" -o -iname "*chatlab*.json" -o -iname "*chatlab*.jsonl" -o -iname "*微信*.csv" -o -iname "*微信*.json" -o -iname "*微信*.jsonl" \) \
        -print0 2>/dev/null \
      | xargs -0 ls -t 2>/dev/null | head -n 1 || true
    )"
  fi
  printf '%s' "$candidate"
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$IMPORT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止以防越权写入。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$IMPORT_DIR"
chmod 700 "$IMPORT_DIR"

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 微信 一键导入助手
  Oddot · WeChat Export / Bridge One-Click Import Helper
======================================================================

说明 / Info:
  - 仅读取你有权使用的明文聊天导出文件或已有本地桥接文件，绝不自动破解或抓取他人隐私。
  - 同步前可在奇异点中按会话逐一勾选允许或排除范围（私聊/群聊独立控制）。
  - 如已部署本地桥接（~/.local/share/oddot-wechat-bridge/messages.jsonl），脚本可一键检测状态。
  - 支持格式：.csv / .json / .jsonl / .ndjson (含 ChatLab 格式，最大 64 MB)
  - 统一导入目录：~/Documents/Oddot-Imports/wechat-export/
======================================================================
BANNER

echo ""
SRC_PATH="${1:-}"
if [[ -z "$SRC_PATH" ]]; then
  CANDIDATE="$(find_latest_download)"
  if [[ -n "$CANDIDATE" ]]; then
    echo "已自动在 ~/Downloads 中发现匹配文件："
    echo "  $CANDIDATE"
    echo ""
  fi
  echo "请选择操作 / Choose an option:"
  echo "  [1] 自动查找并复制 ~/Downloads 中最新的导出文件"
  echo "  [2] 手动拖入本地导出文件到窗口"
  echo "  [3] 复制内置示例文件 (sample-wechat-export.jsonl) 立即体验离线导入"
  echo "  [4] 检查本机已有微信桥接文件 (~/.local/share/oddot-wechat-bridge/messages.jsonl)"
  echo ""
  if ! read -r -p "请输入数字 [1/2/3/4]（直接回车默认选 1）: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    1)
      if [[ -n "$CANDIDATE" ]]; then
        SRC_PATH="$CANDIDATE"
      else
        echo "暂未在 ~/Downloads 找到匹配的导出文件（.csv / .json / .jsonl / .ndjson (含 ChatLab 格式，最大 64 MB)）。"
        read -r -p "请将导出文件拖到此窗口后回车（或直接回车复制示例文件体验）: " DRAG_IN || DRAG_IN=""
        if [[ -n "$DRAG_IN" ]]; then
          SRC_PATH="$DRAG_IN"
        else
          SRC_PATH="$SAMPLE_FILE"
        fi
      fi
      ;;
    2)
      read -r -p "请将文件或文件夹拖到此窗口并按回车 / Drag file here: " SRC_PATH || SRC_PATH=""
      ;;
    3)
      SRC_PATH="$SAMPLE_FILE"
      ;;
      4)
        BRIDGE_PATH="$HOME/.local/share/oddot-wechat-bridge/messages.jsonl"
        if [[ -f "$BRIDGE_PATH" && ! -L "$BRIDGE_PATH" ]]; then
          echo "[已就绪 / FOUND] 检测到本地桥接文件：$BRIDGE_PATH"
          if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
            printf '%s' "$BRIDGE_PATH" | pbcopy || true
          fi
          echo "请在奇异点 → 微信详情页直接点击「使用桥接文件」，核对会话范围后点「连接并同步」。"
        else
          echo "[未找到] 暂未检测到本地桥接文件 ($BRIDGE_PATH)。"
          echo "请重新运行脚本选 [1] 或 [2] 导入你已授权的 CSV/JSON/JSONL/ChatLab 导出文件，或选 [3] 体验示例文件。"
        fi
        pause_if_tty
        exit 0
        ;;
    *)
      echo "已取消 / Cancelled."
      exit 0
      ;;
  esac
fi

SRC_PATH="$(clean_path "$SRC_PATH")"

if [[ -z "$SRC_PATH" || ! -e "$SRC_PATH" ]]; then
  echo "错误：未找到路径：$SRC_PATH"
  pause_if_tty
  exit 1
fi

if [[ -L "$SRC_PATH" ]]; then
  echo "安全拦截：奇异点拒绝软链接（symlink），请选择真实文件。"
  pause_if_tty
  exit 1
fi

if [[ ! -f "$SRC_PATH" ]]; then
  echo "错误：请选择单个有效文件（支持 .csv / .json / .jsonl / .ndjson (含 ChatLab 格式，最大 64 MB)）。"
  pause_if_tty
  exit 1
fi

FILE_BYTES="$(stat -f%z "$SRC_PATH" 2>/dev/null || wc -c < "$SRC_PATH")"
if (( FILE_BYTES > 67108864 )); then
  echo "安全拦截：单个文件超过 64 MB 上限，请拆分后导入。"
  pause_if_tty
  exit 1
fi
EXT="${SRC_PATH##*.}"
EXT_LOWER="$(printf '%s' "$EXT" | tr '[:upper:]' '[:lower:]')"
case "$EXT_LOWER" in
  csv|json|jsonl|ndjson) ;;
  *)
    echo "错误：不支持的文件格式 .${EXT_LOWER}（支持 .csv / .json / .jsonl / .ndjson (含 ChatLab 格式，最大 64 MB)）。"
    pause_if_tty
    exit 1
    ;;
esac
BASE_NAME="$(basename -- "$SRC_PATH")"
DEST_PATH="$IMPORT_DIR/$BASE_NAME"
if [[ -L "$DEST_PATH" ]]; then
  echo "安全拦截：目标文件为软链接，拒绝覆盖：$DEST_PATH" >&2
  pause_if_tty
  exit 1
fi
if [[ -e "$DEST_PATH" && "$SRC_PATH" -ef "$DEST_PATH" ]]; then
  echo "文件已在导入目录中，跳过重复复制：$DEST_PATH"
else
  TMP_FILE="$DEST_PATH.tmp.$$"
  cp -p -- "$SRC_PATH" "$TMP_FILE"
  chmod 600 "$TMP_FILE"
  mv -f "$TMP_FILE" "$DEST_PATH"
fi


if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$DEST_PATH" | pbcopy || true
fi

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "$IMPORT_DIR" || true
fi

echo ""
echo "======================================================================"
echo "  导入文件已就绪 / Import Ready!"
echo "  文件路径 / Path: $DEST_PATH"
echo "  导入目录 / Dir : $IMPORT_DIR"
echo "  （已整理至奇异点默认导入目录，奇异点将自动检测）"
echo "======================================================================"
echo ""
echo "下一步在奇异点 Oddot 中仅需 2 步："
echo "  1. 打开奇异点 →「微信」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」。"
echo "  （同步前请核对微信会话白名单，仅导入你有权使用的对话）"
echo ""
pause_if_tty
