#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — Xianyu Strictly Offline Local Notes & Price Compare Helper
# Strictly compliant with Xianyu 2026-10-07 Community Legal Notice:
# ZERO scraping, ZERO auto-login, ZERO auto-reply, ZERO network requests!

CONNECTOR_ID="xianyu"
IMPORTS_ROOT="$HOME/Documents/Oddot-Imports"
DEST_DIR="$IMPORTS_ROOT/$CONNECTOR_ID"
NOTES_FILE="$DEST_DIR/manual-notes.jsonl"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MAX_BYTES=67108864

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-file-or-folder-path]"
  echo "Organizes strictly offline user-authored Xianyu notes/quotes/trade logs in $DEST_DIR."
  exit 0
fi

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$DEST_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
if [[ -L "$IMPORTS_ROOT" ]]; then
  echo "安全拦截：导入根目录不能是软链接 / Security check: $IMPORTS_ROOT cannot be a symlink." >&2
  exit 1
fi
if [[ -e "$IMPORTS_ROOT" && ! -d "$IMPORTS_ROOT" ]]; then
  echo "安全拦截：导入根目录路径不是文件夹 / Security check: $IMPORTS_ROOT is not a directory." >&2
  exit 1
fi
if [[ -L "$DEST_DIR" ]]; then
  echo "安全拦截：目标导入目录不能是软链接 / Security check: $DEST_DIR cannot be a symlink." >&2
  exit 1
fi
if [[ -e "$DEST_DIR" && ! -d "$DEST_DIR" ]]; then
  echo "安全拦截：目标导入路径不是文件夹 / Security check: $DEST_DIR is not a directory." >&2
  exit 1
fi

mkdir -p "$DEST_DIR"
chmod 700 "$DEST_DIR"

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

is_allowed_ext() {
  local ext
  ext="$(printf '%s' "${1##*.}" | tr '[:upper:]' '[:lower:]')"
  case "$ext" in
    json|jsonl|ndjson|csv|xlsx|txt|md|markdown) return 0 ;;
    *) return 1 ;;
  esac
}

copy_one_file() {
  local src="$1"
  if [[ -L "$src" ]]; then
    echo "安全拦截：拒绝软链接文件 / Security check: symlinks are rejected ($src)"
    return 1
  fi
  if [[ ! -f "$src" ]]; then
    echo "错误：未找到有效文件 / File not found: $src"
    return 1
  fi
  if ! is_allowed_ext "$src"; then
    echo "格式不支持（仅支持 .json/.jsonl/.csv/.xlsx/.txt/.md）：$src"
    return 1
  fi
  local sz
  sz="$(stat -f%z "$src" 2>/dev/null || stat -c%s -- "$src")"
  if (( sz > MAX_BYTES )); then
    echo "安全拦截：单文件超过 64 MiB 上限 / Exceeds 64 MiB cap: $src"
    return 1
  fi
  local base dest tmp src_dir dest_real
  base="$(basename "$src")"
  dest="$DEST_DIR/$base"
  if [[ -L "$dest" ]]; then
    echo "安全拦截：目标路径为软链接，拒绝覆盖：$dest" >&2
    return 1
  fi
  if [[ -e "$dest" && "$src" -ef "$dest" ]]; then
    echo "  已在目标目录中，跳过重复复制 / Already in target folder: $dest"
    return 2
  fi
  src_dir="$(cd "$(dirname "$src")" && pwd -P)"
  dest_real="$(cd "$DEST_DIR" && pwd -P)"
  if [[ "$src_dir" == "$dest_real" || "$src_dir" == "$dest_real/"* ]]; then
    echo "  已在目标目录中，跳过重复复制 / Already inside target folder: $src"
    return 2
  fi
  if [[ -e "$dest" ]]; then
    dest="$DEST_DIR/$(date +%Y%m%d-%H%M%S)-$base"
  fi
  tmp="${dest}.tmp.$$"
  cp -p "$src" "$tmp"
  chmod 600 "$tmp"
  mv -f "$tmp" "$dest"
  echo "  已整理 / Imported: $dest"
  return 0
}

stage_target() {
  local raw_in="$1"
  local src
  src="$(clean_path "$raw_in")"
  if [[ -z "$src" || ! -e "$src" ]]; then
    echo "未找到文件或文件夹 / Path not found: $src" >&2
    return 1
  fi
  if [[ -L "$src" ]]; then
    echo "安全拦截：奇异点拒绝软链接 / Symlinks are rejected." >&2
    return 1
  fi
  local copied=0
  local already=0
  local rc=0
  if [[ -d "$src" ]]; then
    while IFS= read -r -d '' f; do
      rc=0
      copy_one_file "$f" || rc=$?
      if (( rc == 0 )); then
        copied=$((copied + 1))
      elif (( rc == 2 )); then
        already=$((already + 1))
      fi
    done < <(find "$src" -maxdepth 2 -type f ! -type l \
      \( -iname '*.json' -o -iname '*.jsonl' -o -iname '*.ndjson' -o -iname '*.csv' -o -iname '*.xlsx' -o -iname '*.txt' -o -iname '*.md' -o -iname '*.markdown' \) -print0)
  else
    rc=0
    copy_one_file "$src" || rc=$?
    if (( rc == 0 )); then
      copied=1
    elif (( rc == 2 )); then
      already=1
    fi
  fi
  if (( copied > 0 || already > 0 )); then
    if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
      printf '%s' "$DEST_DIR" | pbcopy || true
    fi
    echo ""
    echo "======================================================================"
    if (( copied > 0 )); then
      echo "  已成功整理 $copied 个闲鱼本地记录文件 / Staged $copied file(s)!"
    else
      echo "  目录中已有 $already 个就绪文件（已跳过重复复制）/ $already file(s) already staged."
    fi
    echo "  目录 / Folder: $DEST_DIR"
    echo "  （目录路径已复制到剪贴板 / Folder path copied to clipboard）"
    echo "======================================================================"
    echo "下一步在奇异点 Oddot 中："
    echo "  1. 打开奇异点「闲鱼本地记录」详情页（已自动检测导入目录，或点「自动检测导入目录」）；"
    echo "  2. 点「连接并同步」，自动计算同品类/标签本地比价（最低/中位/最高价）。"
    return 0
  else
    echo "未找到或未复制任何符合格式的闲鱼笔记文件（支持 .json/.jsonl/.csv/.xlsx/.txt/.md/.markdown）。/ No supported files matched." >&2
    return 1
  fi
}

add_quick_note() {
  echo ""
  echo "--- 快速录入一条本地闲鱼记录（纯本地写入 JSONL，零联网）---"
  read -r -p "记录类型 [quote 询价 / listing 挂单 / trade 成交] (默认 quote): " rtype || true
  rtype="${rtype:-quote}"
  read -r -p "商品标题 / Item title: " rtitle || true
  if [[ -z "$rtitle" ]]; then
    echo "标题不能为空，已取消。/ Title is required."
    return
  fi
  read -r -p "品类/分组（用于本地比价，例如 数码主机）: " rcat || true
  read -r -p "标签（逗号分隔，可选，例如 Mac-mini-M4）: " rtags || true
  read -r -p "价格/报价（元，例如 3500.00）: " rprice || true
  read -r -p "成色（可选，例如 98新）: " rcond || true
  read -r -p "参考链接（可选，仅作本地书签，不自动抓取）: " rurl || true
  read -r -p "备注说明（可选）: " rdesc || true

  if [[ -L "$IMPORTS_ROOT" || -L "$DEST_DIR" || -L "$NOTES_FILE" ]]; then
    echo "安全拦截：目标路径或笔记文件不能是软链接。" >&2
    return
  fi

  local py_bin
  py_bin="$(find_python3 || true)"
  if [[ -n "$py_bin" ]]; then
    "$py_bin" -I -B - "$NOTES_FILE" "$rtype" "$rtitle" "$rcat" "$rtags" "$rprice" "$rcond" "$rurl" "$rdesc" <<'PYEOF'
import json, sys, uuid
from datetime import datetime, timezone
from pathlib import Path

out_path = Path(sys.argv[1])
if out_path.is_symlink() or out_path.parent.is_symlink():
    raise SystemExit("Refusing to write through symlink.")
rtype, title, cat, tags_raw, price, cond, ref_url, desc = sys.argv[2:10]
tags = [t.strip() for t in tags_raw.replace("，", ",").split(",") if t.strip()]
rec = {
    "id": "manual-" + uuid.uuid4().hex[:10],
    "type": rtype.strip() or "quote",
    "title": title.strip(),
    "category": cat.strip(),
    "tags": tags,
    "price": price.strip(),
    "condition": cond.strip(),
    "url": ref_url.strip(),
    "description": desc.strip(),
    "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
}
with out_path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
print(f"已追加写入本地笔记：{out_path}")
PYEOF
  else
    local now_iso rid
    now_iso="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    rid="manual-$(date +%s)-$$"
    printf '{"id":"%s","type":"%s","title":"%s","category":"%s","tags":[],"price":"%s","condition":"%s","url":"%s","description":"%s","date":"%s"}\n' \
      "$(json_escape "$rid")" "$(json_escape "$rtype")" "$(json_escape "$rtitle")" "$(json_escape "$rcat")" \
      "$(json_escape "$rprice")" "$(json_escape "$rcond")" "$(json_escape "$rurl")" "$(json_escape "$rdesc")" "$now_iso" >> "$NOTES_FILE"
    echo "已追加写入本地笔记：$NOTES_FILE"
  fi
  chmod 600 "$NOTES_FILE"
  if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
    printf '%s' "$DEST_DIR" | pbcopy || true
  fi
  echo "目录路径已复制到剪贴板：$DEST_DIR"
}

if [[ -n "${1:-}" ]]; then
  stage_target "$1"
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 闲鱼本地记录 一键整理助手（纯离线合规版）
  Oddot Local Notes Organizer · Xianyu (Zero Scraping / Offline Only)
======================================================================
BANNER
echo ""
echo "合规与安全声明 / Compliance & Safety:"
echo "  - 严格遵守闲鱼 2026-10-07 社区法律声明：零抓取、零自动登录、零自动回复、零联网。"
echo "  - 仅整理用户自己编写或保存的挂单描述、询价笔记与成交日志，提供本地比价统计。"
echo "  - Target folder: $DEST_DIR"
echo ""

while true; do
  echo "请选择操作 / Choose an action:"
  echo "  [1] 拖入你本地整理的闲鱼笔记文件或文件夹 (.json/.jsonl/.csv/.txt/.md)"
  echo "      Drag & drop your local Xianyu notes file or folder"
  echo "  [2] 在终端快速录入一条新的挂单/询价/成交本地笔记"
  echo "      Quickly log a new local listing/quote/trade note"
  echo "  [3] 复制内置示例 sample-xianyu.json 立即体验本地比价统计"
  echo "      Copy sample-xianyu.json to preview local price comparison"
  echo "  [0] 退出 / Exit"
  echo ""
  read -r -p "请输入选项 [0-3]: " CHOICE || break
  case "${CHOICE:-0}" in
    1)
      read -r -p "请将笔记文件或文件夹拖到此窗口并按回车 / Drag path here: " USER_PATH || true
      stage_target "$USER_PATH" || true
      ;;
    2)
      add_quick_note
      ;;
    3)
      stage_target "$SCRIPT_DIR/sample-xianyu.json" || true
      ;;
    0)
      echo "已退出。/ Bye."
      break
      ;;
    *)
      echo "无效选项，请输入 0-3。"
      ;;
  esac
  echo ""
done

pause_if_tty
