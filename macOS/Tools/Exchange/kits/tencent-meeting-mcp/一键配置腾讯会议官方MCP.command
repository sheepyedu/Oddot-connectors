#!/bin/bash
set -euo pipefail

# Oddot (奇异点) — Official Tencent Meeting MCP Setup & Snapshot Helper
# Guides local MCP proxy check, official remote portal, or official JSON/JSONL snapshot staging.

CONNECTOR_ID="tencent-meeting-mcp"
DEST_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://meeting.tencent.com/ai-skill/"
REMOTE_MCP_URL="https://mcp.meeting.tencent.com/mcp"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Configures official Tencent Meeting MCP proxy check or prepares snapshots in $DEST_DIR."
  exit 0
fi

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 腾讯会议官方 MCP 一键配置助手
  Oddot Official Tencent Meeting MCP & Snapshot Helper
======================================================================
BANNER
echo ""
echo "安全提醒 / Safety Notice:"
echo "  - 本助手仅对接腾讯会议官方 MCP 代理、官方远程端点或官方导出快照。"
echo "  - 预约、创建、修改、取消、删除会议等写操作在奇异点内强制人工确认。"
echo "  - 导出快照中切勿包含会议入会密码或个人私密凭据。"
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

echo "请选择配置模式 / Choose setup mode:"
echo "  [1] 检测本机官方腾讯会议 MCP 代理（默认 http://127.0.0.1:9000/mcp）"
echo "  [2] 打开腾讯会议官方平台，配置远程 MCP（${REMOTE_MCP_URL}）"
echo "  [3] 导入并校验官方 MCP/Skill 导出的会议 JSON/JSONL 快照到 Oddot 目录"
echo "  [4] 复制内置示例 sample-tencent-meeting-mcp.json 体验离线快照同步"
echo ""
if ! read -r -p "请输入选项 [1/2/3/4]: " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi

case "${CHOICE:-1}" in
  1)
    read -r -p "请输入本机官方 MCP 地址（默认 http://127.0.0.1:9000/mcp）: " LOCAL_URL || true
    LOCAL_URL="${LOCAL_URL:-http://127.0.0.1:9000/mcp}"
    # Strictly allow loopback only in helper probe
    if ! printf '%s' "$LOCAL_URL" | grep -Eq '^https?://(127\.0\.0\.1|localhost|\[::1\])(:[0-9]{1,5})?(/.*)?$'; then
      echo "安全拦截：本助手探测仅允许本机回环地址（127.0.0.1 / localhost / [::1]）。"
      pause_if_tty
      exit 1
    fi
    echo "正在发送只读 MCP initialize 握手探测到 $LOCAL_URL ..."
    HTTP_CODE="$(
      curl -sS --max-time 5 -o /dev/null -w '%{http_code}' \
        -H 'Content-Type: application/json' \
        -H 'Accept: application/json, text/event-stream' \
        -H 'MCP-Protocol-Version: 2025-06-18' \
        -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"OddotHelper","version":"1.0"}}}' \
        "$LOCAL_URL" 2>/dev/null || echo "000"
    )"
    echo "探测返回 HTTP 状态码：$HTTP_CODE"
    if [[ "$HTTP_CODE" == "200" || "$HTTP_CODE" == "202" || "$HTTP_CODE" == "401" ]]; then
      echo "本机官方 MCP 端口已响应！"
      if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
        printf '%s' "$LOCAL_URL" | pbcopy || true
        echo "已将地址复制到剪贴板：$LOCAL_URL"
      fi
      echo "下一步：打开奇异点 →「腾讯会议官方 MCP」→ 粘贴地址到范围框 → 点击「连接并同步」。"
    else
      echo "暂未连接到 ${LOCAL_URL}。请先启动官方腾讯会议 MCP 代理后重试。"
    fi
    ;;
  2)
    open "$PORTAL_URL" 2>/dev/null || true
    echo ""
    echo "已在浏览器打开腾讯会议官方平台。"
    echo "获取官方远程 MCP 令牌（X-Tencent-Meeting-Token）后，在奇异点 →「腾讯会议官方 MCP」粘贴令牌（范围留空即直连 ${REMOTE_MCP_URL}）。"
    ;;
  3|4)
    if [[ "$CHOICE" == "4" ]]; then
      SRC_FILE="$SCRIPT_DIR/sample-tencent-meeting-mcp.json"
    else
      read -r -p "请将会议 JSON/JSONL 快照拖到此窗口并按回车 / Drag snapshot here: " SRC_FILE || true
      SRC_FILE="$(printf '%s' "$SRC_FILE" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e "s/^'//" -e "s/'$//" -e 's/^"//' -e 's/"$//')"
      SRC_FILE="${SRC_FILE//\\ / }"
    fi

    if [[ -z "${SRC_FILE:-}" || ! -e "$SRC_FILE" ]]; then
      echo "错误：未找到文件。"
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
    rows = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    print(f"JSONL 校验通过：共 {len(rows)} 行记录。")
else:
    data = json.loads(text)
    if isinstance(data, dict):
        cnt = len(data.get("meetings") or data.get("items") or data.get("records") or [data])
    elif isinstance(data, list):
        cnt = len(data)
    else:
        raise SystemExit("格式无效")
    print(f"JSON 校验通过：检测到约 {cnt} 条会议记录。")
PYEOF
    else
      echo "提示：未检测到本机 Python3，跳过格式预校验（奇异点导入时会自动校验）。"
    fi

    DEST_FILE="$DEST_DIR/latest.${EXT_LOWER}"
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
    echo "快照已就绪 / Snapshot Ready: $DEST_FILE"
    echo "下一步：打开奇异点「腾讯会议官方 MCP」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
    ;;
  *)
    echo "已取消 / Cancelled."
    ;;
esac

echo ""
pause_if_tty
