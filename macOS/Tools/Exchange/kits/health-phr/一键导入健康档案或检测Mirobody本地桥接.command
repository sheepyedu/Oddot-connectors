#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 健康与体检 PHR 本地桥接检测与向导
# Oddot · Health PHR / Apple Health & Mirobody Local/LAN Bridge Helper
# ==============================================================================

CONNECTOR_ID="health-phr"
IMPORT_DIR="$HOME/Documents/Oddot-Imports/$CONNECTOR_ID"
DEFAULT_URL="http://127.0.0.1:8000/mcp"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Probes local loopback ports and guides local bridge setup for Health PHR / Apple Health & Mirobody (health-phr)."
  exit 0
fi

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
  奇异点 Oddot · 健康与体检 PHR 本地桥接检测助手
  Oddot · Health PHR / Apple Health & Mirobody Local Bridge Probe & Setup
======================================================================

推荐本地部署与启动方式 / Local Setup Commands:
  方式 A（零部署本地导入 · 推荐）：
    - iPhone「健康」App → 右上角头像 → 导出所有健康数据 → 解压得到 export.xml（或 Garmin CSV/JSON）。
    - 下方直接拖入 export.xml，脚本自动归档到 ~/Documents/Oddot-Imports/health-phr/。
  方式 B（自托管本机 Mirobody / Garmin MCP）：
    - 在本机启动 Mirobody PHR 或 Health Auto Export MCP 服务（常见端口 8000 / 8088）。
    - 在奇异点填入本机地址（如 http://127.0.0.1:8000/mcp）。

安全与隐私边界 / Security & Privacy:
  - 100% 本地保留健康与体检数据，严格保留原始本地时区偏移（如 +0800），默认与工作区隔离。
  - 非医疗诊断声明：所有指标归档仅供个人健康整理参考，不构成医疗诊断或用药建议。
  - 仅探测本机回环 / 局域网地址，自动拒绝公网未加密 HTTP 与云元数据 IP。
======================================================================
BANNER

echo ""
echo "正在检测本机常见服务端口（仅 127.0.0.1 / .local，超时 2 秒）..."
DETECTED_URL=""
PROBE_LIST=("http://127.0.0.1:8000/mcp" "http://127.0.0.1:8088/mcp" "http://127.0.0.1:3001/mcp")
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
echo ""
echo "是否同时整理 Apple Health (export.xml) / 体检 CSV / JSON 到本地导入目录？"
echo "  [1] 自动查找 ~/Downloads 中最新的 export.xml / health CSV / JSON"
echo "  [2] 手动拖入本地健康导出文件"
echo "  [3] 复制内置示例档案 (sample-health-phr.xml) 体验离线解析"
echo "  [Enter] 仅使用上方本地 MCP 桥接地址，跳过文件导入"
read -r -p "请选择 [1/2/3/Enter]: " h_choice || h_choice=""
H_SRC=""
case "$h_choice" in
  1)
    if [[ -d "$HOME/Downloads" ]]; then
      H_SRC="$(
        find "$HOME/Downloads" -maxdepth 3 -type f ! -type l \
          \( -iname "export.xml" -o -iname "*health*.xml" -o -iname "*health*.csv" -o -iname "*garmin*.csv" -o -iname "*health*.json" \) \
          -print0 2>/dev/null \
        | xargs -0 ls -t 2>/dev/null | head -n 1 || true
      )"
    fi
    if [[ -z "$H_SRC" ]]; then
      echo "暂未在 ~/Downloads 找到健康导出文件，改用示例档案 sample-health-phr.xml。"
      H_SRC="$SCRIPT_DIR/sample-health-phr.xml"
    fi
    ;;
  2)
    read -r -p "请将 export.xml / CSV / JSON 拖到此窗口后回车: " H_SRC || H_SRC=""
    H_SRC="${H_SRC#"${H_SRC%%[![:space:]]*}"}"
    H_SRC="${H_SRC%"${H_SRC##*[![:space:]]}"}"
    H_SRC="${H_SRC#\'}"
    H_SRC="${H_SRC%\'}"
    H_SRC="${H_SRC#\"}"
    H_SRC="${H_SRC%\"}"
    H_SRC="${H_SRC//\\ / }"
    ;;
  3)
    H_SRC="$SCRIPT_DIR/sample-health-phr.xml"
    ;;
  *)
    H_SRC=""
    ;;
esac
if [[ -n "$H_SRC" ]]; then
  if [[ -L "$H_SRC" ]]; then
    echo "[安全拦截] 拒绝软链接文件。"
  elif [[ -f "$H_SRC" ]]; then
    H_BYTES="$(stat -f%z "$H_SRC" 2>/dev/null || wc -c < "$H_SRC")"
    if (( H_BYTES > 268435456 )); then
      echo "[安全拦截] 健康档案单文件超过 256 MB 上限。"
    else
      mkdir -p "$IMPORT_DIR"
      chmod 700 "$IMPORT_DIR"
      H_DEST="$IMPORT_DIR/$(basename "$H_SRC")"
      if [[ -L "$H_DEST" ]]; then
        echo "[安全拦截] 目标路径为软链接，拒绝覆盖：$H_DEST" >&2
        pause_if_tty
        exit 1
      fi
      if [[ -e "$H_DEST" && "$H_SRC" -ef "$H_DEST" ]]; then
        echo "[跳过] 健康档案已在导入目录中：$H_DEST"
      else
        TMP_H="$H_DEST.tmp.$$"
        cp -p "$H_SRC" "$TMP_H"
        chmod 600 "$TMP_H"
        mv -f "$TMP_H" "$H_DEST"
      fi
      RECOMMEND_URL="$H_DEST"
      if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
        open "$IMPORT_DIR" || true
      fi
      echo "[已就绪] 健康档案已复制到：$H_DEST"
      echo "请在奇异点 → 健康与体检 PHR 点击「自动检测导入目录」并点「连接并同步」！"
    fi
  else
    echo "[提示] 未找到文件：$H_SRC"
  fi
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$RECOMMEND_URL" | pbcopy || true
  echo ""
  echo "已将推荐路径/地址复制到剪贴板：$RECOMMEND_URL"
fi

echo ""
echo "下一步 / Next Steps:"
echo "  1. 返回奇异点 Oddot → 连接器 → 健康与体检 PHR"
echo "  2. 在地址/路径栏粘贴：${RECOMMEND_URL}（本地导入也可直接点「自动检测导入目录」），按需填写令牌（存本机钥匙串）"
echo "  3. 勾选第三方确认并点击「连接并同步」"
echo ""
pause_if_tty
