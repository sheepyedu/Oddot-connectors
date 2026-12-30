#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 腾讯地图 / 腾讯位置服务官方 Key 一键配置向导
# Oddot · Tencent Maps Official Location Services Key Setup Helper
# ==============================================================================

IMPORT_DIR="$HOME/Documents/Oddot-Imports/tencent-maps"
CONSOLE_URL="https://lbs.qq.com/dev/console/application/mine"
GUIDE_URL="https://lbs.qq.com/service/webService/webServiceGuide/webServiceOverview"

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$IMPORT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
  exit 1
fi

prepare_import_dir() {
  mkdir -p "$IMPORT_DIR"
  chmod 700 "$IMPORT_DIR"
}

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Oddot cloud setup helper for tencent-maps (pure cloud; does not create empty Oddot-Imports folders)."
  exit 0
fi

cat <<'EOF'
================================================================
  奇异点 Oddot · 腾讯地图官方 Key & 配额配置助手
  Oddot · Tencent Location Services Key & Quota Setup Helper
================================================================

官方远程 MCP 地址 / Official Endpoint:
  https://mcp.map.qq.com/mcp

控制台配置要点 / Console Checklist:
  1. 在「应用管理 -> 我的应用」创建应用并添加 Key。
  2. 勾选启用「WebServiceAPI」及官方 MCP 服务。
  3. 留意「配额管理」中的每日调用额度（超限时返回状态码 121）。
  4. 若开启了域名白名单/签名校验（错误码 110 / 111 / 120），请确认允许本机访问。

安全提示 / Security Note:
  - 本脚本不会记录、显示或保存你的 Key。
  - 奇异点仅按单次提问查询地点与地理编码，绝不推断家庭住址或个人行程。
================================================================
EOF

printf "是否用浏览器打开腾讯位置服务控制台？[Y/n] (Open Tencent LBS console?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$CONSOLE_URL" || true
    open "$GUIDE_URL" || true
  else
    echo "请手动访问 / Please visit: $CONSOLE_URL"
    echo "WebService 文档 / Docs: $GUIDE_URL"
  fi
fi

echo ""
printf "可选：粘贴腾讯位置服务 Key 进行本地离线格式校验（输入隐藏，不落盘，回车跳过）: "
read -r -s key_input || key_input=""
echo ""

if [[ -n "$key_input" ]]; then
  trimmed="${key_input#"${key_input%%[![:space:]]*}"}"
  trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"
  key_len=${#trimmed}
  if (( key_len < 6 )); then
    echo "[警告 / Warning] 凭据过短，请确认是否完整复制。"
  elif [[ "$trimmed" =~ ^[A-Z0-9]{5}(-[A-Z0-9]{5}){5}$ ]]; then
    echo "[通过 / OK] 匹配标准腾讯位置服务 Key 格式（6 组 5 位编码）。请直接粘贴到奇异点密钥框。"
  elif [[ "$trimmed" == [Bb][Ee][Aa][Rr][Ee][Rr]\ * ]]; then
    echo "[通过 / OK] 识别为 Bearer 令牌格式（长度 ${key_len}）。请直接粘贴到奇异点密钥框。"
  else
    echo "[提示 / Info] 格式为非标准 6x5 Key（长度 ${key_len}）。如确认来自 lbs.qq.com 官方控制台，可直接粘贴到奇异点验证。"
  fi
  unset key_input trimmed
else
  echo "已跳过离线格式校验。"
fi

echo ""
echo "下一步 / Next Steps:"
echo "  1. 打开奇异点 -> 数据源 -> 腾讯地图"
echo "  2. 粘贴腾讯位置服务 Key（仅存本机 macOS 钥匙串）并点击「连接并同步」"
echo ""
pause_if_tty
