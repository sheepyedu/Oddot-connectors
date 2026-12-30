#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — Zhihu Official MCP & Public Collections Helper
# Opens Zhihu Open Platform or validates & stages a local public collections JSON/JSONL file.

CONNECTOR_ID="zhihu-mcp"
DEST_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://developer.zhihu.com/profile"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0") [optional-collections.json|.jsonl]"
  echo "Prepares Zhihu MCP portal access or validates local collections export in $DEST_DIR."
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 知乎 MCP 与公开收藏夹 一键准备助手
  Oddot Zhihu Official MCP & Public Collections Helper
======================================================================
BANNER
echo ""
echo "合规与隐私提示 / Compliance Notice:"
echo "  - 本连接器仅使用知乎官方 MCP、知乎开放平台只读接口或本地导出 JSON/JSONL。"
echo "  - 不模拟登录、不绕过验证码；私密收藏夹默认不包含在公开接口返回中。"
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

SRC_FILE="${1:-}"

if [[ -z "$SRC_FILE" ]]; then
  echo "请选择操作 / Choose an action:"
  echo "  [1] 打开知乎开放平台（${PORTAL_URL}）获取官方 MCP / OpenAPI 访问密钥"
  echo "  [2] 校验并导入本地知乎公开收藏夹 / 回答 JSON 或 JSONL 文件"
  echo "  [3] 复制内置示例 sample-zhihu-mcp.json 体验离线导入与分页核验"
  echo ""
  if ! read -r -p "请输入选项 [1/2/3]: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
  case "${CHOICE:-1}" in
    1)
      open "$PORTAL_URL" 2>/dev/null || true
      echo ""
      echo "已在浏览器打开知乎开放平台。"
      echo "获取访问密钥后，在奇异点「知乎 MCP 与公开收藏夹」粘贴密钥即可："
      echo "  - 范围留空：直连知乎官方远程 MCP（https://developer.zhihu.com/api/mcp/global_search/v1/sse）"
      echo "  - 范围填 collections：同步公开收藏夹并自动核验分页完整性"
      pause_if_tty
      exit 0
      ;;
    2)
      FOUND=""
      if [[ -d "$HOME/Downloads" ]]; then
        FOUND="$(
          find "$HOME/Downloads" -maxdepth 2 -type f ! -type l \
            \( -iname "*zhihu*.json" -o -iname "*zhihu*.jsonl" -o -iname "*知乎*.json" -o -iname "*知乎*.jsonl" \) \
            -print0 2>/dev/null \
          | xargs -0 ls -t -- 2>/dev/null | head -n 1 || true
        )"
      fi
      if [[ -n "$FOUND" ]]; then
        echo "检测到 ~/Downloads 中最近的知乎导出文件：$FOUND"
        read -r -p "按回车导入该文件，或拖入其他文件: " USER_IN || true
        SRC_FILE="${USER_IN:-$FOUND}"
      else
        read -r -p "请将知乎收藏夹 JSON/JSONL 文件拖到此窗口并按回车: " SRC_FILE || true
      fi
      ;;
    3)
      SRC_FILE="$SCRIPT_DIR/sample-zhihu-mcp.json"
      ;;
    *)
      echo "已取消 / Cancelled."
      exit 0
      ;;
  esac
fi

SRC_FILE="$(printf '%s' "$SRC_FILE" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e "s/^'//" -e "s/'$//" -e 's/^"//' -e 's/"$//')"
SRC_FILE="${SRC_FILE//\\ / }"

if [[ -z "$SRC_FILE" || ! -e "$SRC_FILE" ]]; then
  echo "错误：未找到文件：$SRC_FILE"
  pause_if_tty
  exit 1
fi

if [[ -L "$SRC_FILE" || ! -f "$SRC_FILE" ]]; then
  echo "安全拦截：拒绝软链接或非普通文件。"
  pause_if_tty
  exit 1
fi

BASE_NAME="$(basename "$SRC_FILE")"
case "$BASE_NAME" in
  *.*)
    EXT="${BASE_NAME##*.}"
    EXT_LOWER="$(printf '%s' "$EXT" | tr '[:upper:]' '[:lower:]')"
    ;;
  *)
    EXT_LOWER="json"
    ;;
esac
case "$EXT_LOWER" in
  json|jsonl|ndjson) ;;
  *)
    echo "错误：不支持的文件格式 .${EXT_LOWER}（仅支持 .json / .jsonl / .ndjson）。"
    pause_if_tty
    exit 1
    ;;
esac

PY_BIN="$(find_python3 || true)"
if [[ -n "$PY_BIN" ]]; then
  "$PY_BIN" - "$SRC_FILE" "$EXT_LOWER" <<'PYEOF'
import json, pathlib, sys
p = pathlib.Path(sys.argv[1])
ext = sys.argv[2]
raw = p.read_bytes()
text = None
for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
    try:
        text = raw.decode(enc)
        break
    except UnicodeDecodeError:
        continue
if text is None:
    raise SystemExit("文件编码不支持（仅支持 UTF-8 / GB18030）")
if ext in ("jsonl", "ndjson"):
    items = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    print(f"JSONL 校验通过：共 {len(items)} 条知乎记录。")
else:
    data = json.loads(text)
    paging = data.get("paging") if isinstance(data, dict) and isinstance(data.get("paging"), dict) else {}
    items = data if isinstance(data, list) else (data.get("items") or data.get("collections") or data.get("data") or [])
    totals = paging.get("totals") if isinstance(paging, dict) else None
    print(f"JSON 校验通过：当前文件包含 {len(items)} 条记录。" + (f"（声明总数 totals={totals}）" if totals is not None else ""))
    if isinstance(totals, int) and len(items) < totals:
        print(f"提示：当前条目数少于声明总数（缺 {totals - len(items)} 条），导入奇异点后会自动保留已拉取记录并提示分页缺口。")
PYEOF
else
  echo "提示：未检测到本机 Python3，跳过格式预校验（奇异点导入时会自动校验）。"
fi

DEST_FILE="$DEST_DIR/collections.${EXT_LOWER}"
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
echo "  知乎收藏夹快照已就绪 / Snapshot Ready!"
echo "  路径 / Path: $DEST_FILE"
echo "  （路径已自动复制到剪贴板 / Path copied to clipboard）"
echo "======================================================================"
echo ""
echo "下一步在奇异点 Oddot 中："
echo "  打开奇异点「知乎 MCP 与公开收藏夹」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
echo ""
pause_if_tty
