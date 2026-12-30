#!/bin/bash
set -euo pipefail

# Oddot NetEase Cloud Music Kit Helper (Official ncm-cli & Playlist Export Fallback)
IMPORT_DIR="${HOME}/Documents/Oddot-Imports/netease-music"
OUTPUT_JSON="${IMPORT_DIR}/latest.json"
REPO_URL="https://github.com/NetEase/skills"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_JSON="${SCRIPT_DIR}/sample-netease-music.json"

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
  Oddot 奇异点 · 网易云音乐（官方 ncm-cli 与歌单导出导入助手）
  NetEase Cloud Music Official ncm-cli & Playlist Fallback Helper
======================================================================
  说明 / Notes:
  - 严格只读模式：仅导出歌单元数据、每日推荐与听歌偏好摘要。
  - 播放控制、收藏/取消收藏、评论与歌单写入功能均默认禁用。
  - 如暂未申请网易云音乐开放平台合作伙伴资质（NetEase/skills ncm-cli），
    可直接使用选项 [2] 导入标准 CSV / JSON / M3U8 歌单文件。
======================================================================
BANNER

echo ""
echo "导入目录 / Import folder: ${IMPORT_DIR}"
echo ""
echo "请选择操作 / Choose an action:"
echo "  [1] 使用官方合作伙伴 ncm-cli 导出歌单与日推到 latest.json"
echo "      Export via official NetEase/skills (ncm-cli)"
echo "  [2] 无需伙伴资质：导入已有歌单 CSV / JSON / M3U8 文件"
echo "      Fallback: import a standard CSV / JSON / M3U8 playlist file"
echo "  [3] 复制示例模板 sample-netease-music.json 并打开导入目录"
echo "      Copy sample-netease-music.json and open import folder"
echo "  [4] 打开官方 NetEase/skills 仓库说明 (${REPO_URL})"
echo "      Open official NetEase/skills repository"
echo ""
if ! read -r -p "请输入选项 [1-4] (默认 2): " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
CHOICE="${CHOICE:-2}"

case "${CHOICE}" in
  1)
    echo ""
    if command -v ncm-cli >/dev/null 2>&1; then
      echo "已检测到官方 ncm-cli: $(command -v ncm-cli)"
      echo "请先确认已在终端完成 ncm-cli 官方登录（仅读取歌单，不触发播放或写入）。"
      if ncm-cli export --readonly --format json --output "${OUTPUT_JSON}"; then
        echo "导出成功 / Export saved to: ${OUTPUT_JSON}"
      else
        echo ""
        echo "导出未完成：如尚未获取官方合作伙伴凭证，请重新运行并选择 [2] 导入标准歌单文件。"
        echo "Export did not complete. If you lack partner credentials, use option [2] instead."
      fi
    else
      echo "未检测到 ncm-cli。"
      echo "官方仓库：${REPO_URL}"
      echo "若暂未申请开放平台合作伙伴凭证，可直接重新运行本脚本并选择 [2] 导入 CSV/JSON/M3U8 歌单。"
    fi
    ;;
  2)
    echo ""
    if ! read -r -p "请拖入或输入歌单文件路径（支持 .csv / .json / .jsonl / .m3u8）: " SRC_FILE; then echo "已取消。"; exit 0; fi
    SRC_FILE="$(clean_path "${SRC_FILE}")"
    if [[ -L "${SRC_FILE}" ]]; then
      echo "安全提示：不支持符号链接文件，请提供真实歌单文件路径。"
      exit 1
    fi
    if [[ ! -f "${SRC_FILE}" ]]; then
      echo "未找到文件 / File not found: ${SRC_FILE}"
      exit 1
    fi
    LOWER_NAME="$(printf '%s' "${SRC_FILE}" | tr '[:upper:]' '[:lower:]')"
    case "${LOWER_NAME}" in
      *.json)
        DEST_FILE="${OUTPUT_JSON}"
        ;;
      *.jsonl|*.ndjson|*.csv|*.m3u8|*.m3u)
        DEST_FILE="${IMPORT_DIR}/$(basename "${SRC_FILE}")"
        ;;
      *)
        echo "不支持的文件格式，请提供 .csv / .json / .jsonl / .m3u8 文件。"
        exit 1
        ;;
    esac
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
      echo "已复制到 / Copied playlist to: ${DEST_FILE}"
    fi
    ;;
  3)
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
      echo "未找到 sample-netease-music.json，仅打开导入目录。"
    fi
    ;;
  4)
    open "${REPO_URL}" 2>/dev/null || echo "请手动访问: ${REPO_URL}"
    ;;
  *)
    echo "无效选项 / Invalid option: ${CHOICE}"
    exit 1
    ;;
esac

echo ""
echo "下一步 / Next step:"
echo "  打开奇异点「网易云音乐（官方 CLI 与歌单导入）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then open "${IMPORT_DIR}" 2>/dev/null || true; fi
echo ""
pause_if_tty
