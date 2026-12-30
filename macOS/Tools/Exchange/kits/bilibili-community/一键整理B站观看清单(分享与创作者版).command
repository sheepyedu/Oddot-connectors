#!/bin/bash
set -euo pipefail

# Oddot Bilibili Community Kit Helper (Share Watchlist ?p=&t= & Approved Creator Export)
DOCS_DIR="${HOME}/Documents"
IMPORTS_ROOT="${HOME}/Documents/Oddot-Imports"
IMPORT_DIR="${HOME}/Documents/Oddot-Imports/bilibili-community"
WATCH_JSONL="${IMPORT_DIR}/watchlist.jsonl"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_JSON="${SCRIPT_DIR}/sample-bilibili-community.json"

if [[ -L "$HOME/Documents/Oddot-Imports" || -L "${IMPORT_DIR}" ]]; then
  echo "安全拦截：禁止向符号链接目录写入 / Refusing symlinked directory." >&2
  exit 1
fi
for p in "${DOCS_DIR}" "${IMPORTS_ROOT}" "${IMPORT_DIR}"; do
  if [[ -L "${p}" ]]; then
    echo "安全拦截：禁止向符号链接目录写入 / Refusing symlinked directory: ${p}" >&2
    exit 1
  fi
done

mkdir -p "${IMPORTS_ROOT}" "${IMPORT_DIR}"

for p in "${IMPORTS_ROOT}" "${IMPORT_DIR}"; do
  if [[ -L "${p}" ]]; then
    echo "安全拦截：禁止向符号链接目录写入 / Refusing symlinked directory: ${p}" >&2
    exit 1
  fi
done
chmod 700 "${IMPORT_DIR}"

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

json_escape() {
  local s="${1:-}"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  s="${s//$'\r'/}"
  s="${s//$'\n'/\\n}"
  s="${s//$'\t'/\\t}"
  printf '%s' "$s"
}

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
  local dst="$2"
  if [[ -L "${src}" ]]; then
    echo "安全拦截：禁止导入符号链接 / Symlinks are rejected for safety: ${src}" >&2
    exit 1
  fi
  if [[ ! -f "${src}" ]]; then
    echo "文件不存在 / File not found: ${src}" >&2
    exit 1
  fi
  if [[ -L "${dst}" ]]; then
    echo "安全拦截：目标文件为符号链接，已拒绝覆盖 / Refusing symlink destination: ${dst}" >&2
    exit 1
  fi
  if [[ -e "${dst}" && "${src}" -ef "${dst}" ]]; then
    echo "源与目标为同一文件，已跳过复制 / Source and destination are identical, skipped: ${dst}"
    return 0
  fi
  cp -f -- "${src}" "${dst}"
  echo "已安全复制到 / Copied safely to: ${dst}"
}

append_bilibili_record() {
  local raw_share="$1"
  local raw_title="${2:-}"
  local raw_tags="${3:-}"
  local raw_note="${4:-}"
  if [[ -L "${WATCH_JSONL}" || -L "${IMPORT_DIR}" ]]; then
    echo "安全拦截：目标文件为符号链接，已拒绝写入 / Refusing symlink output: ${WATCH_JSONL}" >&2
    exit 1
  fi
  local py_bin
  py_bin="$(find_python3 || true)"
  if [[ -n "${py_bin}" ]]; then
    "${py_bin}" -I -B - "${WATCH_JSONL}" "${raw_share}" "${raw_title}" "${raw_tags}" "${raw_note}" <<'PYEOF'
import datetime
import json
import re
import sys
import urllib.parse as urlparse
from pathlib import Path

out_path = Path(sys.argv[1])
if out_path.is_symlink() or out_path.parent.is_symlink() or out_path.parent.parent.is_symlink():
    raise SystemExit("安全拦截：禁止写入符号链接路径 / Refusing symlink output path.")

raw_share, raw_title, raw_tags, raw_note = sys.argv[2:6]
now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

url_re = re.compile(
    r"https?://(?:(?:www\.|m\.)?bilibili\.com/video/(?:BV[0-9A-Za-z]{8,14}|av\d+)/?"
    r"|b23\.tv/[A-Za-z0-9_-]+)(?:\?[^\s，。,；;】\]）)\"'<>]*)?",
    re.I,
)
bv_re = re.compile(r"\bBV([0-9A-Za-z]{8,14})\b", re.I)

m_url = url_re.search(raw_share)
link = m_url.group(0).rstrip(".,;:!?，。；：！？)）]】") if m_url else ""
m_bv = bv_re.search(link or raw_share)
bvid = ("BV" + m_bv.group(1)) if m_bv else ""

page = 1
t_val = ""
if link:
    qs = urlparse.parse_qs(urlparse.urlsplit(link).query)
    if "p" in qs and qs["p"] and qs["p"][0].isdigit():
        page = max(1, int(qs["p"][0]))
    if "t" in qs and qs["t"]:
        t_val = qs["t"][0]

tags = [t.strip().lstrip("#") for t in re.split(r"[,，;；\s]+", raw_tags) if t.strip().lstrip("#")]
record = {
    "bvid": bvid,
    "page": page,
    "t": t_val,
    "title": raw_title.strip(),
    "url": link,
    "share_text": raw_share.strip(),
    "tags": tags,
    "my_note": raw_note.strip(),
    "saved_at": now,
}
with out_path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
print(f"已安全追加 1 条 B 站观看清单记录到 / Appended 1 watchlist entry to: {out_path}")
PYEOF
  else
    local link bvid now_iso
    link="$(printf '%s' "${raw_share}" | grep -Eo 'https?://((www\.|m\.)?bilibili\.com/video/|b23\.tv/)[^[:space:]]+' | head -n 1 || true)"
    bvid="$(printf '%s' "${raw_share}" | grep -Eo 'BV[0-9A-Za-z]{8,14}' | head -n 1 || true)"
    now_iso="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    printf '{"bvid":"%s","page":1,"t":"","title":"%s","url":"%s","share_text":"%s","tags":[],"my_note":"%s","saved_at":"%s"}\n' \
      "$(json_escape "${bvid}")" "$(json_escape "${raw_title}")" "$(json_escape "${link}")" "$(json_escape "${raw_share}")" "$(json_escape "${raw_note}")" "${now_iso}" >> "${WATCH_JSONL}"
    echo "已安全追加 1 条 B 站观看清单记录到 / Appended 1 watchlist entry to: ${WATCH_JSONL}"
  fi
  chmod 600 "${WATCH_JSONL}" 2>/dev/null || true
}

cat <<'BANNER'
======================================================================
  Oddot 奇异点 · B 站观看清单（分享链接分P时间戳与创作者导出助手）
  Bilibili Share Watchlist (?p=&t=) & Approved Creator Export Helper
======================================================================
  互补说明与隐私保障 / Complementary Edition & Privacy Notice:
  - 与「B 站收藏快照 (bilibili-shelf)」互补使用：
    模式一：整理带 ?p= 分P 与 ?t= 时间戳的分享链接与个人学习笔记，
            按 (BV号, 分P) 精准去重，不同分P互不覆盖。
    模式二：本地导入官方 bilibili/toy 或获批创作者 OpenAPI 指标 JSON。
  - 全程 100% 本机离线，无需登录，绝不读取 SESSDATA 或 Cookie。
======================================================================
BANNER

echo ""
echo "导入目录 / Import folder: ${IMPORT_DIR}"
echo ""
echo "请选择操作 / Choose an action:"
echo "  [0] 从剪贴板一键追加分享文案 (pbpaste)"
echo "      Quick-append Bilibili share link (?p=&t=) from macOS clipboard"
echo "  [1] 添加 B 站分享链接（支持 ?p= 分P 与 ?t= 空降时间戳）及笔记"
echo "      Add a Bilibili video share link (?p=&t=) & personal note"
echo "  [2] 导入官方 bilibili/toy 或获批创作者 OpenAPI JSON 导出文件"
echo "      Import an approved creator OpenAPI / bilibili/toy JSON export"
echo "  [3] 复制内置示例文件 (sample-bilibili-community.json) 体验双模式"
echo "      Copy sample-bilibili-community.json into import folder"
echo "  [Q] 仅打开导入目录或退出 / Exit and open import folder"
echo ""
if ! read -r -p "请输入选项 [0-3/Q] (默认 1): " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
CHOICE="${CHOICE:-1}"

case "${CHOICE}" in
  0)
    if ! command -v pbpaste >/dev/null 2>&1; then
      echo "错误：当前系统未检测到 pbpaste 命令。" >&2
      pause_if_tty
      exit 1
    fi
    CLIP_SHARE="$(pbpaste | head -c 1048577 || true)"
    if (( ${#CLIP_SHARE} > 1048576 )); then
      echo "安全拦截：剪贴板内容超过 1 MiB 上限。" >&2
      pause_if_tty
      exit 1
    fi
    if [[ -z "${CLIP_SHARE//[[:space:]]/}" ]]; then
      echo "剪贴板为空，请先复制 B 站视频分享链接再重试。"
      pause_if_tty
      exit 0
    fi
    append_bilibili_record "${CLIP_SHARE}" "" "" ""
    ;;
  1)
    echo ""
    if [[ -L "${WATCH_JSONL}" ]]; then
      echo "安全拦截：目标文件为符号链接，已拒绝写入 / Refusing symlink output: ${WATCH_JSONL}" >&2
      exit 1
    fi
    read -r -p "请粘贴 B 站视频链接或分享文本 / Paste Bilibili URL or share text: " RAW_SHARE || RAW_SHARE=""
    if [[ -z "${RAW_SHARE}" ]]; then
      echo "未输入内容，已跳过 / Empty input, skipped."
      exit 0
    fi
    read -r -p "视频标题（可选，回车自动提取）/ Title (optional): " RAW_TITLE || RAW_TITLE=""
    read -r -p "标签（空格或逗号分隔，可选）/ Tags (optional): " RAW_TAGS || RAW_TAGS=""
    read -r -p "观看笔记（可选）/ Watch note (optional): " RAW_NOTE || RAW_NOTE=""
    append_bilibili_record "${RAW_SHARE}" "${RAW_TITLE}" "${RAW_TAGS}" "${RAW_NOTE}"
    ;;
  2)
    echo ""
    read -r -p "请拖入本地创作者导出 JSON/CSV 文件并回车 / Drag creator export file here: " RAW_PATH || RAW_PATH=""
    SRC_PATH="$(clean_path "${RAW_PATH}")"
    if [[ -z "${SRC_PATH}" ]]; then
      echo "未选择文件，已跳过 / No file provided, skipped."
      exit 0
    fi
    DST_PATH="${IMPORT_DIR}/$(basename -- "${SRC_PATH}")"
    safe_copy_file "${SRC_PATH}" "${DST_PATH}"
    ;;
  3)
    if [[ -f "${SAMPLE_JSON}" ]]; then
      safe_copy_file "${SAMPLE_JSON}" "${IMPORT_DIR}/sample-bilibili-community.json"
    else
      echo "未找到 sample-bilibili-community.json / Sample file not found." >&2
      exit 1
    fi
    ;;
  q|Q)
    echo "已退出 / Done."
    ;;
  *)
    echo "无效选项 / Invalid choice: ${CHOICE}" >&2
    exit 1
    ;;
esac

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "${IMPORT_DIR}" | pbcopy || true
  echo "导入目录路径已复制到剪贴板 / Folder path copied to clipboard."
fi

echo ""
echo "下一步 / Next step:"
echo "  在奇异点 (Oddot) 打开「B 站观看清单（分享与创作者版）」，选择："
echo "  ${IMPORT_DIR}"
echo "  点击「连接并同步」即可离线检索分P笔记、空降时间与创作者数据。"

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "${IMPORT_DIR}" || true
fi

pause_if_tty
