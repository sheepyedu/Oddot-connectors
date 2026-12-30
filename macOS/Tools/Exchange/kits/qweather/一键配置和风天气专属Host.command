#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 和风天气 一键配置向导
# Oddot · QWeather Official Setup Helper
# ==============================================================================

CONNECTOR_ID="qweather"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://console.qweather.com"
PROBE_URL="https://console.qweather.com"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Oddot setup wizard for QWeather (qweather). Opens official portal and checks format/reachability without saving secrets."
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
  奇异点 Oddot · 和风天气 一键配置助手
  Oddot · QWeather Setup Helper
======================================================================

官方接口 / Official Endpoint:
  https://<你的专属Host>.qweatherapi.com/v7/weather/now & /3d
官方控制台 / Official Portal:
  https://console.qweather.com

3 步完成配置 / 3 Simple Steps:
  第 1 步：登录和风天气控制台 → 设置，复制你的专属 .qweatherapi.com 域名（旧公共域名 devapi.qweather.com 已停用）。
  第 2 步：在项目凭据中选择 API Key，或直接在奇异点和风天气页点击内置「生成 Ed25519 JWT 密钥对」，
           将自动生成的公钥上传到和风控制台即可（私钥仅留存本机 macOS 钥匙串）。
  第 3 步：返回奇异点 → 和风天气，分别填写两个独立输入框：「专属 Host」（*.qweatherapi.com）与「默认城市」，
           选择 API Key 或 Ed25519 JWT 鉴权后点击「连接并同步」。

凭据与范围说明 / Credential & Scope:
  - 独立双输入框：专属 Host（例：abc123.re.qweatherapi.com）+ 默认城市（例：北京；兼容旧格式 专属Host|城市）
  - 凭据模式：控制台 API Key（X-QW-Api-Key）或奇异点内置 Ed25519 JWT 密钥对生成器（填写 Project ID 与 Credential ID）

安全与隐私提示 / Privacy & Security:
  - 奇异点严格校验 *.qweatherapi.com 专属域名，私钥与 API Key 仅存在本机钥匙串。
  - 本脚本绝不保存、打印或上传你的任何密钥；密钥仅写入奇异点本机 macOS 钥匙串。
======================================================================
BANNER

echo ""
printf "是否现在用浏览器打开「和风天气控制台」？[Y/n] (Open portal?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$PORTAL_URL" || true
    echo "已在浏览器打开：https://console.qweather.com"
  else
    echo "请手动访问 / Please visit: https://console.qweather.com"
  fi
fi

echo ""
printf "可选：输入你的和风天气专属 Host（如 abc123.re.qweatherapi.com，或 专属Host|城市）进行校验（回车跳过）: "
read -r qw_scope || qw_scope=""
if [[ -n "$qw_scope" ]]; then
  qw_host="${qw_scope%%|*}"
  qw_city=""
  if [[ "$qw_scope" == *"|"* ]]; then
    qw_city="${qw_scope#*|}"
  fi
  qw_host="${qw_host#https://}"
  qw_host="${qw_host#http://}"
  qw_host="${qw_host%%/*}"
  if [[ "$qw_host" == "devapi.qweather.com" || "$qw_host" == "api.qweather.com" ]]; then
    echo "[错误] 旧公共域名 ${qw_host} 已停用，请使用控制台分配的 *.qweatherapi.com 专属 Host！"
  elif [[ "$qw_host" =~ ^[a-z0-9-]+\.(re\.)?qweatherapi\.com$ ]]; then
    echo "[通过 / OK] 专属 Host 格式正确：${qw_host}${qw_city:+（默认城市：${qw_city}）}"
    echo "请直接分别填入奇异点「专属 Host」与「默认城市」输入框（JWT 模式可用内置 Ed25519 密钥对生成器）。"
    if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
      printf '%s' "$qw_host" | pbcopy || true
      echo "已将校验通过的专属 Host 复制到剪贴板。"
    fi
  else
    echo "[提示] Host 必须以 .qweatherapi.com 结尾（例如 abc123.re.qweatherapi.com）。"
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
echo "  1. 返回奇异点 Oddot → 连接器 → 和风天气"
echo "  2. 在独立双输入框分别填写「专属 Host」与「默认城市」，并配置 API Key 或内置 Ed25519 JWT 密钥对"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
