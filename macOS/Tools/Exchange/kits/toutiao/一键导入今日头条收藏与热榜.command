#!/bin/bash
set -euo pipefail

# Oddot Toutiao Kit Helper (Personal Bookmarks & Isolated Public Hot-Board)
DOCS_DIR="${HOME}/Documents"
IMPORTS_ROOT="${HOME}/Documents/Oddot-Imports"
IMPORT_DIR="${HOME}/Documents/Oddot-Imports/toutiao"
PERSONAL_JSONL="${IMPORT_DIR}/personal-notes.jsonl"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_JSON="${SCRIPT_DIR}/sample-toutiao.json"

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

append_toutiao_record() {
  local raw_share="$1"
  local raw_title="${2:-}"
  local raw_tags="${3:-}"
  local raw_note="${4:-}"
  if [[ -L "${PERSONAL_JSONL}" || -L "${IMPORT_DIR}" ]]; then
    echo "安全拦截：目标文件为符号链接，已拒绝写入 / Refusing symlink output: ${PERSONAL_JSONL}" >&2
    exit 1
  fi
  local py_bin
  py_bin="$(find_python3 || true)"
  if [[ -n "${py_bin}" ]]; then
    "${py_bin}" -I -B - "${PERSONAL_JSONL}" "${raw_share}" "${raw_title}" "${raw_tags}" "${raw_note}" <<'PYEOF'
import datetime
import json
import re
import sys
from pathlib import Path

out_path = Path(sys.argv[1])
if out_path.is_symlink() or out_path.parent.is_symlink() or out_path.parent.parent.is_symlink():
    raise SystemExit("安全拦截：禁止写入符号链接路径 / Refusing symlink output path.")

raw_share, raw_title, raw_tags, raw_note = sys.argv[2:6]
now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

url_re = re.compile(
    r"https?://(?:(?:www\.|m\.)?toutiao\.com/(?:article|group|trending|w|is)/[A-Za-z0-9_-]+/?"
    r"|(?:www\.|m\.)?toutiao\.com/[ai]\d{6,24}/?)(?:\?[^\s，。,；;】\]）)\"'<>]*)?",
    re.I,
)
id_re = re.compile(
    r"(?:toutiao\.com/(?:article|group|trending|w)/(\d{6,24})"
    r"|toutiao\.com/[ai](\d{6,24})"
    r"|[?&](?:article_id|group_id|item_id)=(\d{6,24}))",
    re.I,
)

m_url = url_re.search(raw_share)
link = m_url.group(0).rstrip(".,;:!?，。；：！？)）]】") if m_url else ""
m_id = id_re.search(link) if link else None
article_id = next((g for g in m_id.groups() if g), "") if m_id else ""
tags = [t.strip().lstrip("#") for t in re.split(r"[,，;；\s]+", raw_tags) if t.strip().lstrip("#")]

record = {
    "article_id": article_id,
    "title": raw_title.strip(),
    "url": link,
    "share_text": raw_share.strip(),
    "tags": tags,
    "my_note": raw_note.strip(),
    "is_hot_board": False,
    "collected_at": now,
}
with out_path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
print(f"已安全追加 1 条个人阅读备注到 / Appended 1 personal note to: {out_path}")
PYEOF
  else
    local link now_iso
    link="$(printf '%s' "${raw_share}" | grep -Eo 'https?://(www\.|m\.)?toutiao\.com/[^[:space:]]+' | head -n 1 || true)"
    now_iso="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    printf '{"article_id":"","title":"%s","url":"%s","share_text":"%s","tags":[],"my_note":"%s","is_hot_board":false,"collected_at":"%s"}\n' \
      "$(json_escape "${raw_title}")" "$(json_escape "${link}")" "$(json_escape "${raw_share}")" "$(json_escape "${raw_note}")" "${now_iso}" >> "${PERSONAL_JSONL}"
    echo "已安全追加 1 条个人阅读备注到 / Appended 1 personal note to: ${PERSONAL_JSONL}"
  fi
  chmod 600 "${PERSONAL_JSONL}" 2>/dev/null || true
}

cat <<'BANNER'
======================================================================
  Oddot 奇异点 · 今日头条（个人收藏备注与公共热榜隔离导入助手）
  Toutiao Personal Bookmarks & Isolated Hot-News Bridge Helper
======================================================================
  隔离与合规提示 / Isolation & Compliance Notice:
  - 个人分享文章与阅读备注默认标记为个人记录 (mine=1)。
  - 公共热榜（含社区 xiedeming/ai-news-mcp 桥接或热榜 JSON）
    严格与个人阅读隔离 (mine=0)，标题带「头条热榜（非个人阅读）」并附抓取时间。
  - 零账号登录、零 Cookie 采集、绝不绕过验证码。
======================================================================
BANNER

echo ""
echo "导入目录 / Import folder: ${IMPORT_DIR}"
echo ""
echo "请选择操作 / Choose an action:"
echo "  [0] 从剪贴板一键追加分享文案 (pbpaste)"
echo "      Quick-append Toutiao article share text/URL from macOS clipboard"
echo "  [1] 添加个人分享的头条文章链接与阅读备注（写入 personal-notes.jsonl）"
echo "      Add a personal shared Toutiao article link & reading note"
echo "  [2] 导入本地收藏文件或公共热榜 JSON（.json / .jsonl / .csv / .txt）"
echo "      Import a local bookmarks or hot-board JSON/CSV/TXT file"
echo "  [3] 复制内置示例文件 (sample-toutiao.json) 查看个人与热榜隔离效果"
echo "      Copy sample-toutiao.json into import folder"
echo "  [4] 显示社区热榜本地 MCP 桥接配置说明 (xiedeming/ai-news-mcp)"
echo "      Show local read-only MCP bridge setup guide"
echo "  [Q] 退出 / Exit"
echo ""
if ! read -r -p "请输入选项 [0-4/Q] (默认 1): " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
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
      echo "剪贴板为空，请先复制头条分享链接或文案再重试。"
      pause_if_tty
      exit 0
    fi
    append_toutiao_record "${CLIP_SHARE}" "" "" ""
    ;;
  1)
    echo ""
    if [[ -L "${PERSONAL_JSONL}" ]]; then
      echo "安全拦截：目标文件为符号链接，已拒绝写入 / Refusing symlink output: ${PERSONAL_JSONL}" >&2
      exit 1
    fi
    read -r -p "请粘贴头条文章链接或分享文本 / Paste Toutiao link or text: " RAW_SHARE || RAW_SHARE=""
    if [[ -z "${RAW_SHARE}" ]]; then
      echo "未输入内容，已跳过 / Empty input, skipped."
      exit 0
    fi
    read -r -p "文章标题（可选）/ Article title (optional): " RAW_TITLE || RAW_TITLE=""
    read -r -p "个人标签（空格或逗号分隔，可选）/ Tags (optional): " RAW_TAGS || RAW_TAGS=""
    read -r -p "阅读备注（可选）/ Reading note (optional): " RAW_NOTE || RAW_NOTE=""
    append_toutiao_record "${RAW_SHARE}" "${RAW_TITLE}" "${RAW_TAGS}" "${RAW_NOTE}"
    ;;
  2)
    echo ""
    read -r -p "请拖入本地收藏或热榜文件并回车 / Drag local file here: " RAW_PATH || RAW_PATH=""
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
      safe_copy_file "${SAMPLE_JSON}" "${IMPORT_DIR}/sample-toutiao.json"
    else
      echo "未找到 sample-toutiao.json / Sample file not found." >&2
      exit 1
    fi
    ;;
  4)
    echo ""
    echo "第三方社区公共热榜 MCP 桥接参考项目："
    echo "  https://github.com/xiedeming/ai-news-mcp"
    echo ""
    echo "在您本机启动只读 Streamable HTTP MCP 后，可在奇异点「今日头条」范围栏填写："
    echo "  http://127.0.0.1:8080/mcp"
    echo "提示：奇异点仅允许本机/局域网只读连接，自动隔离公共热榜 (mine=0) 与个人阅读 (mine=1)。"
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
echo "  在奇异点 (Oddot) 打开「今日头条（收藏备注与热榜桥）」，选择："
echo "  ${IMPORT_DIR}"
echo "  （或填写本机热榜 MCP 地址）并点击「连接并同步」。"

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "${IMPORT_DIR}" || true
fi

pause_if_tty
