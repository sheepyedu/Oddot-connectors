#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 账单与订阅体检 一键导入与整理助手
# Oddot · WeChat & Alipay Bills Local Import Helper
# ==============================================================================

CONNECTOR_ID="cn-bills"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="$SCRIPT_DIR/sample-cn-bills.csv"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-export-path]"
  echo "Prepares WeChat & Alipay Bills (cn-bills) files in $IMPORT_DIR for Oddot."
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
        \( -iname "*微信支付账单*.xlsx" -o -iname "*alipay*.csv" -o -iname "*支付宝*.csv" -o -iname "*账单*.xlsx" -o -iname "*账单*.csv" -o -iname "*bills*.json" -o -iname "*bills*.jsonl" \) \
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
  奇异点 Oddot · 账单与订阅体检 一键导入助手
  Oddot · WeChat & Alipay Bills One-Click Import Helper
======================================================================

说明 / Info:
  - 100% 本地离线解析微信（.xlsx）与支付宝（.csv）官方账单，零联网、零账号登录、零封号风险。
  - 自动动态识别表头、过滤已关闭/全额退款订单，并自动识别周期性订阅与涨价预警。
  - 导出路径：微信「我→服务→钱包→账单→常见问题→下载账单」；支付宝「我的→账单→开具交易流水证明」。
  - 支持格式：微信账单 .xlsx / 支付宝账单 .csv / 本地 .json .jsonl
  - 统一导入目录：~/Documents/Oddot-Imports/cn-bills/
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
  echo "  [3] 复制内置示例文件 (sample-cn-bills.csv) 立即体验离线导入"
  echo ""
  if ! read -r -p "请输入数字 [1/2/3]（直接回车默认选 1）: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    1)
      if [[ -n "$CANDIDATE" ]]; then
        SRC_PATH="$CANDIDATE"
      else
        echo "暂未在 ~/Downloads 找到匹配的导出文件（微信账单 .xlsx / 支付宝账单 .csv / 本地 .json .jsonl）。"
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

if [[ ! -f "$SRC_PATH" && ! -d "$SRC_PATH" ]]; then
  echo "错误：请选择有效文件或文件夹：$SRC_PATH"
  pause_if_tty
  exit 1
fi

stage_one_file() {
  local f="$1"
  if [[ -L "$f" ]]; then
    echo "安全拦截：跳过软链接（symlink）：$f" >&2
    return 1
  fi
  if [[ ! -f "$f" ]]; then
    return 1
  fi
  local fbytes ext ext_lower base dest tmp
  fbytes="$(stat -f%z "$f" 2>/dev/null || wc -c < "$f" | tr -d '[:space:]')"
  if (( fbytes > 67108864 )); then
    echo "安全拦截：单个文件超过 64 MB 上限，已跳过：$f" >&2
    return 1
  fi
  ext="${f##*.}"
  ext_lower="$(printf '%s' "$ext" | tr '[:upper:]' '[:lower:]')"
  case "$ext_lower" in
    xlsx|csv|json|jsonl|ndjson) ;;
    *)
      return 2
      ;;
  esac
  base="$(basename -- "$f")"
  dest="$IMPORT_DIR/$base"
  if [[ -L "$dest" ]]; then
    echo "安全拦截：目标路径存在软链接，拒绝覆盖：$dest" >&2
    return 1
  fi
  if [[ -e "$dest" && "$f" -ef "$dest" ]]; then
    echo "文件已在导入目录中，跳过重复复制：$dest"
    DEST_PATH="$dest"
    return 0
  fi
  tmp="$dest.tmp.$$"
  cp -p -- "$f" "$tmp"
  chmod 600 "$tmp"
  mv -f "$tmp" "$dest"
  DEST_PATH="$dest"
  return 0
}

DEST_PATH="$IMPORT_DIR"
if [[ -d "$SRC_PATH" ]]; then
  COPIED_COUNT=0
  while IFS= read -r -d '' f; do
    rc=0
    stage_one_file "$f" || rc=$?
    if (( rc == 0 )); then
      COPIED_COUNT=$((COPIED_COUNT + 1))
    fi
  done < <(find "$SRC_PATH" -maxdepth 2 -type f ! -type l -print0 2>/dev/null)
  if (( COPIED_COUNT == 0 )); then
    echo "错误：所选文件夹内未找到支持的文件（支持 微信账单 .xlsx / 支付宝账单 .csv / 本地 .json .jsonl）。"
    pause_if_tty
    exit 1
  fi
  echo "已平铺复制 ${COPIED_COUNT} 个文件到导入目录：$IMPORT_DIR"
else
  rc=0
  stage_one_file "$SRC_PATH" || rc=$?
  if (( rc == 2 )); then
    EXT="${SRC_PATH##*.}"
    EXT_LOWER="$(printf '%s' "$EXT" | tr '[:upper:]' '[:lower:]')"
    echo "错误：不支持的文件格式 .${EXT_LOWER}（支持 微信账单 .xlsx / 支付宝账单 .csv / 本地 .json .jsonl）。"
    pause_if_tty
    exit 1
  elif (( rc != 0 )); then
    pause_if_tty
    exit 1
  fi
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
echo "  1. 打开奇异点 →「账单与订阅体检」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」。"

echo ""
pause_if_tty
