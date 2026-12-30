#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 百度地图官方远程 MCP 一键配置向导
# Oddot · Baidu Maps Official Remote MCP Setup Helper
# ==============================================================================

IMPORT_DIR="$HOME/Documents/Oddot-Imports/baidu-maps"
PORTAL_URL="https://lbsyun.baidu.com/apiconsole/key"
MCP_DOC_URL="https://lbsyun.baidu.com/faq/api?title=mcpserver/base"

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
  echo "Oddot cloud setup helper for baidu-maps (pure cloud; does not create empty Oddot-Imports folders)."
  exit 0
fi

cat <<'EOF'
================================================================
  奇异点 Oddot · 百度地图官方远程 MCP 配置助手
  Oddot · Baidu Maps Official Remote MCP Setup Helper
================================================================

官方远程 MCP 地址 / Official Endpoint:
  https://mcp.map.baidu.com/mcp

两种官方凭据区别 / Two Official Credential Modes:
  1) Map Agent Plan Token（推荐）
     - 使用 Authorization Bearer 鉴权，奇异点留空「范围」栏即可自动识别。
  2) 开发者服务端 AK（Server AK）
     - 32 位字母数字组合，创建应用时类型务必选择「服务端」。
     - 奇异点会自动识别 32 位服务端 AK；若为其他长度，可在范围栏填写 ak。

安全提示 / Security Note:
  - 本脚本不会保存、打印或上传你的任何凭据。
  - 奇异点仅按单次提问实时检索路线与地点，绝不推断你的家庭住址。
================================================================
EOF

printf "是否用浏览器打开百度地图开放平台控制台？[Y/n] (Open Baidu LBS console?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$PORTAL_URL" || true
    open "$MCP_DOC_URL" || true
  else
    echo "请手动访问 / Please visit: $PORTAL_URL"
    echo "MCP 文档 / MCP docs: $MCP_DOC_URL"
  fi
fi

echo ""
printf "可选：粘贴凭据进行本地离线格式校验（输入隐藏，不落盘，直接回车跳过）: "
read -r -s cred_input || cred_input=""
echo ""

if [[ -n "$cred_input" ]]; then
  trimmed="${cred_input#"${cred_input%%[![:space:]]*}"}"
  trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"
  bare="$trimmed"
  has_bearer=0
  if [[ "$bare" == [Bb][Ee][Aa][Rr][Ee][Rr]\ * ]]; then
    has_bearer=1
    bare="${bare#*[[:space:]]}"
    bare="${bare#"${bare%%[![:space:]]*}"}"
  fi

  cred_len=${#bare}
  if (( cred_len < 6 )); then
    echo "[警告 / Warning] 凭据长度过短（不足 6 位），请确认是否复制完整。"
  elif [[ "$bare" =~ [[:space:]] ]]; then
    echo "[警告 / Warning] 凭据包含空白字符，请去除换行或空格后再粘贴到奇异点。"
  elif (( has_bearer == 1 )); then
    echo "[通过 / OK] 识别为 Map Agent Plan Bearer 令牌（长度 ${cred_len}）。请直接粘贴到奇异点密钥框，范围栏留空。"
  elif [[ "$bare" =~ ^[A-Za-z0-9]{32}$ && "$bare" != eyJ* ]]; then
    echo "[通过 / OK] 识别为 32 位百度地图服务端 AK。请粘贴到奇异点密钥框，范围栏留空或填 ak。"
  else
    echo "[通过 / OK] 识别为官方 Map Agent Plan Token（长度 ${cred_len}）。请粘贴到奇异点密钥框，范围栏留空。"
  fi
  unset cred_input trimmed bare
else
  echo "已跳过离线格式校验。"
fi

echo ""
echo "下一步 / Next Steps:"
echo "  1. 打开奇异点 -> 数据源 -> 百度地图"
echo "  2. 粘贴凭据（仅保存在本机 macOS 钥匙串）并点击「连接并同步」"
echo ""
pause_if_tty
