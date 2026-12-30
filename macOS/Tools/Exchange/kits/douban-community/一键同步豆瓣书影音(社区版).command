#!/bin/bash
set -euo pipefail

OUT_DIR="$HOME/Documents/Oddot-Imports/douban-community"
TMP_XML=""
trap 'rm -f "${TMP_XML:-}"' EXIT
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

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$OUT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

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

import_local_archive() {
  echo ""
  echo "请将豆瓣 CSV / JSON / JSONL 文件（或文件夹）拖入本窗口后按回车："
  echo "Drag a Douban CSV / JSON / JSONL file (or folder) here and press Enter:"
  read -r raw_input || raw_input=""
  local src
  src="$(clean_path "$raw_input")"
  if [[ -z "$src" ]]; then
    echo "未输入路径，已返回菜单。/ Empty path."
    return
  fi
  if [[ -L "$src" ]]; then
    echo "安全拦截：拒绝读取符号链接。/ Security check: symlinks are rejected."
    return
  fi
  if [[ ! -e "$src" ]]; then
    echo "未找到文件或文件夹：$src"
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
      base="$(basename "$f")"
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
    done < <(find "$src" -maxdepth 2 -type f \( -iname '*.csv' -o -iname '*.json' -o -iname '*.jsonl' -o -iname '*.ndjson' \) -print0)
  else
    local lower_ext
    lower_ext="$(printf '%s' "${src##*.}" | tr '[:upper:]' '[:lower:]')"
    if [[ "$lower_ext" != "csv" && "$lower_ext" != "json" && "$lower_ext" != "jsonl" && "$lower_ext" != "ndjson" ]]; then
      echo "格式不支持：仅支持 .csv / .json / .jsonl / .ndjson。"
      return
    fi
    local sz
    sz="$(stat -f%z "$src" 2>/dev/null || stat -c%s -- "$src")"
    if (( sz > 67108864 )); then
      echo "安全拦截：单文件超过 64 MiB 上限。"
      return
    fi
    local base dest
    base="$(basename "$src")"
    dest="$OUT_DIR/$base"
    if [[ -L "$dest" ]]; then
      echo "安全拦截：目标文件为软链接，拒绝覆盖：$dest" >&2
      return
    fi
    if [[ -e "$dest" && "$src" -ef "$dest" ]]; then
      echo "文件已在归档目录中，跳过重复复制：$dest"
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
  echo "已安全导入 $copied 个文件到：$OUT_DIR"
  echo "下一步：打开奇异点「豆瓣书影音（社区版）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
  echo "Next: select $OUT_DIR in Oddot and click Connect and sync."
}

fetch_public_rss() {
  echo ""
  echo "请输入你的豆瓣个人主页 ID（例如主页链接 douban.com/people/alice/ 中的 alice）："
  echo "Enter your public Douban user ID (e.g. alice from douban.com/people/alice/):"
  read -r uid || uid=""
  uid="${uid#"${uid%%[![:space:]]*}"}"
  uid="${uid%"${uid##*[![:space:]]}"}"
  if [[ ! "$uid" =~ ^[A-Za-z0-9._-]{1,64}$ || "$uid" == "." || "$uid" == ".." || "$uid" == *".."* ]]; then
    echo "ID 格式无效：仅允许字母、数字、点、下划线和连字符（1-64位，禁止 . 或 ..）。"
    return
  fi

  local rss_url="https://www.douban.com/feed/people/${uid}/interests"
  TMP_XML="$(mktemp "${TMPDIR:-/tmp}/oddot-douban-rss.XXXXXX")"

  echo "正在仅通过 HTTPS 抓取公开 RSS（无重定向、上限 8 MiB）：$rss_url"
  if ! curl --fail --silent --show-error --proto '=https' --max-redirs 0 --max-time 20 --max-filesize 8388608 \
      -H "User-Agent: Oddot/1.0 (+DoubanPublicRSS)" \
      -H "Accept: application/rss+xml, application/xml, text/xml;q=0.9" \
      -o "$TMP_XML" "$rss_url"; then
    rm -f "$TMP_XML"
    TMP_XML=""
    echo "抓取未完成：可能触发了限频或隐私设置。奇异点绝不绕过验证码，原有本地归档不受影响。"
    return
  fi

  local archive_file="$OUT_DIR/rss-${uid}.jsonl"
  if [[ -L "$archive_file" ]]; then
    echo "安全拦截：目标归档文件为软链接，拒绝写入：$archive_file" >&2
    rm -f "$TMP_XML"; TMP_XML=""
    return
  fi
  local py_bin
  py_bin="$(find_python3 || true)"
  if [[ -z "$py_bin" ]]; then
    echo "提示：本机未检测到可用 Python3（且未安装 Oddot 内置 Python），请先使用选项 [1] 导入本地 CSV/JSON 归档，或安装 Oddot 后重试。"
    rm -f "$TMP_XML"; TMP_XML=""
    return
  fi
  "$py_bin" -I -B - "$TMP_XML" "$archive_file" <<'PYEOF'
import hashlib, json, re, sys
import xml.etree.ElementTree as ET
from pathlib import Path

xml_path = Path(sys.argv[1])
out_path = Path(sys.argv[2])
raw = xml_path.read_bytes()
head = raw[:4096].decode("utf-8", errors="ignore").lower()
if any(k in head for k in ("sec.douban.com", "captcha", "验证码", "禁止访问", "异常请求")):
    print("检测到验证码或访问限制页，已立即停止（绝不绕过校验），原有本地归档已保留。")
    sys.exit(0)

try:
    root = ET.fromstring(raw)
except ET.ParseError:
    print("返回内容不是有效的 RSS XML，已跳过写入。")
    sys.exit(0)

existing = {}
if out_path.exists() and not out_path.is_symlink():
    for line in out_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                existing[(obj.get("category", "other"), obj.get("subject_id", ""))] = obj
        except ValueError:
            continue

status_re = re.compile(r"^(想看|在看|看过|想读|在读|读过|想听|在听|听过|想玩|在玩|玩过)[\s:：·-]*(.+)$")
id_re = re.compile(r"/(?:subject|game|drama)/(\d+)")
cn_rating = {"力荐": 5, "推荐": 4, "还行": 3, "较差": 2, "很差": 1}

added = 0
updated = 0
for item in root.iter():
    if item.tag.split("}")[-1] != "item":
        continue
    raw_title = (item.findtext("title") or "").strip()
    link = (item.findtext("link") or "").strip()
    pub = (item.findtext("pubDate") or "").strip()
    desc = re.sub(r"<[^>]+>", "\n", item.findtext("description") or "")

    status = ""
    title = raw_title
    m_st = status_re.match(raw_title)
    if m_st:
        status, title = m_st.group(1), m_st.group(2).strip()

    low_link = link.lower()
    if "book.douban.com" in low_link:
        cat = "book"
    elif "movie.douban.com" in low_link:
        cat = "movie"
    elif "music.douban.com" in low_link:
        cat = "music"
    elif "/game/" in low_link:
        cat = "game"
    else:
        cat = "other"

    m_id = id_re.search(link)
    sid = m_id.group(1) if m_id else ("h_" + hashlib.sha256(f"{cat}:{title}".encode()).hexdigest()[:12])

    rating = None
    tags = []
    comments = []
    for ln in desc.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith(("推荐:", "推荐：")):
            for k, v in cn_rating.items():
                if k in s:
                    rating = v
        elif s.startswith(("标签:", "标签：")):
            raw_t = re.split(r"[:：]", s, maxsplit=1)[1]
            tags = [t.strip() for t in re.split(r"[,，\s]+", raw_t) if t.strip()]
        elif s.startswith(("备注:", "备注：", "短评:", "短评：")):
            comments.append(re.split(r"[:：]", s, maxsplit=1)[1].strip())

    rec = {
        "subject_id": sid,
        "category": cat,
        "title": title,
        "status": status,
        "rating": rating,
        "comment": "\n".join(c for c in comments if c),
        "tags": tags,
        "mark_date": pub,
        "url": link,
    }
    key = (cat, sid)
    if key in existing:
        old = existing[key]
        for fld in ("comment", "rating", "tags", "status", "url"):
            if not rec.get(fld) and old.get(fld):
                rec[fld] = old[fld]
        existing[key] = rec
        updated += 1
    else:
        existing[key] = rec
        added += 1

if out_path.is_symlink() or out_path.parent.is_symlink():
    raise SystemExit("Refusing to write through symlink.")
lines = [json.dumps(v, ensure_ascii=False) for v in existing.values()]
out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
print(f"已无损合并到 {out_path}：新增 {added} 条，更新 {updated} 条，累计保留 {len(existing)} 条历史记录。")
PYEOF
  rm -f "$TMP_XML"
  TMP_XML=""

  echo ""
  echo "奇异点推荐范围（本地归档 + 公开 RSS 合并）："
  echo "  ${OUT_DIR}|${rss_url}"
}

open_community_guide() {
  local url="https://github.com/cosformula/douban-sync-skill"
  echo "正在打开社区指南：$url"
  if [[ -t 0 ]] && command -v open >/dev/null 2>&1; then open "$url" || true; fi
}

while true; do
  echo ""
  echo "=================================================================="
  echo "  奇异点 · 豆瓣书影音同步助手（第三方社区版）"
  echo "  Oddot  · Douban Marks Helper (Third-Party Community Edition)"
  echo "------------------------------------------------------------------"
  echo "  归档目录 / Archive folder: $OUT_DIR"
  echo "  说明：本地离线归档零登录零风控；公开 RSS 仅增量合并、不删历史。"
  echo "=================================================================="
  echo "  [1] 导入已有豆瓣 CSV / JSON / JSONL 归档文件"
  echo "      Import existing Douban CSV/JSON/JSONL into Oddot-Imports"
  echo "  [2] 按豆瓣 ID 拉取公开 RSS 并无损合并到本地归档"
  echo "      Fetch public Douban RSS feed by user ID into local archive"
  echo "  [3] 打开 cosformula/douban-sync-skill 社区导出指南"
  echo "      Open cosformula/douban-sync-skill community guide"
  echo "  [0] 退出 / Exit"
  echo ""
  read -r -p "请选择操作编号 (0-3): " choice || break
  case "$choice" in
    1) import_local_archive ;;
    2) fetch_public_rss ;;
    3) open_community_guide ;;
    0) echo "已退出。/ Bye."; break ;;
    *) echo "无效选项，请输入 0-3。" ;;
  esac
done

pause_if_tty
