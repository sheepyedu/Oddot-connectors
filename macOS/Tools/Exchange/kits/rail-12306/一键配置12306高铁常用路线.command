#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 12306 高铁余票 一键导入与整理助手
# Oddot · 12306 Anonymous Rail Lookup Local Import Helper
# ==============================================================================

CONNECTOR_ID="rail-12306"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="$SCRIPT_DIR/sample-rail-12306.json"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-export-path]"
  echo "Prepares 12306 Anonymous Rail Lookup (rail-12306) files in $IMPORT_DIR for Oddot."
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
        \( -iname "*12306*.json" -o -iname "*rail*.json" -o -iname "*路线*.txt" \) \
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
  奇异点 Oddot · 12306 高铁余票 一键导入助手
  Oddot · 12306 Anonymous Rail Lookup One-Click Import Helper
======================================================================

说明 / Info:
  - 纯匿名只读查询车次、余票与参考历时，绝不登录个人 12306 账号，不支持订票或抢票。
  - 选 [4] 可快速生成常用路线预设并自动复制到剪贴板，或选 [3] 复制示例配置到导入目录。
  - 支持格式：.json / .txt（常用路线预设）
  - 统一导入目录：~/Documents/Oddot-Imports/rail-12306/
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
  echo "  [3] 复制内置示例文件 (sample-rail-12306.json) 立即体验离线导入"
  echo "  [4] 快速生成常用高铁路线（并匿名检测 kyfw.12306.cn 连通性）"
  echo ""
  if ! read -r -p "请输入数字 [1/2/3/4]（直接回车默认选 1）: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    1)
      if [[ -n "$CANDIDATE" ]]; then
        SRC_PATH="$CANDIDATE"
      else
        echo "暂未在 ~/Downloads 找到匹配的导出文件（.json / .txt（常用路线预设））。"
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
        if command -v curl >/dev/null 2>&1; then
          code_12306="$(curl -sS -o /dev/null -w "%{http_code}" --max-time 3 "https://kyfw.12306.cn/otn/leftTicket/init" 2>/dev/null || echo "000")"
          if [[ "$code_12306" != "000" ]]; then
            echo "[通过 / OK] 12306 公开查询接口网络可达（HTTP ${code_12306}，全程匿名零登录）。"
          else
            echo "[提示] 暂时无法访问 kyfw.12306.cn，请检查网络设置。"
          fi
        fi
        echo ""
        read -r -p "输入常用路线（逗号分隔，回车使用默认「北京-上海, 杭州-深圳」）: " routes_in || routes_in=""
        routes_in="${routes_in:-北京-上海, 杭州-深圳}"
        if [[ -L "$IMPORT_DIR/favorite-routes.txt" ]]; then
          echo "安全拦截：目标文件为软链接，拒绝写入。" >&2
          pause_if_tty
          exit 1
        fi
        printf '%s\n' "$routes_in" > "$IMPORT_DIR/favorite-routes.txt"
        chmod 600 "$IMPORT_DIR/favorite-routes.txt"
        if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
          printf '%s' "$routes_in" | pbcopy || true
        fi
        echo "[已保存] 常用路线已保存到 $IMPORT_DIR/favorite-routes.txt 并复制到剪贴板："
        echo "  $routes_in"
        echo "请返回奇异点 → 12306 高铁余票，粘贴已复制的常用路线（或留空实时查票）→ 勾选确认 → 点「连接并同步」。"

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
  echo "错误：请选择单个有效文件（支持 .json / .txt（常用路线预设））。"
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
  json|txt) ;;
  *)
    echo "错误：不支持的文件格式 .${EXT_LOWER}（支持 .json / .txt（常用路线预设））。"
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
echo "  1. 打开奇异点 →「12306 高铁余票」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」。"

echo ""
pause_if_tty
