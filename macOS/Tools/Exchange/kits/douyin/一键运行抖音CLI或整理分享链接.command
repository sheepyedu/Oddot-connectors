#!/bin/bash
set -euo pipefail

# Oddot Douyin Kit Helper (Official douyin-open-cli & Safe Share Link Organizer)
IMPORT_DIR="${HOME}/Documents/Oddot-Imports/douyin"
OUTPUT_JSON="${IMPORT_DIR}/latest.json"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_JSON="${SCRIPT_DIR}/sample-douyin.json"
TMP_NOTES=""
trap '[[ -n "${TMP_NOTES:-}" ]] && rm -f "${TMP_NOTES}"' EXIT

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

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Organizes Douyin official CLI exports or shared links into ${IMPORT_DIR}."
  exit 0
fi

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "${IMPORT_DIR}" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "${IMPORT_DIR}"
chmod 700 "${IMPORT_DIR}"

save_share_notes_from_file() {
  local src_file="$1"
  if [[ -L "${OUTPUT_JSON}" || -L "${IMPORT_DIR}" ]]; then
    echo "安全提示：拒绝写入符号链接目标 / Refusing to write to symlink: ${OUTPUT_JSON}" >&2
    exit 1
  fi
  local py_bin
  py_bin="$(find_python3 || true)"
  if [[ -n "${py_bin}" ]]; then
    "${py_bin}" -I -B - "${src_file}" "${OUTPUT_JSON}" <<'PYEOF'
import datetime
import json
import re
import sys
from pathlib import Path

src_path = Path(sys.argv[1])
out_path = Path(sys.argv[2])
text = src_path.read_text(encoding="utf-8", errors="replace")

url_re = re.compile(r"https://(?:www\.douyin\.com|v\.douyin\.com|www\.iesdouyin\.com|m\.douyin\.com)/[^\s\"'<>，。；;！!）)\]]+", re.I)
id_re = re.compile(r"(?:/(?:video|note|share/video)/|[?&](?:modal_id|item_ids|aweme_id)=)(\d{8,24})", re.I)
short_re = re.compile(r"https://v\.douyin\.com/([A-Za-z0-9_-]{4,32})/?", re.I)
author_re = re.compile(r"看看【([^】]{1,64}?)的作品】")

now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
items = []
seen = set()

for raw_line in text.splitlines():
    line = raw_line.strip()
    if not line:
        continue
    m_url = url_re.search(line)
    if not m_url:
        continue
    link = m_url.group(0).rstrip(".,;:!?，。；：！？)）]】")
    m_id = id_re.search(link)
    if m_id:
        aid = m_id.group(1)
    else:
        m_s = short_re.search(link)
        aid = ("short_" + m_s.group(1)) if m_s else ""
    if aid and aid in seen:
        continue
    if aid:
        seen.add(aid)
    m_a = author_re.search(line)
    author = m_a.group(1).strip() if m_a else ""
    cleaned = url_re.sub(" ", line)
    cleaned = re.sub(r"^\s*\d+(?:\.\d+)?\s*", "", cleaned)
    cleaned = re.sub(r"复制打开抖音[，,\s]*看看(?:【[^】]+】)?", " ", cleaned)
    cleaned = re.sub(r"\b\d{2}/\d{2}\s+[A-Za-z0-9@./_-]{2,20}\b", " ", cleaned)
    title = re.sub(r"\s+", " ", cleaned).strip(" -—|:：")
    items.append({
        "aweme_id": aid,
        "title": title,
        "author": author,
        "url": link,
        "source_kind": "share_link",
        "collected_at": now,
    })

if not items:
    print("未识别到有效的抖音分享链接，未覆盖现有文件。")
    print("No valid Douyin share links found; existing file was left unchanged.")
    sys.exit(0)

if out_path.is_symlink() or out_path.parent.is_symlink():
    print("安全提示：拒绝写入符号链接目标 / Refusing to write to symlink:", out_path, file=sys.stderr)
    sys.exit(1)

payload = {
    "source": "oddot-douyin-share-helper",
    "exported_at": now,
    "share_links": items,
}
out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"已写入 {len(items)} 条分享记录到 / Saved {len(items)} items to: {out_path}")
PYEOF
  else
    local now_iso link esc_link esc_title count=0 entries="" line
    now_iso="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    while IFS= read -r line || [[ -n "${line}" ]]; do
      link="$(printf '%s' "${line}" | grep -Eo 'https://(www\.douyin\.com|v\.douyin\.com|www\.iesdouyin\.com|m\.douyin\.com)/[^[:space:]]+' | head -n 1 || true)"
      if [[ -z "${link}" ]]; then
        continue
      fi
      esc_link="$(json_escape "${link}")"
      esc_title="$(json_escape "${line}")"
      if (( count > 0 )); then
        entries+=","
      fi
      entries+="{\"aweme_id\":\"\",\"title\":\"${esc_title}\",\"author\":\"\",\"url\":\"${esc_link}\",\"source_kind\":\"share_link\",\"collected_at\":\"${now_iso}\"}"
      count=$((count + 1))
    done < "${src_file}"
    if (( count == 0 )); then
      echo "未识别到有效的抖音分享链接，未覆盖现有文件。"
      return 0
    fi
    local tmp_json="${OUTPUT_JSON}.tmp.$$"
    printf '{"source":"oddot-douyin-share-helper","exported_at":"%s","share_links":[%s]}\n' "${now_iso}" "${entries}" > "${tmp_json}"
    chmod 600 "${tmp_json}"
    mv -f "${tmp_json}" "${OUTPUT_JSON}"
    echo "已写入 ${count} 条分享记录到 / Saved ${count} items to: ${OUTPUT_JSON}"
  fi
}

cat <<'BANNER'
======================================================================
  Oddot 奇异点 · 抖音（官方 douyin-open-cli 与分享链接整理助手）
  Douyin Official CLI & Safe Share-Link Organizer
======================================================================
  安全提示 / Security Notice:
  - 仅使用官方 douyin-open-cli 或您主动复制的抖音分享链接。
  - 请勿使用已归档或非官方第三方爬虫、抓包工具或 Cookie 提取插件，
    避免触发账号风控、违反平台服务条款或泄露个人隐私。
  - Never use archived third-party scrapers or cookie-stealing tools.
======================================================================
BANNER

echo ""
echo "导入目录 / Import folder: ${IMPORT_DIR}"
echo ""
echo "请选择操作 / Choose an action:"
echo "  [0] 从剪贴板一键追加分享文案 (pbpaste)"
echo "      Quick-save Douyin share text/URL from macOS clipboard"
echo "  [1] 检查或运行官方 douyin-open-cli 导出作品与字幕"
echo "      Check or run official douyin-open-cli export"
echo "  [2] 粘贴抖音分享口令/链接并安全整理为 latest.json"
echo "      Paste Douyin share links/notes into latest.json"
echo "  [3] 复制示例模板 (sample-douyin.json) 并打开导入目录"
echo "      Copy sample template and open import folder in Finder"
echo "  [4] 打开抖音开放平台文档 (https://developer.open-douyin.com)"
echo "      Open Douyin Open Platform docs"
echo ""
if ! read -r -p "请输入选项 [0-4] (默认 2): " CHOICE; then
  echo "已退出（无交互输入）。"
  exit 0
fi
CHOICE="${CHOICE:-2}"

case "${CHOICE}" in
  0)
    if ! command -v pbpaste >/dev/null 2>&1; then
      echo "错误：当前系统未检测到 pbpaste 命令。" >&2
      pause_if_tty
      exit 1
    fi
    TMP_NOTES="$(mktemp "${TMPDIR:-/tmp}/oddot_douyin.XXXXXX")"
    pbpaste | head -c 1048577 > "${TMP_NOTES}" || true
    CLIP_SZ="$(wc -c < "${TMP_NOTES}" | tr -d '[:space:]')"
    if (( CLIP_SZ > 1048576 )); then
      echo "安全拦截：剪贴板内容超过 1 MiB 上限。" >&2
      pause_if_tty
      exit 1
    fi
    if [[ ! -s "${TMP_NOTES}" ]]; then
      echo "剪贴板为空，请先复制抖音分享链接或口令再重试。"
      pause_if_tty
      exit 0
    fi
    save_share_notes_from_file "${TMP_NOTES}"
    ;;
  1)
    echo ""
    if [[ -L "${OUTPUT_JSON}" ]]; then
      echo "安全提示：目标路径是符号链接，已拒绝写入：${OUTPUT_JSON}" >&2
      pause_if_tty
      exit 1
    fi
    if command -v douyin-open-cli >/dev/null 2>&1; then
      echo "已检测到官方 douyin-open-cli: $(command -v douyin-open-cli)"
      echo "正在尝试只读导出到 ${OUTPUT_JSON} ..."
      if douyin-open-cli export --format json --output "${OUTPUT_JSON}"; then
        chmod 600 "${OUTPUT_JSON}" 2>/dev/null || true
        echo "导出成功 / Export saved to: ${OUTPUT_JSON}"
      else
        echo ""
        echo "提示：请先在终端完成官方 douyin-open-cli 授权配置，或改用选项 [0]/[2] 整理分享链接。"
        echo "Hint: Complete official douyin-open-cli setup first, or use option [0]/[2] for share links."
      fi
    else
      echo "未检测到 douyin-open-cli。"
      echo "请前往抖音开放平台查阅官方安装说明：https://developer.open-douyin.com"
      echo "如果您暂未申请开放平台权限，可直接重新运行本脚本并选择 [0] 或 [2] 整理分享链接。"
    fi
    ;;
  2)
    echo ""
    echo "请粘贴一条或多条抖音分享口令或视频链接（每行一条），输入完成后按 Ctrl-D 结束："
    echo "Paste one or more Douyin share links/notes (one per line), then press Ctrl-D:"
    echo "----------------------------------------------------------------------"
    TMP_NOTES="$(mktemp "${TMPDIR:-/tmp}/oddot_douyin.XXXXXX")"
    cat > "${TMP_NOTES}"
    save_share_notes_from_file "${TMP_NOTES}"
    ;;
  3)
    if [[ -L "${OUTPUT_JSON}" ]]; then
      echo "安全提示：目标路径是符号链接，已拒绝覆盖 / Refusing to overwrite symlink: ${OUTPUT_JSON}" >&2
      pause_if_tty
      exit 1
    fi
    if [[ -f "${SAMPLE_JSON}" && ! -L "${SAMPLE_JSON}" ]]; then
      if [[ -e "${OUTPUT_JSON}" && "${SAMPLE_JSON}" -ef "${OUTPUT_JSON}" ]]; then
        echo "示例模板已在导入目录中：${OUTPUT_JSON}"
      else
        TMP_CP="${OUTPUT_JSON}.tmp.$$"
        cp -p -- "${SAMPLE_JSON}" "${TMP_CP}"
        chmod 600 "${TMP_CP}"
        mv -f "${TMP_CP}" "${OUTPUT_JSON}"
        echo "已复制示例模板到 / Copied sample template to: ${OUTPUT_JSON}"
      fi
    else
      echo "未找到同目录示例文件 sample-douyin.json，仅打开导入目录。"
    fi
    ;;
  4)
    if [[ -t 0 ]] && command -v open >/dev/null 2>&1; then
      open "https://developer.open-douyin.com" || true
    fi
    ;;
  *)
    echo "无效选项 / Invalid option: ${CHOICE}"
    pause_if_tty
    exit 1
    ;;
esac

echo ""
echo "下一步 / Next step:"
echo "  打开奇异点「抖音（开放 CLI 与分享导入）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "${IMPORT_DIR}" 2>/dev/null || true
fi
echo ""
pause_if_tty
