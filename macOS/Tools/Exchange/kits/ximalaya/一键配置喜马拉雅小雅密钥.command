#!/bin/bash
set -euo pipefail

# Oddot Ximalaya Kit Helper (Official Xiaoya Skill API Key & Local Import Prep)
IMPORT_DIR="${HOME}/Documents/Oddot-Imports/ximalaya"
OUTPUT_JSON="${IMPORT_DIR}/latest.json"
PORTAL_URL="https://www.ximalaya.com/xiaoya-skill/index.html"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_JSON="${SCRIPT_DIR}/sample-ximalaya.json"

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

clean_path() {
  local raw="${1:-}"
  raw="${raw#"${raw%%[![:space:]]*}"}"
  raw="${raw%"${raw##*[![:space:]]}"}"
  if [[ "$raw" == \'*\' && ${#raw} -ge 2 ]]; then
    raw="${raw#\'}"
    raw="${raw%\'}"
  elif [[ "$raw" == \"*\" && ${#raw} -ge 2 ]]; then
    raw="${raw#\"}"
    raw="${raw%\"}"
  else
    local out="" i=0 len=${#raw} ch next
    while (( i < len )); do
      ch="${raw:i:1}"
      if [[ "$ch" == "\\" && $((i + 1)) -lt $len ]]; then
        next="${raw:i+1:1}"
        out+="$next"
        i=$((i + 2))
      else
        out+="$ch"
        i=$((i + 1))
      fi
    done
    raw="$out"
  fi
  if [[ "$raw" == "~" ]]; then
    raw="$HOME"
  elif [[ "$raw" == "~/"* ]]; then
    raw="$HOME/${raw:2}"
  fi
  printf '%s' "$raw"
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "${IMPORT_DIR}" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "${IMPORT_DIR}"
chmod 700 "${IMPORT_DIR}"

cat <<'BANNER'
======================================================================
  Oddot 奇异点 · 喜马拉雅（官方小雅技能密钥与本地导入配置助手）
  Ximalaya Xiaoya Skill Key & Offline Podcast Import Helper
======================================================================
  安全与保真提示 / Security & Fidelity Notice:
  - 请仅在奇异点 (Oddot) 详情页粘贴您的小雅 API Key（系统仅存于 macOS 钥匙串）。
  - 切勿将 API Key 写入纯文本文件、脚本或公开分享目录。
  - 奇异点只同步官方接口或导入文件中真实存在的收听进度，绝不虚构播放进度。
======================================================================
BANNER

echo ""
echo "导入目录已就绪 / Import folder ready: ${IMPORT_DIR}"
echo ""
echo "请选择操作 / Choose an action:"
echo "  [1] 在浏览器打开喜马拉雅小雅技能页获取只读 API Key（推荐）"
echo "      Open Xiaoya Skill portal in browser (${PORTAL_URL})"
echo "  [2] 离线导入模式：复制示例模板 sample-ximalaya.json 到导入目录"
echo "      Offline mode: copy sample-ximalaya.json to import folder"
echo "  [3] 导入已有本地 JSON / CSV / OPML 文件到导入目录"
echo "      Copy an existing local JSON / CSV / OPML file into import folder"
echo ""
if ! read -r -p "请输入选项 [1-3] (默认 1): " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
CHOICE="${CHOICE:-1}"

case "${CHOICE}" in
  1)
    echo ""
    echo "正在打开喜马拉雅官方小雅技能页面 / Opening: ${PORTAL_URL}"
    if [[ -t 0 ]] && command -v open >/dev/null 2>&1; then open "${PORTAL_URL}" 2>/dev/null || true; else echo "请手动在浏览器访问: ${PORTAL_URL}"; fi
    echo ""
    echo "获取个人只读 API Key 后，请直接粘贴到奇异点「喜马拉雅（小雅开放密钥）」详情页的凭证栏。"
    echo "Paste the read-only key directly into Oddot's Ximalaya credential field (Keychain only)."
    ;;
  2)
    if [[ -L "${OUTPUT_JSON}" ]]; then
      echo "安全拦截：目标文件为软链接，拒绝覆盖：${OUTPUT_JSON}" >&2
      pause_if_tty
      exit 1
    fi
    if [[ -f "${SAMPLE_JSON}" && ! -L "${SAMPLE_JSON}" ]]; then
      TMP_CP="${OUTPUT_JSON}.tmp.$$"
      cp -p -- "${SAMPLE_JSON}" "${TMP_CP}"
      chmod 600 "${TMP_CP}"
      mv -f "${TMP_CP}" "${OUTPUT_JSON}"
      echo "已复制示例模板到 / Copied sample template to: ${OUTPUT_JSON}"
    else
      echo "未找到同目录 sample-ximalaya.json，请手动将 JSON/CSV/OPML 放入 ${IMPORT_DIR}"
    fi
    if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then open "${IMPORT_DIR}" 2>/dev/null || true; fi
    ;;
  3)
    echo ""
    if ! read -r -p "请拖入或输入本地 .json / .csv / .opml 文件路径: " SRC_FILE; then echo "已取消。"; exit 0; fi
    SRC_FILE="$(clean_path "${SRC_FILE}")"
    if [[ -L "${SRC_FILE}" ]]; then
      echo "安全提示：不支持符号链接文件，请提供真实文件路径。"
      exit 1
    fi
    if [[ ! -f "${SRC_FILE}" ]]; then
      echo "未找到文件 / File not found: ${SRC_FILE}"
      exit 1
    fi
    BASENAME="$(basename "${SRC_FILE}")"
    DEST_FILE="${IMPORT_DIR}/${BASENAME}"
    if [[ -L "${DEST_FILE}" ]]; then
      echo "安全提示：目标路径是符号链接，已拒绝覆盖: ${DEST_FILE}"
      exit 1
    fi
    if [[ -e "${DEST_FILE}" && "${SRC_FILE}" -ef "${DEST_FILE}" ]]; then
      echo "文件已在导入目录中，无需重复复制 / File already in import folder: ${DEST_FILE}"
    else
      TMP_CP="${DEST_FILE}.tmp.$$"
      cp -p -- "${SRC_FILE}" "${TMP_CP}"
      chmod 600 "${TMP_CP}"
      mv -f "${TMP_CP}" "${DEST_FILE}"
      echo "已复制到 / Copied to: ${DEST_FILE}"
    fi
    if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then open "${IMPORT_DIR}" 2>/dev/null || true; fi
    ;;
  *)
    echo "无效选项 / Invalid option: ${CHOICE}"
    exit 1
    ;;
esac

echo ""
echo "下一步：打开奇异点「喜马拉雅（小雅开放密钥）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
echo ""
pause_if_tty
