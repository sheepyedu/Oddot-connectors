#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — flomo Free Local Export Helper
# Copies your official flomo HTML/ZIP/JSON export into ~/Documents/Oddot-Imports/flomo/

CONNECTOR_ID="flomo"
DEST_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
EXPORT_PORTAL="https://v.flomoapp.com/mine/?source=export"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-path-to-flomo-export.zip|.html|.json]"
  echo "Prepares official flomo HTML/ZIP/JSON export in $DEST_DIR for Oddot."
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · flomo 浮墨笔记 一键导入助手
  Oddot One-Click Importer for flomo (Free Export / 无需 PRO 会员)
======================================================================
BANNER
echo ""
echo "说明 / Info:"
echo "  - flomo 官方 HTML/ZIP 导出对所有账号免费开放（无需 PRO 会员）。"
echo "  - 本脚本仅在本地整理文件，不上传数据、不读取登录态。"
echo "  - Target folder: $DEST_DIR"
echo ""

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$DEST_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止以防越权写入。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$HOME/Documents/Oddot-Imports" "$DEST_DIR"
chmod 700 "$HOME/Documents/Oddot-Imports" "$DEST_DIR"

SRC_FILE="${1:-}"

find_latest_export() {
  local candidate=""
  if [[ -d "$HOME/Downloads" ]]; then
    candidate="$(
      find "$HOME/Downloads" -maxdepth 2 -type f ! -type l \
        \( -iname "*flomo*.zip" -o -iname "*flomo*.html" -o -iname "*flomo*.htm" -o -iname "*浮墨*.zip" -o -iname "*浮墨*.html" -o -iname "*flomo*.json" \) \
        -print0 2>/dev/null \
      | xargs -0 ls -t -- 2>/dev/null | head -n 1 || true
    )"
  fi
  printf '%s' "$candidate"
}

if [[ -z "$SRC_FILE" ]]; then
  CANDIDATE="$(find_latest_export)"
  if [[ -n "$CANDIDATE" ]]; then
    echo "在「下载」文件夹中找到最新的 flomo 导出文件："
    echo "  $CANDIDATE"
    echo ""
    if ! read -r -p "按回车导入该文件，或输入其他路径 / 键入 o 打开 flomo 导出页 [Enter/path/o]: " USER_INPUT; then echo "已退出（无交互输入）。"; exit 0; fi
    if [[ "$USER_INPUT" == "o" || "$USER_INPUT" == "O" ]]; then
      open "$EXPORT_PORTAL" 2>/dev/null || true
      echo "已在浏览器打开 flomo 导出页面，下载完成后重新双击本脚本即可。"
      pause_if_tty
      exit 0
    elif [[ -n "$USER_INPUT" ]]; then
      SRC_FILE="$USER_INPUT"
    else
      SRC_FILE="$CANDIDATE"
    fi
  else
    echo "暂未在 ~/Downloads 中找到 flomo 导出文件（.zip / .html / .json）。"
    echo "  [1] 在浏览器打开 flomo 官方导出页面（免费导出 HTML 压缩包）"
    echo "  [2] 手动拖入已下载的 flomo 导出文件"
    echo "  [3] 复制内置示例文件 sample-flomo.html 体验离线导入"
    echo ""
    if ! read -r -p "请选择 [1/2/3]: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
    case "${CHOICE:-1}" in
      1)
        open "$EXPORT_PORTAL" 2>/dev/null || true
        echo ""
        echo "请在浏览器点击「导出数据」，等待 ZIP 下载完成后重新双击本脚本。"
        pause_if_tty
        exit 0
        ;;
      2)
        read -r -p "请将导出文件拖到此窗口并按回车 / Drag file here: " SRC_FILE || true
        ;;
      3)
        SRC_FILE="$SCRIPT_DIR/sample-flomo.html"
        ;;
      *)
        echo "已取消 / Cancelled."
        exit 0
        ;;
    esac
  fi
fi

# Trim quotes/whitespace from drag-and-drop paths
SRC_FILE="$(printf '%s' "$SRC_FILE" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e "s/^'//" -e "s/'$//" -e 's/^"//' -e 's/"$//')"
SRC_FILE="${SRC_FILE//\\ / }"

if [[ -z "$SRC_FILE" || ! -e "$SRC_FILE" ]]; then
  echo "错误：未找到文件：$SRC_FILE"
  pause_if_tty
  exit 1
fi

if [[ -L "$SRC_FILE" ]]; then
  echo "安全拦截：奇异点拒绝软链接文件（symlink），请选择真实文件。"
  pause_if_tty
  exit 1
fi

if [[ ! -f "$SRC_FILE" ]]; then
  echo "错误：请选择单个 .zip / .html / .htm / .json / .jsonl 文件。"
  pause_if_tty
  exit 1
fi

BASE_NAME="$(basename "$SRC_FILE")"
case "$BASE_NAME" in
  *.*) EXT="${BASE_NAME##*.}" ;;
  *) EXT="" ;;
esac
EXT_LOWER="$(printf '%s' "$EXT" | tr '[:upper:]' '[:lower:]')"
case "$EXT_LOWER" in
  zip|html|htm|json|jsonl|ndjson) ;;
  *)
    echo "错误：不支持的文件格式 .${EXT_LOWER:-<无扩展名>}（支持 .zip / .html / .htm / .json / .jsonl）。"
    pause_if_tty
    exit 1
    ;;
esac

DEST_FILE="$DEST_DIR/$BASE_NAME"
if [[ -L "$DEST_FILE" ]]; then
  echo "安全拦截：目标文件为软链接，拒绝覆盖：$DEST_FILE" >&2
  pause_if_tty
  exit 1
fi
if [[ -e "$DEST_FILE" && "$SRC_FILE" -ef "$DEST_FILE" ]]; then
  echo "文件已在导入目录中，跳过重复复制：$DEST_FILE"
else
  TMP_FILE="$DEST_FILE.tmp.$$"
  cp -p -- "$SRC_FILE" "$TMP_FILE"
  chmod 600 "$TMP_FILE"
  mv -f "$TMP_FILE" "$DEST_FILE"
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$DEST_FILE" | pbcopy || true
fi

echo ""
echo "======================================================================"
echo "  导入文件已就绪 / Export Ready!"
echo "  路径 / Path: $DEST_FILE"
echo "  （路径已自动复制到剪贴板 / Path copied to clipboard）"
echo "======================================================================"
echo ""
echo "下一步在奇异点 Oddot 中仅需 2 步："
echo "  1. 打开奇异点 →「flomo 浮墨笔记」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」（无需填写 API 密钥）。"
echo ""
pause_if_tty
