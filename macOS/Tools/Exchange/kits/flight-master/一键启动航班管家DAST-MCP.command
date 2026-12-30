#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 航班管家 DAST 官方航空数据 MCP 配置与自检助手
# Oddot · Flight Master DAST Official Aviation Data MCP Setup & Probe Helper
# ==============================================================================

IMPORT_DIR="$HOME/Documents/Oddot-Imports/flight-master"
SNAPSHOT_FILE="$IMPORT_DIR/latest.json"
PORTAL_URL="https://dast.133.cn"

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$IMPORT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止以防越权写入。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$IMPORT_DIR"
chmod 700 "$IMPORT_DIR"

cat <<'EOF'
================================================================
  奇异点 Oddot · 航班管家 DAST 官方 MCP 配置与自检助手
  Oddot · Flight Master DAST Aviation Data MCP Helper
================================================================

推荐接入方式 / Real Working Paths:
  [方式 1 · 推荐一步直连] 官方远程 Streamable HTTP MCP
    - 前往 https://dast.133.cn 获取官方 DAST API Key。
    - 直接在奇异点 -> 数据源 -> 航班管家 DAST 粘贴密钥，连接官方 MCP：https://fly.huoli.com/mcp/dast_mcp
      （控制台 https://dast.133.cn ；兼容旧地址 https://dast.133.cn/mcp）
      （Bearer 鉴权，无需安装 Node.js 或任何本机代理）。

  [方式 2 · 本机 HTTP 桥接或离线快照]
    - 注意：npm 上的 aviation-data-mcp 是 stdio 协议服务端，本身不会监听 HTTP 端口。
    - 若你已自行通过 mcp-proxy / supergateway 等 Streamable HTTP 桥接器在本机
      http://127.0.0.1:<端口>/mcp 暴露只读代理，本脚本可帮你探测该本机端口连通性。
    - 或者将航班动态 JSON 快照放入 ~/Documents/Oddot-Imports/flight-master/latest.json
      直接离线导入奇异点。

合规与数据溯源 / Attribution & Read-Only Scope:
  - 严格只读航班与延误预测参考，不支持订票、值机或改签。
  - 每条延误预测均自动附带观测时间戳与「航班管家 DAST」来源。
  - 本脚本绝不将你的 DAST API Key 写入磁盘或日志。
================================================================
EOF

echo "请选择操作 / Choose an action:"
echo "  1) [推荐] 打开航班管家 DAST 官网获取 API Key (https://dast.133.cn)"
echo "  2) 探测已运行的本机 Streamable HTTP MCP 代理 (http://127.0.0.1:<端口>/mcp)"
echo "  3) 初始化本地 JSON 快照目录并查看导入说明 ($SNAPSHOT_FILE)"
printf "请输入序号 [1/2/3]: "
if ! read -r mode_choice; then echo "已退出（无交互输入）。"; exit 0; fi

case "$mode_choice" in
  1)
    if [[ -t 0 ]] && command -v open >/dev/null 2>&1; then
      open "$PORTAL_URL" || true
    else
      echo "请手动访问 / Please visit: $PORTAL_URL"
    fi
    echo ""
    echo "下一步 / Next Steps:"
    echo "  1. 在 dast.133.cn 控制台复制你的官方 DAST API Key"
    echo "  2. 打开奇异点 -> 数据源 -> 航班管家 DAST"
    echo "  3. 粘贴 API Key（范围栏留空，直连 https://fly.huoli.com/mcp/dast_mcp）→ 勾选确认 → 点「连接并同步」"
    ;;
  2)
    echo ""
    echo "提醒：aviation-data-mcp 本身是 stdio MCP 服务；请确认你已先通过 mcp-proxy 或"
    echo "supergateway 将其桥接为本机 Streamable HTTP MCP（仅限 127.0.0.1）。"
    printf "请输入本机代理端口（默认 8088）: "
    read -r proxy_port || proxy_port="8088"
    proxy_port="${proxy_port:-8088}"
    if [[ ! "$proxy_port" =~ ^[0-9]+$ ]] || (( proxy_port < 1 || proxy_port > 65535 )); then
      echo "[错误 / Error] 端口号无效，请输入 1-65535 之间的整数。"
      exit 1
    fi
    LOCAL_URL="http://127.0.0.1:${proxy_port}/mcp"
    echo "正在探测本机代理: $LOCAL_URL ..."
    if command -v curl >/dev/null 2>&1; then
      HTTP_CODE="$(curl -sS -m 5 -o /dev/null -w '%{http_code}' \
        -X POST "$LOCAL_URL" \
        -H 'Content-Type: application/json' \
        -H 'Accept: application/json, text/event-stream' \
        -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"Oddot-Probe","version":"1.0.0"}}}' || echo "000")"
      if [[ "$HTTP_CODE" =~ ^(200|202|401|403)$ ]]; then
        echo "[就绪 / Reachable] 本机代理响应 HTTP ${HTTP_CODE}。"
        echo "请在奇异点 -> 航班管家 DAST 的范围栏填入: $LOCAL_URL"
      else
        echo "[未检测到 / Not reachable] 本机 $LOCAL_URL 未响应（HTTP ${HTTP_CODE}）。"
        echo "请确认你的 mcp-proxy / supergateway 已启动，或改用方式 1 直接连接 https://dast.133.cn/mcp。"
      fi
    else
      echo "系统未找到 curl；请在奇异点范围栏填入 $LOCAL_URL 直接测试连通性。"
    fi
    ;;
  *)
    echo ""
    echo "本地快照目录已就绪（权限 700）: $IMPORT_DIR"
    echo "你可以将航班动态 JSON 快照保存为:"
    echo "  $SNAPSHOT_FILE"
    echo "（格式参考同目录的 sample-flight-master.json，每条延误预测含观测时间与数据来源）"
    echo "保存后打开奇异点「航班管家 DAST」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
    ;;
esac

echo ""
pause_if_tty
