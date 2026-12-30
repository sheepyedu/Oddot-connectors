#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 小宇宙播客笔记 一键导入与整理助手
# Oddot · Xiaoyuzhou Podcast Notes Local Import Helper
# ==============================================================================

CONNECTOR_ID="xiaoyuzhou-podcast"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="$SCRIPT_DIR/sample-xiaoyuzhou-podcast.json"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-export-path]"
  echo "Prepares Xiaoyuzhou Podcast Notes (xiaoyuzhou-podcast) files in $IMPORT_DIR for Oddot."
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
        \( -iname "*xiaoyuzhou*.json" -o -iname "*xiaoyuzhou*.jsonl" -o -iname "*小宇宙*.json" -o -iname "*podcast*.json" \) \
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
  奇异点 Oddot · 小宇宙播客笔记 一键导入助手
  Oddot · Xiaoyuzhou Podcast Notes One-Click Import Helper
======================================================================

说明 / Info:
  - 纯免登录解析公开单集大纲（Shownotes）、时间戳章节与精选评论，零小宇宙账号风控。
  - 支持直接粘贴公开单集链接，也支持将本地整理的播客 JSON/JSONL 放入导入目录。
  - 支持格式：.json / .jsonl 本地单集笔记，或免登录公开单集链接
  - 统一导入目录：~/Documents/Oddot-Imports/xiaoyuzhou-podcast/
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
  echo "  [0] 从剪贴板一键追加分享文案 (pbpaste)"
  echo "  [1] 自动查找并复制 ~/Downloads 中最新的导出文件"
  echo "  [2] 手动拖入本地导出文件到窗口"
  echo "  [3] 复制内置示例文件 (sample-xiaoyuzhou-podcast.json) 立即体验离线导入"
  echo "  [4] 粘贴小宇宙公开单集链接（免登录校验并复制到剪贴板）"
  echo ""
  if ! read -r -p "请输入数字 [0/1/2/3/4]（直接回车默认选 1）: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    0)
      if ! command -v pbpaste >/dev/null 2>&1; then
        echo "错误：当前系统未检测到 pbpaste 命令。" >&2
        pause_if_tty
        exit 1
      fi
      CLIP_RAW="$(pbpaste | head -c 1048577 || true)"
      if (( ${#CLIP_RAW} > 1048576 )); then
        echo "安全拦截：剪贴板内容超过 1 MiB 上限。" >&2
        pause_if_tty
        exit 1
      fi
      if [[ -z "${CLIP_RAW//[[:space:]]/}" ]]; then
        echo "剪贴板为空：请先复制小宇宙单集链接或分享文案再重试。"
        pause_if_tty
        exit 0
      fi
      CLIP_OUT="$IMPORT_DIR/clipboard-episodes.jsonl"
      if [[ -L "$CLIP_OUT" ]]; then
        echo "安全拦截：目标文件为软链接，拒绝写入：$CLIP_OUT" >&2
        pause_if_tty
        exit 1
      fi
      CLIP_URL="$(printf '%s' "$CLIP_RAW" | grep -Eo 'https://www\.xiaoyuzhoufm\.com/episode/[A-Za-z0-9_-]{4,64}/?' | head -n 1 || true)"
      esc_text="${CLIP_RAW//\\/\\\\}"
      esc_text="${esc_text//\"/\\\"}"
      esc_text="${esc_text//$'\r'/}"
      esc_text="${esc_text//$'\n'/\\n}"
      esc_text="${esc_text//$'\t'/\\t}"
      esc_url="${CLIP_URL//\\/\\\\}"
      esc_url="${esc_url//\"/\\\"}"
      NOW_ISO="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
      printf '{"title":"小宇宙剪贴板分享","url":"%s","share_text":"%s","collected_at":"%s"}\n' "$esc_url" "$esc_text" "$NOW_ISO" >> "$CLIP_OUT"
      chmod 600 "$CLIP_OUT"
      echo "[通过 / OK] 已从剪贴板追加 1 条小宇宙分享到：$CLIP_OUT"
      echo "下一步：打开奇异点「小宇宙播客笔记」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
      pause_if_tty
      exit 0
      ;;
    1)
      if [[ -n "$CANDIDATE" ]]; then
        SRC_PATH="$CANDIDATE"
      else
        echo "暂未在 ~/Downloads 找到匹配的导出文件（.json / .jsonl 本地单集笔记，或免登录公开单集链接）。"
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
        echo "请输入一条或多条小宇宙公开单集链接（逗号或空格分隔，如 https://www.xiaoyuzhoufm.com/episode/...）："
        read -r -p "> " ep_links || ep_links=""
        valid_urls=""
        for tok in ${ep_links//,/ }; do
          if [[ "$tok" =~ ^https://www\.xiaoyuzhoufm\.com/episode/[A-Za-z0-9_-]{4,64}/?$ ]]; then
            valid_urls="${valid_urls:+$valid_urls, }$tok"
          elif [[ -n "$tok" ]]; then
            echo "  [忽略] 非公开单集链接：$tok"
          fi
        done
        if [[ -n "$valid_urls" ]]; then
          if [[ -L "$IMPORT_DIR/episode-links.txt" ]]; then
            echo "安全拦截：目标文件为软链接，拒绝写入。" >&2
            pause_if_tty
            exit 1
          fi
          printf '%s\n' "$valid_urls" > "$IMPORT_DIR/episode-links.txt"
          chmod 600 "$IMPORT_DIR/episode-links.txt"
          if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
            printf '%s' "$valid_urls" | pbcopy || true
          fi
          echo "[通过 / OK] 已校验并复制到剪贴板：$valid_urls"
          echo "请返回奇异点 → 小宇宙播客笔记（已自动检测导入目录，或粘贴上方单集链接）→ 勾选确认 → 点「连接并同步」。"
        else
          echo "未输入有效的小宇宙公开单集链接。"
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
  echo "错误：请选择单个有效文件（支持 .json / .jsonl 本地单集笔记，或免登录公开单集链接）。"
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
  json|jsonl|ndjson) ;;
  *)
    echo "错误：不支持的文件格式 .${EXT_LOWER}（支持 .json / .jsonl 本地单集笔记，或免登录公开单集链接）。"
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
echo "  1. 打开奇异点 →「小宇宙播客笔记」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」。"

echo ""
pause_if_tty
