#!/bin/bash
set -euo pipefail
umask 077

PORTAL_URL="https://y.qq.com/n/ryqq_v2/qqmusic_skills"
OUT_DIR="${HOME}/Documents/Oddot-Imports/qq-music"
MAX_BYTES=$((64 * 1024 * 1024))

TMP_OUT=""
TMP_ERR=""
TMP_STAGE=""

cleanup() {
  [[ -n "${TMP_OUT:-}" ]] && rm -f "${TMP_OUT}"
  [[ -n "${TMP_ERR:-}" ]] && rm -f "${TMP_ERR}"
  [[ -n "${TMP_STAGE:-}" ]] && rm -f "${TMP_STAGE}"
  return 0
}
trap cleanup EXIT

pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$OUT_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止以防越权写入。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

clear || true
cat <<'BANNER'
========================================================================
  奇异点 Oddot · QQ 音乐官方技能 API Key 获取指引
  Oddot · Official QQ Music Skills API Key Guide
========================================================================
  官方页面 / Portal : https://y.qq.com/n/ryqq_v2/qqmusic_skills
  官方接口 / API    : https://a.y.qq.com (comm/params 官方技能请求格式)
  读取范围 / Scope  : 日/周/月聚合听歌统计、个性化推荐、指定歌单元数据（严格只读）
  隐私说明 / Safety : 本脚本不会读取或保存你的密钥；请直接在奇异点粘贴（存钥匙串）
  版本说明 / Note   : 官方技能不含逐首播放流水；如需离线导入个人收藏歌单，
                      请改用「QQ 音乐歌单（社区版）」连接器。
========================================================================

BANNER

echo "正在打开腾讯音乐官方技能页面 / Opening Official QQ Music Skills portal..."
if [[ -t 0 ]] && command -v open >/dev/null 2>&1; then open "${PORTAL_URL}" || true; fi

cat <<'STEPS'

接下来只需 3 步 / Next 3 simple steps:
  1. 在刚刚打开的 QQ 音乐官方页面扫码或登录个人账号，生成你的官方 Skills API Key。
     Sign in on the official page and create your personal qqmusic-skills API key.
  2. 复制该 API Key，切回奇异点（Oddot）-> 打开「QQ 音乐」连接器 -> 粘贴到密钥框。
     Paste the API key into Oddot's QQ Music connector (stored only in macOS Keychain).
  3. （可选）在范围框填入想同步的歌单 ID（多个用逗号分隔），然后点击「连接并同步」。
     (Optional) Enter playlist IDs in Scope, then click Connect and sync.

可选模式 / Optional Local Export Mode:
  若你已通过官方 qqmusic-skills 导出了本地 JSON/JSONL 文件，也可以现在拖入保存到:
  ~/Documents/Oddot-Imports/qq-music/latest.json
STEPS

echo ""
printf "是否导入本地官方导出文件？输入 [I] 导入，或直接按回车完成 / Press [I] to import local file or Enter to finish: "
read -r choice || exit 0

if [[ "${choice}" == "i" || "${choice}" == "I" ]]; then
  echo "请拖入官方 qqmusic-skills 导出的 JSON/JSONL 文件后按回车："
  read -r RAW_PATH || exit 0
  RAW_PATH="${RAW_PATH#"${RAW_PATH%%[![:space:]]*}"}"
  RAW_PATH="${RAW_PATH%"${RAW_PATH##*[![:space:]]}"}"
  RAW_PATH="${RAW_PATH%\'}"
  RAW_PATH="${RAW_PATH#\'}"
  RAW_PATH="${RAW_PATH%\"}"
  RAW_PATH="${RAW_PATH#\"}"
  RAW_PATH="${RAW_PATH//\\ / }"

  if [[ -z "${RAW_PATH}" ]]; then
    echo "未提供文件，已结束。/ No file selected."
    exit 0
  fi
  if [[ -L "${RAW_PATH}" ]]; then
    echo "错误：安全策略拒绝符号链接文件。/ Error: Symlinks are rejected."
    exit 1
  fi
  if [[ ! -f "${RAW_PATH}" ]]; then
    echo "错误：找不到文件 ${RAW_PATH} / Error: File not found."
    exit 1
  fi
  size="$(stat -f%z "${RAW_PATH}" 2>/dev/null || stat -c%s -- "${RAW_PATH}")"
  if (( size > MAX_BYTES )); then
    echo "错误：文件超过 64 MiB 限制。/ Error: File exceeds 64 MiB limit."
    exit 1
  fi
  ext="${RAW_PATH##*.}"
  ext="$(printf '%s' "${ext}" | tr '[:upper:]' '[:lower:]')"
  case "${ext}" in
    json|jsonl|ndjson) ;;
    *)
      echo "错误：仅支持 .json / .jsonl / .ndjson 文件。/ Error: Unsupported file type."
      exit 1
      ;;
  esac
  DEST_FILE="${OUT_DIR}/latest.${ext}"
  if [[ -L "${DEST_FILE}" ]]; then
    echo "安全拦截：目标文件为软链接，拒绝覆盖：${DEST_FILE}" >&2
    pause_if_tty
    exit 1
  fi
  if [[ -e "${DEST_FILE}" && "${RAW_PATH}" -ef "${DEST_FILE}" ]]; then
    echo "文件已在导入目录中，跳过重复复制：${DEST_FILE}"
  else
    TMP_STAGE="${OUT_DIR}/.tmp-qqmusic.$$.${ext}"
    cp -p -- "${RAW_PATH}" "${TMP_STAGE}"
    chmod 600 "${TMP_STAGE}"
    mv -f "${TMP_STAGE}" "${DEST_FILE}"
  fi
  TMP_STAGE=""
  echo "已复制到 ${OUT_DIR}/latest.${ext}"
  echo "下一步：打开奇异点「QQ 音乐」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
  pause_if_tty
fi
