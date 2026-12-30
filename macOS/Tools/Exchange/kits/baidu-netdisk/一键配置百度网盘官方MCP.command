#!/bin/bash
set -euo pipefail

# Oddot Baidu Netdisk Kit Helper (Official Read-Only MCP & Folder-Scoped Setup)
IMPORT_DIR="${HOME}/Documents/Oddot-Imports/baidu-netdisk"
OUTPUT_JSON="${IMPORT_DIR}/latest.json"
CONFIG_DIR="${IMPORT_DIR}/.config"
POLICY_JSON="${CONFIG_DIR}/readonly-policy.json"
REMOTE_SSE_URL="https://mcp-pan.baidu.com/sse"
DOCS_URL="https://pan.baidu.com/union/doc/"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_JSON="${SCRIPT_DIR}/sample-baidu-netdisk.json"

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

json_escape() {
  local s="${1:-}"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  s="${s//$'\r'/}"
  s="${s//$'\n'/\\n}"
  s="${s//$'\t'/\\t}"
  printf '%s' "$s"
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "Usage: $(basename "$0")"
  echo "Configures Baidu Netdisk official read-only MCP (${REMOTE_SSE_URL}) or stages sample in ${IMPORT_DIR}."
  exit 0
fi

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "${IMPORT_DIR}" || -L "${CONFIG_DIR}" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "${IMPORT_DIR}" "${CONFIG_DIR}"
chmod 700 "${IMPORT_DIR}" "${CONFIG_DIR}"

cat <<'BANNER'
======================================================================
  Oddot 奇异点 · 百度网盘（官方只读 MCP 安全配置向导）
  Baidu Netdisk Official Read-Only MCP Setup Helper
======================================================================
  官方远程 SSE 端点 / Official Remote SSE Endpoint:
    https://mcp-pan.baidu.com/sse

  最小权限与安全声明 / Least-Privilege Security Policy:
  - 仅允许对您明确选定的单个子目录（如 /Oddot-ReadOnly）执行只读索引。
  - 默认拒绝扫描整个网盘根目录 (/) 或通配符 (*)。
  - 仅放行官方 9 个只读工具：
    get_user_info, get_quota, file_list, file_doc_list, file_image_list,
    file_video_list, file_meta, file_keyword_search, file_semantics_search
  - 以下全部写入/分享/删除工具均被禁用或强制确认门禁拦截：
    upload / create / make_dir / share / link / move / copy / rename / delete
  - 请勿将访问令牌明文保存到本地文件；令牌请仅在奇异点钥匙串 UI 中输入。
======================================================================
BANNER

echo ""
echo "导入与策略目录 / Folder: ${IMPORT_DIR}"
echo ""
echo "请选择接入方式 / Choose a mode:"
echo "  [1] 配置官方远程 SSE MCP (${REMOTE_SSE_URL}) 或本机代理与只读子目录白名单（推荐）"
echo "      Configure official MCP read-only folder policy"
echo "  [2] 打开百度网盘官方 MCP / 开放平台文档 (${DOCS_URL})"
echo "      Open official Baidu Netdisk MCP & OpenAPI docs"
echo "  [3] 离线目录快照模式：复制示例模板 sample-baidu-netdisk.json 到导入目录"
echo "      Offline snapshot mode: copy sample-baidu-netdisk.json to import folder"
echo ""
if ! read -r -p "请输入选项 [1-3] (默认 1): " CHOICE; then
  echo "已退出（无交互输入）。"
  exit 0
fi
CHOICE="${CHOICE:-1}"

case "${CHOICE}" in
  1)
    echo ""
    if ! read -r -p "请输入允许奇异点只读访问的网盘子目录（默认 /Oddot-ReadOnly，禁止 / 或 *）: " TARGET_DIR; then
      TARGET_DIR="/Oddot-ReadOnly"
    fi
    TARGET_DIR="${TARGET_DIR:-/Oddot-ReadOnly}"

    if [[ "${TARGET_DIR}" == "/" || "${TARGET_DIR}" == *"*"* || "${TARGET_DIR}" == *".."* || "${TARGET_DIR}" == *"//"* || "${TARGET_DIR}" != /* ]]; then
      echo "已拦截：为保护网盘数据安全，必须指定以 / 开头的具体子目录，禁止 /、//、* 或 .. 路径。"
      echo "Blocked: please specify a concrete subfolder starting with / (no /, //, *, or ..)."
      pause_if_tty
      exit 1
    fi

    if [[ -L "${POLICY_JSON}" || -L "${CONFIG_DIR}" ]]; then
      echo "安全提示：拒绝写入符号链接目标 / Refusing to write to symlink: ${POLICY_JSON}" >&2
      pause_if_tty
      exit 1
    fi

    ESC_FOLDER="$(json_escape "${TARGET_DIR}")"
    TMP_POLICY="${POLICY_JSON}.tmp.$$"
    cat > "${TMP_POLICY}" <<JSON
{
  "connector": "baidu-netdisk",
  "official_mcp_repo": "baidu-netdisk/mcp",
  "remote_mcp_endpoint": "https://mcp-pan.baidu.com/sse",
  "local_mcp_endpoint_example": "http://127.0.0.1:8088/mcp",
  "allowed_readonly_folder": "${ESC_FOLDER}",
  "allow_root_wildcard": false,
  "allowed_read_tools": ["file_list", "doc_list", "search"],
  "official_sse_readonly_tools": [
    "get_user_info",
    "get_quota",
    "file_list",
    "file_doc_list",
    "file_image_list",
    "file_video_list",
    "file_meta",
    "file_keyword_search",
    "file_semantics_search"
  ],
  "disabled_write_tools": [
    "upload",
    "create",
    "make_dir",
    "mkdir",
    "share",
    "link",
    "move",
    "copy",
    "rename",
    "delete"
  ],
  "note": "Never store credentials in this file. Paste your bearer credential inside Oddot Keychain UI only."
}
JSON
    chmod 600 "${TMP_POLICY}"
    mv -f "${TMP_POLICY}" "${POLICY_JSON}"
    echo "已生成只读策略清单（不含密钥）/ Saved read-only policy (no secrets): ${POLICY_JSON}"

    echo ""
    echo "下一步 / Next steps in Oddot:"
    echo "  方式 A（官方远程 SSE MCP）：在奇异点范围栏填 ${REMOTE_SSE_URL}，凭证栏粘贴令牌。"
    echo "  方式 B（本机官方代理）：启动官方 baidu-netdisk/mcp 后，在奇异点范围栏填 http://127.0.0.1:8088/mcp。"
    echo "  方式 C（只读 OpenAPI）：在奇异点范围栏填 dir=${TARGET_DIR}，凭证栏粘贴令牌。"
    echo "  勾选第三方确认 → 点「连接并同步」。"
    if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
      open "${IMPORT_DIR}" 2>/dev/null || true
    fi
    ;;
  2)
    if [[ -t 0 ]] && command -v open >/dev/null 2>&1; then
      open "${DOCS_URL}" 2>/dev/null || echo "请手动在浏览器访问: ${DOCS_URL}"
    else
      echo "请手动在浏览器访问: ${DOCS_URL}"
    fi
    ;;
  3)
    if [[ -L "${OUTPUT_JSON}" ]]; then
      echo "安全拦截：目标文件为软链接，拒绝覆盖：${OUTPUT_JSON}" >&2
      pause_if_tty
      exit 1
    fi
    if [[ -f "${SAMPLE_JSON}" && ! -L "${SAMPLE_JSON}" ]]; then
      if [[ -e "${OUTPUT_JSON}" && "${SAMPLE_JSON}" -ef "${OUTPUT_JSON}" ]]; then
        echo "示例模板已在导入目录中：${OUTPUT_JSON}"
      else
        TMP_OUT="${OUTPUT_JSON}.tmp.$$"
        cp -p -- "${SAMPLE_JSON}" "${TMP_OUT}"
        chmod 600 "${TMP_OUT}"
        mv -f "${TMP_OUT}" "${OUTPUT_JSON}"
        echo "已复制目录快照模板到 / Copied snapshot template to: ${OUTPUT_JSON}"
      fi
      echo "下一步：打开奇异点「百度网盘（官方只读 MCP）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
    else
      echo "未找到 sample-baidu-netdisk.json，请手动将目录快照 JSON 放入 ${IMPORT_DIR}"
    fi
    if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
      open "${IMPORT_DIR}" 2>/dev/null || true
    fi
    ;;
  *)
    echo "无效选项 / Invalid option: ${CHOICE}"
    pause_if_tty
    exit 1
    ;;
esac

echo ""
pause_if_tty
