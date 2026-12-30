#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — Dianping Saved Spots Local Organizer Helper
# Safely stages personal shared Dianping store links, addresses & tasting notes in ~/Documents/Oddot-Imports/dianping/

CONNECTOR_ID="dianping"
DEST_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
SAMPLE_NAME="sample-dianping.json"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAX_BYTES=$((64 * 1024 * 1024))

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-file-or-folder-path]"
  echo "Organizes personal Dianping store shares & tasting notes into $DEST_DIR (zero scraping)."
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 大众点评探店收藏 一键离线整理助手
  Oddot One-Click Organizer for Dianping Saved Spots (Zero Scraping)
======================================================================
BANNER
echo ""
echo "说明 / Info:"
echo "  - 100% 本地离线整理：零评论抓取、零账号登录、零封号风险。"
echo "  - 仅归档你自己保存的门店分享链接、地址与个人品鉴笔记，按（城市+门店分店名）去重。"
echo "  - 支持格式 / Formats: .json / .jsonl / .csv / .xlsx / .txt / .md"
echo "  - 目标目录 / Target:  $DEST_DIR"
echo ""

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

BASE_IMPORTS_DIR="$HOME/Documents/Oddot-Imports"
if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$DEST_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为符号链接（symlink），已拒绝写入。"
  exit 1
fi
mkdir -p "$DEST_DIR"
chmod 700 "$DEST_DIR"

unescape_path() {
  local p="$1"
  p="$(printf '%s' "$p" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  if [[ "$p" == \'*\' && ${#p} -ge 2 ]]; then
    p="${p:1:${#p}-2}"
  elif [[ "$p" == \"*\" && ${#p} -ge 2 ]]; then
    p="${p:1:${#p}-2}"
  else
    p="$(printf '%s' "$p" | sed -E 's/\\([] ()[&;'\''",])/\1/g')"
  fi
  printf '%s' "$p"
}

is_supported_ext() {
  local ext="${1##*.}"
  ext="$(printf '%s' "$ext" | tr '[:upper:]' '[:lower:]')"
  case "$ext" in
    json|jsonl|ndjson|csv|xlsx|txt|md|markdown) return 0 ;;
    *) return 1 ;;
  esac
}

stage_file() {
  local src="$1"
  if [[ -L "$src" ]]; then
    echo "安全拦截：跳过符号链接（symlink）：$src"
    return 1
  fi
  if [[ ! -f "$src" ]]; then
    echo "跳过非普通文件：$src"
    return 1
  fi
  if ! is_supported_ext "$src"; then
    echo "跳过不支持的格式：$src"
    return 1
  fi
  local size
  size="$(stat -f%z "$src" 2>/dev/null || stat -c%s "$src" 2>/dev/null || echo 0)"
  if (( size > MAX_BYTES )); then
    echo "安全拦截：文件超过 64 MiB 上限：$src"
    return 1
  fi
  local base stem ext dest n tmp
  base="$(basename "$src")"
  dest="$DEST_DIR/$base"
  if [[ -L "$dest" ]]; then
    echo "安全拦截：目标路径存在符号链接（symlink），拒绝覆盖：$dest"
    return 1
  fi
  if [[ -e "$dest" ]]; then
    if [[ "$src" -ef "$dest" ]]; then
      echo "  [OK] 文件已在目标目录中（跳过重复复制）：$dest"
      return 0
    fi
    stem="${base%.*}"
    ext="${base##*.}"
    n=2
    while true; do
      dest="$DEST_DIR/${stem}-${n}.${ext}"
      if [[ -L "$dest" ]]; then
        n=$((n + 1))
        continue
      fi
      if [[ ! -e "$dest" ]]; then
        break
      fi
      if [[ "$src" -ef "$dest" ]]; then
        echo "  [OK] 文件已在目标目录中（跳过重复复制）：$dest"
        return 0
      fi
      n=$((n + 1))
    done
  fi
  tmp="$dest.tmp.$$"
  cp -p "$src" "$tmp"
  chmod 600 "$tmp"
  mv -f "$tmp" "$dest"
  echo "  [OK] 已归档：$dest"
  return 0
}

SRC_PATH="${1:-}"
COPIED=0

if [[ -z "$SRC_PATH" ]]; then
  echo "请选择整理方式 / Choose an option:"
  echo "  [0] 从剪贴板一键追加分享文案 (pbpaste)"
  echo "  [1] 拖入个人探店分享/笔记文件或文件夹 (.json/.csv/.xlsx/.txt/.md)"
  echo "  [2] 现场快速录入一条探店收藏（粘贴分享链接 + 写一句个人笔记）"
  echo "  [3] 复制内置示例文件 ($SAMPLE_NAME) 体验去重与笔记归档"
  echo "  [4] 在访达打开目标归档目录 ($DEST_DIR)"
  echo ""
  if ! read -r -p "请输入选项 [0/1/2/3/4]: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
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
        echo "剪贴板为空：请先复制大众点评门店分享文案再重试。"
        pause_if_tty
        exit 0
      fi
      NOTE_FILE="$DEST_DIR/my-dianping-notes.md"
      if [[ -L "$NOTE_FILE" ]]; then
        echo "安全拦截：目标笔记文件为符号链接（symlink），已拒绝写入。" >&2
        pause_if_tty
        exit 1
      fi
      STAMP="$(date '+%Y-%m-%d %H:%M:%S')"
      {
        if [[ -s "$NOTE_FILE" ]]; then
          echo ""
          echo "---"
          echo ""
        fi
        echo "## 大众点评剪贴板分享"
        printf '%s\n' "$CLIP_RAW"
        echo "收藏时间：${STAMP}"
      } >> "$NOTE_FILE"
      chmod 600 "$NOTE_FILE"
      COPIED=1
      echo "  [OK] 已从剪贴板追加探店文案到：$NOTE_FILE"
      ;;
    1)
      read -r -p "请将文件或文件夹拖到此窗口并按回车 / Drag file or folder here: " SRC_PATH || true
      ;;
    2)
      echo ""
      read -r -p "城市（如 上海）： " DP_CITY || true
      read -r -p "门店与分店名（如 南翔馒头殿(豫园店)）： " DP_STORE || true
      read -r -p "门店地址（可选）： " DP_ADDR || true
      read -r -p "原始大众点评链接（可选）： " DP_URL || true
      read -r -p "个人品鉴笔记 / 推荐菜： " DP_NOTE || true
      if [[ -z "${DP_STORE:-}" ]]; then
        echo "门店名不能为空，已取消。"
        exit 1
      fi
      NOTE_FILE="$DEST_DIR/my-dianping-notes.md"
      if [[ -L "$NOTE_FILE" ]]; then
        echo "安全拦截：目标笔记文件为符号链接（symlink），已拒绝写入。"
        exit 1
      fi
      STAMP="$(date '+%Y-%m-%d %H:%M:%S')"
      {
        if [[ -s "$NOTE_FILE" ]]; then
          echo ""
          echo "---"
          echo ""
        fi
        echo "## ${DP_STORE}"
        [[ -n "${DP_CITY:-}" ]] && echo "城市：${DP_CITY}"
        [[ -n "${DP_ADDR:-}" ]] && echo "地址：${DP_ADDR}"
        [[ -n "${DP_URL:-}" ]] && echo "链接：${DP_URL}"
        [[ -n "${DP_NOTE:-}" ]] && echo "探店笔记：${DP_NOTE}"
        echo "收藏时间：${STAMP}"
      } >> "$NOTE_FILE"
      chmod 600 "$NOTE_FILE"
      COPIED=1
      echo "  [OK] 已写入个人探店笔记：$NOTE_FILE"
      ;;
    3)
      SRC_PATH="$SCRIPT_DIR/$SAMPLE_NAME"
      ;;
    4)
      if [[ -t 0 && -t 1 ]]; then open "$DEST_DIR" 2>/dev/null || true; fi
      if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
        printf '%s' "$DEST_DIR" | pbcopy || true
      fi
      echo "已打开归档目录并复制路径到剪贴板：$DEST_DIR"
      pause_if_tty
      exit 0
      ;;
    *)
      echo "已取消 / Cancelled."
      exit 0
      ;;
  esac
fi

if [[ -n "$SRC_PATH" ]]; then
  SRC_PATH="$(unescape_path "$SRC_PATH")"

  if [[ ! -e "$SRC_PATH" ]]; then
    echo "错误：未找到路径：$SRC_PATH"
    pause_if_tty
    exit 1
  fi
  if [[ -L "$SRC_PATH" ]]; then
    echo "安全拦截：奇异点拒绝软链接（symlink），请选择真实文件或文件夹。"
    pause_if_tty
    exit 1
  fi
  if [[ -d "$SRC_PATH" ]]; then
    while IFS= read -r -d '' f; do
      if stage_file "$f"; then
        COPIED=$((COPIED + 1))
      fi
    done < <(find "$SRC_PATH" -maxdepth 2 -type f ! -type l -print0 2>/dev/null)
  else
    if stage_file "$SRC_PATH"; then
      COPIED=1
    fi
  fi
fi

if (( COPIED == 0 )); then
  echo "未导入任何有效文件。"
  pause_if_tty
  exit 1
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$DEST_DIR" | pbcopy || true
fi

echo ""
echo "======================================================================"
echo "  大众点评探店收藏目录已就绪 / Ready ($COPIED item(s) staged)"
echo "  路径 / Path: $DEST_DIR"
echo "  （路径已自动复制到剪贴板 / Path copied to clipboard）"
echo "======================================================================"
echo ""
echo "下一步在奇异点 Oddot 中仅需 2 步："
echo "  1. 打开奇异点 →「大众点评探店收藏」详情页（已自动检测导入目录，或点击「自动检测导入目录」）；"
echo "  2. 勾选第三方确认后点击「连接并同步」（零爬虫，按城市+门店分店名去重）。"
echo ""
pause_if_tty
