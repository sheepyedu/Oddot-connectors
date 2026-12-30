#!/bin/bash
set -euo pipefail

# ==============================================================================
# 奇异点 Oddot · 飞猪 FlyAI 官方 CLI 安装与单次按需查询助手
# Oddot · Fliggy FlyAI Official CLI Install & Single On-Demand Search Helper
# ==============================================================================

IMPORT_DIR="$HOME/Documents/Oddot-Imports/fliggy"
OUTPUT_FILE="$IMPORT_DIR/latest.json"
PORTAL_URL="https://open.fly.ai"
MCP_URL="https://flyai.open.fliggy.com/mcp"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="$SCRIPT_DIR/sample-fliggy.json"

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

find_python3() {
  local cand
  for cand in \
    "$HOME/Applications/Oddot.app/Contents/Resources/Connector/python/bin/python3.12" \
    "/Applications/Oddot.app/Contents/Resources/Connector/python/bin/python3.12" \
    "/opt/homebrew/bin/python3" \
    "/usr/local/bin/python3"; do
    if [[ -x "$cand" ]]; then
      printf '%s' "$cand"
      return 0
    fi
  done
  cand="$(command -v python3 2>/dev/null || true)"
  if [[ -n "$cand" && "$cand" != "/usr/bin/python3" && -x "$cand" ]]; then
    printf '%s' "$cand"
    return 0
  fi
  if [[ -x "/usr/bin/python3" ]] && { [[ "$(uname -s)" == Linux ]] || xcode-select -p >/dev/null 2>&1; }; then
    # Guarded fallback: avoids unguarded /usr/bin/python3 -I -B Xcode CLT stub crash on clean Macs
    printf '%s' "/usr/bin/python3"
    return 0
  fi
  return 1
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Fliggy FlyAI helper (fliggy). Stages single on-demand CLI query or sample JSON into $IMPORT_DIR."
  exit 0
fi

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$IMPORT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$IMPORT_DIR"
chmod 700 "$IMPORT_DIR"

copy_sample_snapshot() {
  if [[ -L "$OUTPUT_FILE" ]]; then
    echo "安全拦截：目标文件为软链接，拒绝覆盖：$OUTPUT_FILE" >&2
    pause_if_tty
    exit 1
  fi
  if [[ ! -f "$SAMPLE_FILE" || -L "$SAMPLE_FILE" ]]; then
    echo "[提示 / Notice] 未找到示例文件 sample-fliggy.json。"
    return 1
  fi
  local tmp_sample="$IMPORT_DIR/.sample.tmp.$$"
  cp -p -- "$SAMPLE_FILE" "$tmp_sample"
  chmod 600 "$tmp_sample"
  mv -f "$tmp_sample" "$OUTPUT_FILE"
  echo "[完成 / Success] 已复制示例比价快照到：$OUTPUT_FILE"
  echo "下一步：打开奇异点「飞猪 FlyAI」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
}

cat <<EOF
================================================================
  奇异点 Oddot · 飞猪 FlyAI 官方 CLI / 比价快照助手
  Oddot · Fliggy FlyAI Official CLI & Snapshot Helper
================================================================

官方开放平台 / Portal : ${PORTAL_URL}
官方远程 MCP / MCP    : ${MCP_URL}

重要合规与防封禁警告 / Compliance & HTTP 451 Warning:
  - 仅限人工按需执行【单次】机票、酒店或景点只读比价。
  - 严禁编写循环脚本、高频轮询或批量抓取，否则可能触发飞猪 HTTP 451 / 429 熔断。
  - 奇异点只做只读比价与退改规则展示；如需预订，请点击结果中的飞猪官方链接前往官方页下单。
================================================================
EOF

if ! command -v flyai >/dev/null 2>&1; then
  echo "[提示 / Info] 本机尚未检测到官方 flyai CLI 命令。"
  echo "请选择操作 / Choose an option:"
  echo "  [1] 在浏览器打开飞猪 FlyAI 开放平台 (${PORTAL_URL})"
  echo "  [2] 复制内置示例快照 (sample-fliggy.json) 立即体验离线同步"
  echo "  [3] 退出 / Exit"
  printf "请输入选项 [1/2/3]（默认 1）: "
  if ! read -r mode_choice; then
    echo "已退出（无交互输入）。"
    exit 0
  fi
  case "${mode_choice:-1}" in
    1)
      if [[ -t 0 ]] && command -v open >/dev/null 2>&1; then
        open "$PORTAL_URL" || true
      fi
      echo ""
      echo "安装完成官方 flyai CLI 后，重新双击本脚本即可将单次查询结果保存至：$OUTPUT_FILE"
      echo "或者你也可以在奇异点直接粘贴飞猪官方 MCP Key 连接 ${MCP_URL}"
      ;;
    2)
      copy_sample_snapshot
      ;;
    *)
      echo "已退出 / Done."
      ;;
  esac
  echo ""
  pause_if_tty
  exit 0
fi

echo "[已检测到 / Found] 官方 flyai CLI: $(command -v flyai)"
echo ""
printf "请输入单次查询内容（例：上海到北京 2026-05-01 机票；输入 sample 复制示例快照；回车跳过）: "
if ! read -r query_text; then
  echo "已退出（无交互输入）。"
  exit 0
fi

if [[ -z "$query_text" ]]; then
  echo "未输入查询词，已安全退出（不发起网络请求）。"
  pause_if_tty
  exit 0
fi

if [[ "$query_text" == "sample" || "$query_text" == "SAMPLE" ]]; then
  copy_sample_snapshot
  pause_if_tty
  exit 0
fi

if [[ -L "$OUTPUT_FILE" ]]; then
  echo "安全拦截：目标文件为软链接，拒绝覆盖：$OUTPUT_FILE" >&2
  pause_if_tty
  exit 1
fi

TMP_FILE="$IMPORT_DIR/.latest.tmp.$$"
trap 'rm -f "$TMP_FILE"' EXIT

echo "正在执行单次按需只读查询（无重试、无轮询）..."
if flyai search --json "$query_text" > "$TMP_FILE" 2>/dev/null; then
  if [[ ! -s "$TMP_FILE" ]]; then
    echo ""
    echo "[提示 / Notice] 本次 flyai CLI 返回空内容，已保留原有快照（不覆盖 latest.json）。"
  else
    json_ok=0
    PY_BIN="$(find_python3 || true)"
    if [[ -n "$PY_BIN" ]]; then
      if "$PY_BIN" -I -S -B -c 'import json, sys; obj = json.load(open(sys.argv[1], encoding="utf-8")); assert isinstance(obj, (dict, list))' "$TMP_FILE" >/dev/null 2>&1; then
        json_ok=1
      fi
    elif command -v plutil >/dev/null 2>&1; then
      if plutil -convert json -o /dev/null "$TMP_FILE" >/dev/null 2>&1; then
        json_ok=1
      fi
    else
      if head -c 1 "$TMP_FILE" | grep -qE '^[\{\[]$'; then
        json_ok=1
      fi
    fi

    if (( json_ok == 1 )); then
      chmod 600 "$TMP_FILE"
      mv -f "$TMP_FILE" "$OUTPUT_FILE"
      echo ""
      echo "[完成 / Success] 已将单次比价快照写入：$OUTPUT_FILE"
      echo "下一步：打开奇异点「飞猪 FlyAI」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
    else
      echo ""
      echo "[提示 / Notice] 本次 flyai CLI 输出不是有效 JSON，已保留原有快照（不覆盖 latest.json）。"
      echo "请勿短时间重复重试，避免触发 HTTP 451 / 429 限制。可前往 $PORTAL_URL 核对最新 CLI 参数。"
    fi
  fi
else
  echo ""
  echo "[提示 / Notice] 本次 flyai CLI 查询未成功（可能触发限流、需要登录或参数版本差异），已保留原有快照。"
  echo "请勿短时间重复重试，避免触发 HTTP 451 / 429 限制。可前往 $PORTAL_URL 核对最新 CLI 参数。"
fi

echo ""
pause_if_tty
