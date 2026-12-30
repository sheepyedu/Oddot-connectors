#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 企查查 一键配置向导
# Oddot · Qichacha Official Setup Helper
# ==============================================================================

CONNECTOR_ID="qichacha"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://agent.qcc.com"
PROBE_URL="https://agent.qcc.com/mcp/company/stream"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Oddot setup wizard for Qichacha (qichacha). Opens official portal and checks format/reachability without saving secrets."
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
  奇异点 Oddot · 企查查 一键配置助手
  Oddot · Qichacha Setup Helper
======================================================================

官方接口 / Official Endpoints:
  https://agent.qcc.com/mcp/company/stream（企业工商主通道）
  另支持 /mcp/risk/stream（风险）、/mcp/ipr/stream（知产）、/mcp/operation/stream（经营）
官方控制台 / Official Portal:
  https://agent.qcc.com

3 步完成配置 / 3 Simple Steps:
  第 1 步：打开企查查开放平台（agent.qcc.com）登录并开通 MCP 服务。
  第 2 步：复制分配的鉴权令牌（如分配了专属子路径也一并记下）。
  第 3 步：返回奇异点 → 企查查，粘贴令牌并点「连接并同步」。

凭据与范围说明 / Credential & Scope:
  - 凭据格式：企查查开放平台个人/企业 Bearer 令牌
  - 范围格式：留空默认 /mcp/company/stream；可按需切换 /mcp/risk/stream、/mcp/ipr/stream 或 /mcp/operation/stream

安全与隐私提示 / Privacy & Security:
  - 仅直连官方 agent.qcc.com 域名执行工商、司法风险与股权只读查询。
  - 本脚本绝不保存、打印或上传你的任何密钥；密钥仅写入奇异点本机 macOS 钥匙串。
======================================================================
BANNER

echo ""
printf "是否现在用浏览器打开「企查查开放平台」？[Y/n] (Open portal?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$PORTAL_URL" || true
    echo "已在浏览器打开：https://agent.qcc.com"
  else
    echo "请手动访问 / Please visit: https://agent.qcc.com"
  fi
fi

echo ""
printf "可选：粘贴已复制的凭据进行离线格式体检（输入隐藏、不落盘，直接回车跳过）: "
read -r -s raw_cred || raw_cred=""
echo ""
if [[ -n "$raw_cred" ]]; then
  trimmed="${raw_cred#"${raw_cred%%[![:space:]]*}"}"
  trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"
  bare="$trimmed"
  if [[ "$bare" == [Bb][Ee][Aa][Rr][Ee][Rr]\ * ]]; then
    bare="${bare#*[[:space:]]}"
    bare="${bare#"${bare%%[![:space:]]*}"}"
  fi
  cred_len=${#bare}
  if (( cred_len < 6 )); then
    echo "[提示 / Notice] 凭据长度少于 6 位，请确认是否完整复制。"
  elif [[ "$bare" =~ [[:space:]] ]]; then
    echo "[提示 / Notice] 凭据中混入了空格或换行，请去掉空白字符后再粘贴。"
  else
    echo "[通过 / OK] 格式体检通过（长度 ${cred_len} 位，无非法空白字符），可直接粘贴到奇异点密钥框。"
  fi
  unset raw_cred trimmed bare
else
  echo "已跳过离线格式体检。"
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
echo "  1. 返回奇异点 Oddot → 连接器 → 企查查"
echo "  2. 按上方说明填写范围（如需）并粘贴凭据（仅保存在本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
