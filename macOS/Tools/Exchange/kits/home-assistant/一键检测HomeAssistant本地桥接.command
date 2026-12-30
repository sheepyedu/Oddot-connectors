#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · Home Assistant 全屋智能 本地桥接检测与向导
# Oddot · Home Assistant Local Hub Local/LAN Bridge Helper
# ==============================================================================

CONNECTOR_ID="home-assistant"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
DEFAULT_URL="http://homeassistant.local:8123"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Probes local loopback ports and guides local bridge setup for Home Assistant Local Hub (home-assistant)."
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
  奇异点 Oddot · Home Assistant 全屋智能 本地桥接检测助手
  Oddot · Home Assistant Local Hub Local Bridge Probe & Setup
======================================================================

推荐本地部署与启动方式 / Local Setup Commands:
  1) 确保自家 Mac / NAS / 迷你主机上的 Home Assistant 已启动（默认端口 8123）。
  2) 在 HA「个人资料 → 安全 → 长期访问令牌」创建专用令牌（Long-Lived Access Token）。
  3) 如使用本机 ha-mcp 桥接，强烈建议启动时开启环境变量：
       REDACT_SECRETS=true uvx ha-mcp   # 开启 redact_secrets=true 自动脱敏隐私字段
  4) 在奇异点填写 http://homeassistant.local:8123（或内网 IP:8123）及访问令牌。

安全与隐私边界 / Security & Privacy:
  - 统一经本地 HA 控米家、涂鸦、美的、海尔与 Matter 设备，奇异点绝不索要任何厂商云账号密码。
  - 强烈建议启用 redact_secrets=true；门锁、安防撤防与车库门等高风险操作强制二次确认。
  - 仅探测本机回环 / 局域网地址，自动拒绝公网未加密 HTTP 与云元数据 IP。
======================================================================
BANNER

echo ""
echo "正在检测本机常见服务端口（仅 127.0.0.1 / .local，超时 2 秒）..."
DETECTED_URL=""
PROBE_LIST=("http://127.0.0.1:8123/api/" "http://homeassistant.local:8123/api/" "http://127.0.0.1:8123/api/mcp")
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
echo "  1. 返回奇异点 Oddot → 连接器 → Home Assistant 全屋智能"
echo "  2. 在地址/路径栏粘贴：${RECOMMEND_URL}（本地导入也可直接点「自动检测导入目录」），按需填写令牌（存本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
