#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 通用 RSS / Atom 订阅 一键导入与整理助手
# Oddot · RSS / Atom & Private RSSHub Local Import Helper
# ==============================================================================

CONNECTOR_ID="rss-feeds"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="$SCRIPT_DIR/sample-rss-feeds.xml"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-export-path]"
  echo "Prepares RSS / Atom & Private RSSHub (rss-feeds) files in $IMPORT_DIR for Oddot."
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

find_python3() {
  local cand
  for cand in \
    "$HOME/Applications/Oddot.app/Contents/Resources/Connector/python/bin/python3.12" \
    "/Applications/Oddot.app/Contents/Resources/Connector/python/bin/python3.12" \
    "/opt/homebrew/bin/python3" \
    "/usr/local/bin/python3"; do
    if [[ -x "$cand" ]]; then
      printf '%s' "$cand"
      return 0
    fi
  done
  cand="$(command -v python3 2>/dev/null || true)"
  if [[ -n "$cand" && "$cand" != "/usr/bin/python3" && -x "$cand" ]]; then
    printf '%s' "$cand"
    return 0
  fi
  if [[ -x "/usr/bin/python3" ]] && { [[ "$(uname -s)" == Linux ]] || xcode-select -p >/dev/null 2>&1; }; then
    # Guarded fallback: avoids unguarded /usr/bin/python3 -I -B Xcode CLT stub crash on clean Macs
    printf '%s' "/usr/bin/python3"
    return 0
  fi
  return 1
}

find_latest_download() {
  local candidate=""
  if [[ -d "$HOME/Downloads" ]]; then
    candidate="$(
      find "$HOME/Downloads" -maxdepth 2 -type f ! -type l \
        \( -iname "*.opml" -o -iname "*rss*.xml" -o -iname "*feed*.xml" -o -iname "*subscriptions*.xml" \) \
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
  奇异点 Oddot · 通用 RSS / Atom 订阅 一键导入助手
  Oddot · RSS / Atom & Private RSSHub One-Click Import Helper
======================================================================

说明 / Info:
  - 纯标准 RSS 2.0 / Atom 1.0 只读订阅，支持公网 HTTPS 源与自建本机私有 RSSHub（最多 20 个源）。
  - 选 [4] 可一键解析 .opml 订阅清单，自动提取逗号分隔的订阅链接并复制到剪贴板。
  - 支持格式：.opml / .xml
  - 统一导入目录：~/Documents/Oddot-Imports/rss-feeds/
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
  echo "  [3] 复制内置示例文件 (sample-rss-feeds.xml) 立即体验离线导入"
  echo "  [4] 从 OPML 提取订阅链接（并探测本机私有 RSSHub 127.0.0.1:1200）"
  echo ""
  if ! read -r -p "请输入数字 [1/2/3/4]（直接回车默认选 1）: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    1)
      if [[ -n "$CANDIDATE" ]]; then
        SRC_PATH="$CANDIDATE"
      else
        echo "暂未在 ~/Downloads 找到匹配的导出文件（.opml / .xml）。"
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
          rsshub_code="$(curl -sS -o /dev/null -w "%{http_code}" --max-time 2 "http://127.0.0.1:1200/" 2>/dev/null || echo "000")"
          if [[ "$rsshub_code" != "000" ]]; then
            echo "[在线 / ONLINE] 检测到本机私有 RSSHub 运行中：http://127.0.0.1:1200"
          else
            echo "[未启动] 本机未检测到 127.0.0.1:1200 私有 RSSHub（公网 HTTPS RSS 源可直接使用）。"
          fi
        fi
        echo ""
        read -r -p "请拖入 .opml 文件提取全部 HTTPS/本地订阅链接（直接回车使用内置示例 sample-rss-feeds.opml）: " opml_in || opml_in=""
        opml_in="$(clean_path "$opml_in")"
        if [[ -z "$opml_in" ]]; then
          opml_in="$SCRIPT_DIR/sample-rss-feeds.opml"
        fi
        if [[ -f "$opml_in" && ! -L "$opml_in" ]]; then
          PY_BIN="$(find_python3 || true)"
          if [[ -n "$PY_BIN" ]]; then
            urls_csv="$("$PY_BIN" - "$opml_in" <<'PYEOF'
import sys, xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1])
urls = []
for el in tree.getroot().iter():
    u = el.attrib.get("xmlUrl") or el.attrib.get("xmlurl") or ""
    u = u.strip()
    if u.startswith(("https://", "http://127.0.0.1", "http://localhost")) and u not in urls:
        urls.append(u)
print(", ".join(urls[:20]))
PYEOF
)"
          else
            urls_csv="$(grep -Eoi 'xmlUrl="[^"]+"' "$opml_in" 2>/dev/null | sed -E 's/^xmlUrl="//I; s/"$//' | grep -E '^(https://|http://127\.0\.0\.1|http://localhost)' | awk '!seen[$0]++' | head -n 20 | paste -sd ', ' - || true)"
          fi
          if [[ -n "$urls_csv" ]]; then
            if [[ -L "$IMPORT_DIR/extracted-feeds.txt" ]]; then
              echo "安全拦截：目标文件为软链接，拒绝写入。" >&2
              pause_if_tty
              exit 1
            fi
            printf '%s\n' "$urls_csv" > "$IMPORT_DIR/extracted-feeds.txt"
            chmod 600 "$IMPORT_DIR/extracted-feeds.txt"
            if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
              printf '%s' "$urls_csv" | pbcopy || true
            fi
            echo "[通过 / OK] 已提取订阅链接（最多 20 条）并复制到剪贴板："
            echo "  $urls_csv"
            echo "返回奇异点 → 通用 RSS / Atom 订阅，粘贴已复制的订阅链接或点击「自动检测导入目录」后点「连接并同步」！"
          else
            echo "未在 OPML 文件中提取到有效的 xmlUrl。"
          fi
        else
          echo "未找到有效 OPML 文件：$opml_in"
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
  echo "错误：请选择单个有效文件（支持 .opml / .xml）。"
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
  opml|xml) ;;
  *)
    echo "错误：不支持的文件格式 .${EXT_LOWER}（支持 .opml / .xml）。"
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
echo "  1. 打开奇异点 →「通用 RSS / Atom 订阅」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」。"

echo ""
pause_if_tty
