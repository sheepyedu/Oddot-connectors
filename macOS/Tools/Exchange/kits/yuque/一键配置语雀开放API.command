#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 语雀 一键配置向导
# Oddot · Yuque Official Setup Helper
# ==============================================================================

CONNECTOR_ID="yuque"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
PORTAL_URL="https://www.yuque.com/settings/tokens"
PROBE_URL="https://www.yuque.com/api/v2/user"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Oddot setup wizard for Yuque (yuque). Opens official portal and checks format/reachability without saving secrets."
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
  奇异点 Oddot · 语雀 一键配置助手
  Oddot · Yuque Setup Helper
======================================================================

官方接口 / Official Endpoint:
  https://www.yuque.com/api/v2（或 https://<团队空间>.yuque.com/api/v2）
官方控制台 / Official Portal:
  https://www.yuque.com/settings/tokens

3 步完成配置 / 3 Simple Steps:
  第 1 步：登录语雀 → 个人设置 → Token（需个人付费会员或企业空间权限），新建只读权限令牌。
  第 2 步：复制生成的令牌（企业空间用户同时记下空间二级域名）。
  第 3 步：返回奇异点 → 语雀，可选填企业空间域名、粘贴令牌并点「连接并同步」。

凭据与范围说明 / Credential & Scope:
  - 凭据格式：语雀个人付费会员或企业空间团队 API 令牌（X-Auth-Token）
  - 范围格式：留空默认 www.yuque.com；企业空间请填专属域名（如 myteam.yuque.com）

安全与隐私提示 / Privacy & Security:
  - 仅直连 *.yuque.com 官方 OpenAPI v2 同步知识库与文档，不修改或删除文档。
  - 本脚本绝不保存、打印或上传你的任何密钥；密钥仅写入奇异点本机 macOS 钥匙串。
======================================================================
BANNER

echo ""
printf "是否现在用浏览器打开「语雀个人/团队 Token 设置页」？[Y/n] (Open portal?): "
read -r open_choice || open_choice="n"
if [[ -z "${open_choice}" || "${open_choice}" =~ ^[Yy]$ ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$PORTAL_URL" || true
    echo "已在浏览器打开：https://www.yuque.com/settings/tokens"
  else
    echo "请手动访问 / Please visit: https://www.yuque.com/settings/tokens"
  fi
fi

echo ""
printf "可选：输入语雀企业空间域名进行校验（个人空间直接回车留空）: "
read -r yq_host || yq_host=""
if [[ -n "$yq_host" ]]; then
  yq_host="${yq_host#https://}"
  yq_host="${yq_host%%/*}"
  if [[ "$yq_host" =~ ^[a-z0-9-]+\.yuque\.com$ ]]; then
    echo "[通过 / OK] 语雀空间域名格式有效：$yq_host"
  else
    echo "[提示] 语雀空间域名必须形如 yourteam.yuque.com。"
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
echo "  1. 返回奇异点 Oddot → 连接器 → 语雀"
echo "  2. 按上方说明填写范围（如需）并粘贴凭据（仅保存在本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
