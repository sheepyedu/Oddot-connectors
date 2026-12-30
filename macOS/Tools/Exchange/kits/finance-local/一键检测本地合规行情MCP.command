#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 本地多源行情 本地桥接检测与向导
# Oddot · Local FinanceMCP / AKShare-One MCP Local/LAN Bridge Helper
# ==============================================================================

CONNECTOR_ID="finance-local"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
DEFAULT_URL="http://127.0.0.1:3000/mcp"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Probes local loopback ports and guides local bridge setup for Local FinanceMCP / AKShare-One MCP (finance-local)."
  exit 0
fi

# Security guard: reject symlinks on Oddot-Imports root or connector path (pure-cloud: no empty dir created)
if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$IMPORT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止以防越权写入。" >&2
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
  exit 1
fi

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

clear 2>/dev/null || true
cat <<'BANNER'
======================================================================
  奇异点 Oddot · 本地多源行情 本地桥接检测助手
  Oddot · Local FinanceMCP / AKShare-One MCP Local Bridge Probe & Setup
======================================================================

推荐本地部署与启动方式 / Local Setup Commands:
  方式 A（FinanceMCP 本地 Streamable HTTP，默认 :3000/mcp）：
    npx finance-mcp --transport streamable-http --port 3000
  方式 B（AKShare-One MCP 本地服务，默认 :8081/mcp）：
    uvx akshare-one-mcp --transport streamable-http --host 127.0.0.1 --port 8081
  方式 C（akshare-mcp 本地服务，默认 :8000/mcp）：
    uvx akshare-mcp --transport streamable-http --host 127.0.0.1 --port 8000
  启动后，在奇异点填写对应本机回环地址（:3000/mcp、:8081/mcp 或 :8000/mcp）并点「连接并同步」。

安全与隐私边界 / Security & Privacy:
  - 纯只读行情与公开财报查询，不连接任何证券交易账户，不支持下单、撤单或程序化交易。
  - 所有行情与财报数据仅供研究参考，不构成任何投资建议，市场数据可能存在延迟。
  - 仅探测本机回环 / 局域网地址，自动拒绝公网未加密 HTTP 与云元数据 IP。
======================================================================
BANNER

echo ""
echo "正在检测本机常见服务端口（仅 127.0.0.1 / .local，超时 2 秒）..."
DETECTED_URL=""
PROBE_LIST=("http://127.0.0.1:3000/mcp" "http://127.0.0.1:8081/mcp" "http://127.0.0.1:8000/mcp")
if command -v curl >/dev/null 2>&1; then
  for target_url in "${PROBE_LIST[@]}"; do
    http_code="$(curl -sS -o /dev/null -w "%{http_code}" --max-time 2 "$target_url" 2>/dev/null || echo "000")"
    if [[ "$http_code" != "000" ]]; then
      echo "  [在线 / ONLINE]  $target_url  (HTTP ${http_code})"
      if [[ -z "$DETECTED_URL" ]]; then
        DETECTED_URL="$target_url"
      fi
    else
      echo "  [未启动 / OFF]   $target_url"
    fi
  done
else
  echo "  [提示] 未找到 curl，跳过自动端口探测。"
fi

echo ""
if [[ -n "$DETECTED_URL" ]]; then
  echo "已检测到本机服务就绪！推荐地址：${DETECTED_URL}"
else
  echo "暂未检测到本机默认端口在线。请按上方命令启动本地服务后再重试。"
fi

RECOMMEND_URL="${DETECTED_URL:-$DEFAULT_URL}"


if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$RECOMMEND_URL" | pbcopy || true
  echo ""
  echo "已将推荐路径/地址复制到剪贴板：$RECOMMEND_URL"
fi

echo ""
echo "下一步 / Next Steps:"
echo "  1. 返回奇异点 Oddot → 连接器 → 本地多源行情"
echo "  2. 在地址/路径栏粘贴：${RECOMMEND_URL}（本地导入也可直接点「自动检测导入目录」），按需填写令牌（存本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
