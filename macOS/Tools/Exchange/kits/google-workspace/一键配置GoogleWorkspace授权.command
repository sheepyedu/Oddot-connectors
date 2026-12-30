#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · Google Workspace 一键配置向导
# Oddot · Google Workspace Official Setup Helper
# ==============================================================================

CONNECTOR_ID="google-workspace"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://console.cloud.google.com/auth/clients"
PROBE_URL="https://oauth2.googleapis.com"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Oddot setup wizard for Google Workspace (google-workspace). Opens official portal and checks format/reachability without saving secrets."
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
  奇异点 Oddot · Google Workspace 一键配置助手
  Oddot · Google Workspace Setup Helper
======================================================================

官方接口 / Official Endpoint:
  https://www.googleapis.com (Drive/Calendar) & https://gmail.googleapis.com
官方控制台 / Official Portal:
  https://console.cloud.google.com/auth/clients

3 步完成配置 / 3 Simple Steps:
  第 1 步：在 Google Cloud 控制台创建「桌面应用 / Desktop app」OAuth 客户端并下载 JSON。
  第 2 步：在 Google Auth Platform 的「受众 / Audience」页点击「发布应用」，避免测试态 7 天过期。
  第 3 步：回到奇异点 → Google Workspace，选择 Drive/Gmail/Calendar，导入桌面 JSON 并点「在浏览器授权 Google」。

凭据与范围说明 / Credential & Scope:
  - 凭据格式：桌面端 OAuth JSON 文件（推荐浏览器一键授权）或手动粘贴刷新 JSON / 访问令牌
  - 范围格式：在奇异点面板三选一：drive / gmail / calendar

安全与隐私提示 / Privacy & Security:
  - 严格按所选服务申请只读权限（drive.metadata.readonly / calendar.readonly / gmail.readonly）。
  - 本脚本绝不保存、打印或上传你的任何密钥；密钥仅写入奇异点本机 macOS 钥匙串。
======================================================================
BANNER

echo ""
printf "是否现在用浏览器打开「Google Cloud 客户端管理页」？[Y/n] (Open portal?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$PORTAL_URL" || true
    echo "已在浏览器打开：https://console.cloud.google.com/auth/clients"
  else
    echo "请手动访问 / Please visit: https://console.cloud.google.com/auth/clients"
  fi
fi

echo ""
printf "可选：拖入 Google 桌面端 OAuth JSON 文件进行离线结构检查（不打印任何私钥字段，直接回车跳过）: "
read -r gjson_in || gjson_in=""
if [[ -n "$gjson_in" ]]; then
  gjson_in="${gjson_in#"${gjson_in%%[![:space:]]*}"}"
  gjson_in="${gjson_in%"${gjson_in##*[![:space:]]}"}"
  gjson_in="${gjson_in#\'}"
  gjson_in="${gjson_in%\'}"
  gjson_in="${gjson_in#\"}"
  gjson_in="${gjson_in%\"}"
  gjson_in="${gjson_in//\\ / }"
  if [[ -L "$gjson_in" ]]; then
    echo "[安全拦截] 不允许使用软链接文件。"
  elif [[ ! -f "$gjson_in" ]]; then
    echo "[提示] 未找到文件：$gjson_in"
  elif grep -q '"installed"' "$gjson_in" && grep -q '"client_id"' "$gjson_in"; then
    echo "[通过 / OK] 已识别为有效的 Google 桌面应用 OAuth JSON（包含 installed.client_id）。"
    echo "请直接在奇异点点击「选择 Google 桌面 JSON」导入此文件。"
  else
    echo "[提示] 未检测到 installed.client_id 字段，请确认创建的是「桌面应用 / Desktop app」类型凭据。"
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
echo "  1. 返回奇异点 Oddot → 连接器 → Google Workspace"
echo "  2. 按上方说明填写范围（如需）并粘贴凭据（仅保存在本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
