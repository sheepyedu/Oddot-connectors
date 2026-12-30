#!/bin/bash
set -euo pipefail

OUT_DIR="$HOME/Documents/Oddot-Imports/xiaohongshu-community"
ARCHIVE_FILE="$OUT_DIR/notes.jsonl"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="$SCRIPT_DIR/sample-xiaohongshu.json"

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

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Safely stages Xiaohongshu shared notes/links into $OUT_DIR."
  exit 0
fi

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$OUT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

write_xhs_record() {
  local share_text="$1"
  local custom_title="${2:-}"
  local custom_tags="${3:-}"
  local my_note="${4:-}"

  if [[ -L "$ARCHIVE_FILE" || -L "$OUT_DIR" ]]; then
    echo "安全拦截：目标归档文件为软链接，拒绝写入：$ARCHIVE_FILE" >&2
    exit 1
  fi

  local py_bin
  py_bin="$(find_python3 || true)"
  if [[ -n "$py_bin" ]]; then
    "$py_bin" -I -B - "$ARCHIVE_FILE" "$share_text" "$custom_title" "$custom_tags" "$my_note" <<'PYEOF'
import datetime, json, re, sys
from pathlib import Path

archive = Path(sys.argv[1])
share_text, custom_title, custom_tags, my_note = sys.argv[2:6]

url_re = re.compile(
    r"https?://(?:(?:www\.)?xiaohongshu\.com/(?:explore|discovery/item|user/profile/[^/\s]+|notes)/[A-Za-z0-9_-]+"
    r"|(?:www\.)?xhslink\.com/[A-Za-z0-9/_-]+)(?:\?[^\s，。,；;】\]）)\"'<>]*)?",
    re.IGNORECASE,
)
id_re = re.compile(
    r"xiaohongshu\.com/(?:explore|discovery/item|user/profile/[^/\s]+|notes)/([A-Za-z0-9_-]{6,64})",
    re.IGNORECASE,
)
m_url = url_re.search(share_text)
found_url = m_url.group(0).rstrip("，。,；;】])）") if m_url else ""
m_id = id_re.search(found_url) if found_url else None
note_id = m_id.group(1) if m_id else ""

tags = []
for part in re.split(r"[,，;/；|\s]+", custom_tags.strip()):
    clean = part.strip().lstrip("#").rstrip("#")
    if clean and clean not in tags:
        tags.append(clean)
for ht in re.findall(r"#([^#\s\[\]()（）,，。;；]{1,40})(?:\[话题\])?#?", share_text):
    if ht and ht not in tags:
        tags.append(ht)

rec = {
    "note_id": note_id,
    "title": custom_title.strip(),
    "url": found_url,
    "tags": tags,
    "my_note": my_note.strip(),
    "share_text": share_text.strip(),
    "collected_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
}
if archive.is_symlink() or archive.parent.is_symlink():
    raise SystemExit("Refusing to write through symlink.")
with archive.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
print(f"已安全追加 1 条收藏笔记到：{archive}")
PYEOF
  else
    local found_url now_iso esc_title esc_url esc_note esc_share
    found_url="$(printf '%s' "$share_text" | grep -Eoi 'https?://((www\.)?xiaohongshu\.com/(explore|discovery/item|notes)/[A-Za-z0-9_-]+|(www\.)?xhslink\.com/[A-Za-z0-9/_-]+)' | head -n 1 || true)"
    now_iso="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    esc_title="$(json_escape "$custom_title")"
    esc_url="$(json_escape "$found_url")"
    esc_note="$(json_escape "$my_note")"
    esc_share="$(json_escape "$share_text")"
    printf '{"note_id":"","title":"%s","url":"%s","tags":[],"my_note":"%s","share_text":"%s","collected_at":"%s"}\n' \
      "$esc_title" "$esc_url" "$esc_note" "$esc_share" "$now_iso" >> "$ARCHIVE_FILE"
    echo "已安全追加 1 条收藏笔记到：$ARCHIVE_FILE"
  fi
  chmod 600 "$ARCHIVE_FILE" 2>/dev/null || true
  echo "下一步：打开奇异点「小红书收藏（安全导入 / 社区桥）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
}

append_from_clipboard() {
  if ! command -v pbpaste >/dev/null 2>&1; then
    echo "错误：当前系统未检测到 pbpaste 命令。" >&2
    return 1
  fi
  local clip_text
  clip_text="$(pbpaste | head -c 1048577 || true)"
  if (( ${#clip_text} > 1048576 )); then
    echo "安全拦截：剪贴板内容超过 1 MiB 上限。" >&2
    return 1
  fi
  if [[ -z "${clip_text//[[:space:]]/}" ]]; then
    echo "剪贴板为空：请先复制小红书分享文案或链接再重试。"
    return 0
  fi
  write_xhs_record "$clip_text" "" "" ""
}

append_shared_note() {
  echo ""
  echo "【安全离线收录 · 零封号风险】"
  echo "请粘贴手机端小红书分享文本或链接（支持 xhslink.com 或 xiaohongshu.com/explore/...）："
  echo "Paste shared Xiaohongshu text or URL:"
  read -r share_text || share_text=""
  if [[ -z "${share_text// /}" ]]; then
    echo "内容为空，已返回菜单。"
    return
  fi

  echo "可选：输入自定义标题（留空则自动从分享文本提取）："
  read -r custom_title || custom_title=""
  echo "可选：输入标签（空格或逗号分隔，例如 咖啡 手冲）："
  read -r custom_tags || custom_tags=""
  echo "可选：输入你的个人笔记/备注（原链接日后失效后仍完整保留）："
  read -r my_note || my_note=""

  write_xhs_record "$share_text" "$custom_title" "$custom_tags" "$my_note"
}

import_exported_file() {
  echo ""
  echo "请将已导出的 JSON / JSONL / CSV / TXT / MD 文件（或文件夹）拖入本窗口并按回车："
  echo "Drag an exported JSON/JSONL/CSV/TXT/MD file or folder here and press Enter:"
  read -r raw_input || raw_input=""
  local src
  src="$(clean_path "$raw_input")"
  if [[ -z "$src" ]]; then
    echo "未输入路径，已返回菜单。"
    return
  fi
  if [[ -L "$src" ]]; then
    echo "安全拦截：拒绝读取符号链接。"
    return
  fi
  if [[ ! -e "$src" ]]; then
    echo "未找到路径：$src"
    return
  fi

  local copied=0
  if [[ -d "$src" ]]; then
    while IFS= read -r -d '' f; do
      if [[ -L "$f" ]]; then
        continue
      fi
      local sz
      sz="$(stat -f%z "$f" 2>/dev/null || stat -c%s -- "$f")"
      if (( sz > 67108864 )); then
        echo "跳过超大文件 (>64 MiB)：$f"
        continue
      fi
      local base dest
      base="$(basename -- "$f")"
      dest="$OUT_DIR/$base"
      if [[ -L "$dest" ]]; then
        echo "安全拦截：跳过软链接目标：$dest" >&2
        continue
      fi
      if [[ -e "$dest" && "$f" -ef "$dest" ]]; then
        continue
      fi
      if [[ -e "$dest" ]]; then
        dest="$OUT_DIR/$(date +%Y%m%d-%H%M%S)-$base"
      fi
      cp -p -- "$f" "$dest"
      chmod 600 "$dest"
      copied=$((copied + 1))
    done < <(find "$src" -maxdepth 2 -type f \( -iname '*.json' -o -iname '*.jsonl' -o -iname '*.ndjson' -o -iname '*.csv' -o -iname '*.txt' -o -iname '*.md' \) -print0)
  else
    local lower_ext
    lower_ext="$(printf '%s' "${src##*.}" | tr '[:upper:]' '[:lower:]')"
    if [[ "$lower_ext" != "json" && "$lower_ext" != "jsonl" && "$lower_ext" != "ndjson" && "$lower_ext" != "csv" && "$lower_ext" != "txt" && "$lower_ext" != "md" ]]; then
      echo "格式不支持：仅支持 .json / .jsonl / .ndjson / .csv / .txt / .md。"
      return
    fi
    local sz
    sz="$(stat -f%z "$src" 2>/dev/null || stat -c%s -- "$src")"
    if (( sz > 67108864 )); then
      echo "安全拦截：单文件超过 64 MiB 上限。"
      return
    fi
    local base dest
    base="$(basename -- "$src")"
    dest="$OUT_DIR/$base"
    if [[ -L "$dest" ]]; then
      echo "安全拦截：目标文件为软链接，拒绝覆盖：$dest" >&2
      return
    fi
    if [[ -e "$dest" && "$src" -ef "$dest" ]]; then
      echo "文件已在导入目录中，跳过重复复制：$dest"
      return
    fi
    if [[ -e "$dest" ]]; then
      dest="$OUT_DIR/$(date +%Y%m%d-%H%M%S)-$base"
    fi
    cp -p -- "$src" "$dest"
    chmod 600 "$dest"
    copied=1
  fi

  echo ""
  echo "已导入 $copied 个文件到：$OUT_DIR"
  echo "下一步：打开奇异点「小红书收藏（安全导入 / 社区桥）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
}

show_mcp_safety_disclaimer() {
  cat <<'EOF'

======================================================================
  【重要风险披露与安全说明 · 本机社区 MCP 桥接】
  [Risk Disclosure · Optional Self-Hosted Read-Only xiaohongshu-mcp]
======================================================================

1. 为什么奇异点默认推荐「安全本地导入」（选项 0 / 1 / 2）？
   - 零账号登录、不提取 Cookie、无自动化浏览器行为，零封号/限流风险。
   - 你的个人备注和原链接保存在本地，即便原笔记被删或短链过期依然可检索。

2. 自托管社区桥接的已知平台风控风险（请充分知情后再决定）：
   - 开源社区项目（参考 xiaohongshu-mcp #632 / #720 与 OpenCLI #677 / #962）
     存在大量用户反馈：自动化访问可能触发频繁滑块验证、登录态失效、限频，
     严重时可能导致账号功能受限或封禁。
   - 本连接器并非小红书官方接口，请遵守平台服务条款并自行承担使用风险。

3. 若你仍选择在本机运行只读 xiaohongshu-mcp：
   - 仅在受信任本机运行（例如 http://127.0.0.1:18060/mcp），切勿暴露公网。
   - 在奇异点「小红书收藏（安全导入 / 社区桥）」的范围框中填入本机地址。
   - 奇异点硬性安全护栏：
     * 仅允许严格只读检索类工具标为 [read]；
     * 所有 publish / post / comment / reply / like / collect /
       favorite / follow / delete / login 类工具全部强制锁定为 [write]；
     * 绝不绕过验证码、人机校验或登录墙；遇拦截立即停止并保留原有缓存。

======================================================================
EOF
}

while true; do
  echo ""
  echo "=================================================================="
  echo "  奇异点 · 小红书收藏整理助手（安全离线导入 / 社区桥接）"
  echo "  Oddot  · Xiaohongshu Notes Helper (Safe Import / Local Bridge)"
  echo "------------------------------------------------------------------"
  echo "  本地归档目录 / Local archive: $OUT_DIR"
  echo "  安全默认：零账号登录、零爬虫、原链接过期后仍保留你的笔记。"
  echo "=================================================================="
  echo "  [0] 从剪贴板一键追加分享文案 (pbpaste)"
  echo "      Quick-append shared XHS text/URL from macOS clipboard"
  echo "  [1] 粘贴小红书分享链接与个人笔记 -> 追加到 notes.jsonl（推荐·零风控）"
  echo "      Paste shared XHS links & notes to notes.jsonl (zero ban risk)"
  echo "  [2] 导入已有 JSON / JSONL / CSV / TXT / MD 收藏导出文件"
  echo "      Import exported JSON/JSONL/CSV/TXT/MD into Oddot-Imports"
  echo "  [3] 查看自托管只读 xiaohongshu-mcp 的风险披露与配置说明"
  echo "      Show safety disclaimer & self-hosted read-only MCP instructions"
  echo "  [Q] 退出 / Exit"
  echo ""
  if ! read -r -p "请选择操作编号 [0/1/2/3/Q]: " choice; then
    echo "已退出。/ Bye."
    break
  fi
  case "$choice" in
    0) append_from_clipboard ;;
    1) append_shared_note ;;
    2) import_exported_file ;;
    3) show_mcp_safety_disclaimer ;;
    q|Q|"") echo "已退出。/ Bye."; break ;;
    *) echo "无效选项，请输入 0-3 或 Q。" ;;
  esac
  if [[ ! -t 0 ]]; then
    break
  fi
done

pause_if_tty
