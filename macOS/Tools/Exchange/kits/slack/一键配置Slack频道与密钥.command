#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · Slack 一键配置向导
# Oddot · Slack Official Setup Helper
# ==============================================================================

CONNECTOR_ID="slack"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://api.slack.com/apps"
PROBE_URL="https://slack.com/api/api.test"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Oddot setup wizard for Slack (slack). Opens official portal and checks format/reachability without saving secrets."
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
  奇异点 Oddot · Slack 一键配置助手
  Oddot · Slack Setup Helper
======================================================================

官方接口 / Official Endpoint:
  https://slack.com/api/conversations.history
官方控制台 / Official Portal:
  https://api.slack.com/apps

3 步完成配置 / 3 Simple Steps:
  第 1 步：在 Slack 应用管理台创建或选择应用，赋予 channels:history / groups:history 只读权限并安装到工作区。
  第 2 步：在 Slack 客户端右键目标频道 → 复制链接（或从频道详情底部复制以 C/G/D 开头的频道 ID）。
  第 3 步：打开奇异点 → Slack，填入频道链接或 ID、粘贴 OAuth 令牌并点「连接并同步」。

凭据与范围说明 / Credential & Scope:
  - 凭据格式：Slack Bot/User OAuth 令牌（需 channels:history 或 groups:history 只读权限）
  - 范围格式：必填：频道链接（.../archives/C...）或频道 ID（如 C0123456789）

安全与隐私提示 / Privacy & Security:
  - 仅只读所选单个频道消息，绝不发消息、不读取其他未授权频道。
  - 本脚本绝不保存、打印或上传你的任何密钥；密钥仅写入奇异点本机 macOS 钥匙串。
======================================================================
BANNER

echo ""
printf "是否现在用浏览器打开「Slack 应用管理台」？[Y/n] (Open portal?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$PORTAL_URL" || true
    echo "已在浏览器打开：https://api.slack.com/apps"
  else
    echo "请手动访问 / Please visit: https://api.slack.com/apps"
  fi
fi

echo ""
printf "可选：粘贴 Slack 频道链接或频道 ID 进行校验（直接回车跳过）: "
read -r slack_ch || slack_ch=""
if [[ -n "$slack_ch" ]]; then
  extracted="$slack_ch"
  if [[ "$extracted" == */archives/* ]]; then
    extracted="${extracted##*/archives/}"
    extracted="${extracted%%/*}"
    extracted="${extracted%%\?*}"
  fi
  if [[ "$extracted" =~ ^[CGD][A-Z0-9]{5,24}$ ]]; then
    echo "[通过 / OK] 频道 ID 有效：${extracted}（可直接粘贴到奇异点范围框）。"
    if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
      printf '%s' "$extracted" | pbcopy || true
      echo "已将提取的频道 ID 复制到剪贴板。"
    fi
  else
    echo "[提示] 未识别出合法 Slack 频道 ID（应以 C / G / D 开头，后接 5~24 位大写字母或数字）。"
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
echo "  1. 返回奇异点 Oddot → 连接器 → Slack"
echo "  2. 按上方说明填写范围（如需）并粘贴凭据（仅保存在本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
