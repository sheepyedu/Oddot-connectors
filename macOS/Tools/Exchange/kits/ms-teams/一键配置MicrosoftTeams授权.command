#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · Microsoft Teams 一键配置向导
# Oddot · Microsoft Teams Official Setup Helper
# ==============================================================================

CONNECTOR_ID="ms-teams"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://entra.microsoft.com/"
PROBE_URL="https://graph.microsoft.com/v1.0/"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Oddot setup wizard for Microsoft Teams (ms-teams). Opens official portal and checks format/reachability without saving secrets."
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
  奇异点 Oddot · Microsoft Teams 一键配置助手
  Oddot · Microsoft Teams Setup Helper
======================================================================

官方接口 / Official Endpoint:
  https://graph.microsoft.com/v1.0/chats/... & /teams/.../channels/...
官方控制台 / Official Portal:
  https://entra.microsoft.com/

3 步完成配置 / 3 Simple Steps:
  第 1 步：在 Microsoft Entra 新建公共客户端应用，平台选「移动和桌面应用」，重定向 URI 添加 http://localhost。
  第 2 步：在 API 权限添加只读委托权限：offline_access、Chat.Read、ChannelMessage.Read.All。
  第 3 步：复制 Client ID 与目标聊天/频道链接，粘贴到奇异点 → Microsoft Teams 并点「在浏览器授权 Microsoft」。

凭据与范围说明 / Credential & Scope:
  - 凭据格式：Entra 应用 Client ID（重定向 URI 填 http://localhost，浏览器一键授权自动续期）
  - 范围格式：Teams 聊天/频道分享链接、聊天 ID 或 团队ID/频道ID

安全与隐私提示 / Privacy & Security:
  - 仅只读所选单个聊天或频道历史，不发送消息也不读取其他频道。
  - 本脚本绝不保存、打印或上传你的任何密钥；密钥仅写入奇异点本机 macOS 钥匙串。
======================================================================
BANNER

echo ""
printf "是否现在用浏览器打开「Microsoft Entra 应用管理」？[Y/n] (Open portal?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$PORTAL_URL" || true
    echo "已在浏览器打开：https://entra.microsoft.com/"
  else
    echo "请手动访问 / Please visit: https://entra.microsoft.com/"
  fi
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "http://localhost" | pbcopy || true
  echo "提示：已将重定向 URI (http://localhost) 复制到剪贴板，可在 Entra 后台直接粘贴。"
fi

echo ""
printf "可选：粘贴 Teams 聊天或频道链接 / ID 进行格式校验（直接回车跳过）: "
read -r teams_scope || teams_scope=""
if [[ -n "$teams_scope" ]]; then
  if [[ "$teams_scope" == https://teams.microsoft.com/l/* || "$teams_scope" == https://teams.cloud.microsoft/l/* ]]; then
    echo "[通过 / OK] 识别为标准 Microsoft Teams 分享链接，可直接粘贴到奇异点范围框。"
  elif [[ "$teams_scope" =~ ^[A-Za-z0-9._:@-]{2,255}(/[A-Za-z0-9._:@-]{2,255})?$ ]]; then
    echo "[通过 / OK] 识别为有效的聊天 ID 或 团队ID/频道ID。"
  else
    echo "[提示] 格式看起来不匹配，请粘贴完整 Teams 链接或 团队ID/频道ID。"
  fi
fi

echo ""
printf "可选：检测本机到官方域名的 HTTPS 连通性（不发送任何凭据）？[y/N]: "
read -r probe_choice || probe_choice="n"
if [[ "${probe_choice}" =~ ^[Yy]$ ]]; then
  if command -v curl >/dev/null 2>&1; then
    http_code="$(curl -sS -o /dev/null -w "%{http_code}" --max-time 3 "$PROBE_URL" 2>/dev/null || echo "000")"
    if [[ "$http_code" != "000" ]]; then
      echo "[通过 / OK] 官方域名网络可达（HTTP 响应码 ${http_code}，未携带凭据返回 401/403/405 属正常现象）。"
    else
      echo "[提示 / Notice] 暂时无法直连 ${PROBE_URL}，请检查网络或代理设置后重试。"
    fi
  else
    echo "未找到 curl，已跳过连通性检测。"
  fi
fi

echo ""
echo "下一步 / Next Steps:"
echo "  1. 返回奇异点 Oddot → 连接器 → Microsoft Teams"
echo "  2. 按上方说明填写范围（如需）并粘贴凭据（仅保存在本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
