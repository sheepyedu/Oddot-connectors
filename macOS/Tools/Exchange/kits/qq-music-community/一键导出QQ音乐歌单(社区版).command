#!/bin/bash
set -euo pipefail
umask 077

REPO_URL="https://github.com/jinhuang712/qq-music-cli"
OUT_DIR="${HOME}/Documents/Oddot-Imports/qq-music-community"
OUT_FILE="${OUT_DIR}/latest.json"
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
  奇异点 Oddot · QQ 音乐歌单导出助手（第三方社区版）
  Oddot · QQ Music Playlist Export Helper (Third-Party Community)
========================================================================
  [社区版免责声明 / Community Disclaimer]
  - 本助手封装社区开源项目 jinhuang712/qq-music-cli 的本地歌单导出能力，
    并非腾讯音乐官方接口。
  - 社区工具依赖非官方 Web API，平台接口调整时可能失效；如遇登录失败、
    滑块/人机验证或风控提示，本脚本将立即停止并保留你原有的本地导出文件，
    绝不尝试绕过任何平台验证机制。
  - 若你需要腾讯音乐官方 API Key 通道（听歌统计与推荐），请改用
    「QQ 音乐」官方连接器。
  - 输出目录 / Output: ~/Documents/Oddot-Imports/qq-music-community/
========================================================================

BANNER

clean_dragged_path() {
  local raw="$1"
  raw="${raw#"${raw%%[![:space:]]*}"}"
  raw="${raw%"${raw##*[![:space:]]}"}"
  raw="${raw%\'}"
  raw="${raw#\'}"
  raw="${raw%\"}"
  raw="${raw#\"}"
  raw="${raw//\\ / }"
  printf '%s' "${raw}"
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

validate_json_file() {
  local target="$1"
  if [[ ! -s "${target}" ]]; then
    return 1
  fi
  local py_bin
  py_bin="$(find_python3 || true)"
  if [[ -n "${py_bin}" ]]; then
    "${py_bin}" -I -S -B -c '
import json, sys
with open(sys.argv[1], "r", encoding="utf-8-sig") as fh:
    obj = json.load(fh)
if not isinstance(obj, (dict, list)):
    sys.exit(1)
' "${target}" >/dev/null 2>&1
    return $?
  fi
  if command -v plutil >/dev/null 2>&1; then
    plutil -convert json -o /dev/null "${target}" >/dev/null 2>&1
    return $?
  fi
  return 1
}

import_existing_playlist() {
  echo ""
  echo "请拖入本地歌单文件（支持 .json / .jsonl / .csv / .m3u8）后按回车："
  echo "Drag and drop an existing playlist file (.json/.jsonl/.csv/.m3u8) and press Enter:"
  read -r RAW_PATH || exit 0
  local src
  src="$(clean_dragged_path "${RAW_PATH}")"
  if [[ -z "${src}" ]]; then
    echo "未输入路径，已取消。/ Cancelled."
    exit 0
  fi
  if [[ -L "${src}" ]]; then
    echo "错误：为防止路径穿越，拒绝导入符号链接文件。/ Error: Symlinks are rejected."
    exit 1
  fi
  if [[ ! -f "${src}" ]]; then
    echo "错误：找不到文件 ${src} / Error: File not found."
    exit 1
  fi
  local size
  size="$(stat -f%z "${src}" 2>/dev/null || stat -c%s -- "${src}")"
  if (( size > MAX_BYTES )); then
    echo "错误：文件超过 64 MiB 安全上限。/ Error: File exceeds 64 MiB limit."
    exit 1
  fi
  local ext="${src##*.}"
  ext="$(printf '%s' "${ext}" | tr '[:upper:]' '[:lower:]')"
  case "${ext}" in
    json|jsonl|ndjson|csv|m3u|m3u8) ;;
    *)
      echo "错误：仅支持 .json / .jsonl / .ndjson / .csv / .m3u / .m3u8 文件。"
      echo "Error: Unsupported file extension .${ext}"
      exit 1
      ;;
  esac
  local dest="${OUT_DIR}/latest.${ext}"
  if [[ -L "${dest}" ]]; then
    echo "安全拦截：目标文件为软链接，拒绝覆盖：${dest}" >&2
    exit 1
  fi
  if [[ -e "${dest}" && "${src}" -ef "${dest}" ]]; then
    echo "文件已在导入目录中，跳过重复复制：${dest}"
  else
    TMP_STAGE="${OUT_DIR}/.tmp-community.$$.${ext}"
    cp -p -- "${src}" "${TMP_STAGE}"
    chmod 600 "${TMP_STAGE}"
    mv -f "${TMP_STAGE}" "${dest}"
  fi
  TMP_STAGE=""
  echo ""
  echo "已保存本地歌单快照 / Local playlist snapshot saved:"
  echo "  -> ${dest}"
  echo "下一步：打开奇异点「QQ 音乐歌单（社区版）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
  echo "Return to Oddot -> QQ Music Playlists (Community) -> select ~/Documents/Oddot-Imports/qq-music-community and click Sync."
}

export_via_cli() {
  local cli_bin="$1"
  TMP_OUT="${OUT_DIR}/.tmp-qqmusic-cli.$$.json"
  TMP_ERR="${OUT_DIR}/.tmp-qqmusic-cli.$$.err"

  echo ""
  echo "正在调用本机社区工具只读导出个人歌单 / Exporting playlists via ${cli_bin}..."
  echo "（只读导出，不播放也不修改歌单；若需要登录请先在终端按社区工具说明完成登录）"

  if ! "${cli_bin}" playlist export --format json >"${TMP_OUT}" 2>"${TMP_ERR}"; then
    echo ""
    echo "导出已停止（可能是未登录、登录失效、接口变更或触发平台验证）。"
    echo "已保留原有的本地导出文件，不会覆盖。"
    echo "Export stopped cleanly (login required, API changed, or verification triggered). Previous snapshot preserved."
    if [[ -s "${TMP_ERR}" ]]; then
      echo "--- 社区工具错误输出 / Diagnostic ---"
      head -n 12 "${TMP_ERR}"
    fi
    exit 1
  fi

  if grep -Eiq '(captcha|slider|verify|verification|forbidden|unauthorized|验证码|安全验证|人机验证|滑块|风控|未登录)' "${TMP_OUT}" "${TMP_ERR}" 2>/dev/null; then
    echo ""
    echo "检测到登录校验或平台安全验证提示，已立即停止并保留原有文件（绝不绕过验证）。"
    echo "Login or verification challenge detected. Stopped cleanly; prior file preserved."
    exit 1
  fi

  if ! validate_json_file "${TMP_OUT}"; then
    echo "导出结果为空或不是有效的 JSON，已保留原有快照。"
    echo "Export output is empty or invalid JSON; prior snapshot preserved."
    exit 1
  fi

  if [[ -L "${OUT_FILE}" ]]; then
    echo "安全拦截：目标文件为软链接，拒绝覆盖：${OUT_FILE}" >&2
    exit 1
  fi
  chmod 600 "${TMP_OUT}"
  mv -f "${TMP_OUT}" "${OUT_FILE}"
  TMP_OUT=""
  rm -f "${TMP_ERR}"
  TMP_ERR=""

  echo ""
  echo "社区版只读导出完成 / Community export completed:"
  echo "  -> ${OUT_FILE}"
  echo "下一步：打开奇异点「QQ 音乐歌单（社区版）」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
  echo "Return to Oddot -> QQ Music Playlists (Community) and click Connect and sync."
}

echo "请选择操作 / Choose an option:"
echo "  [1] 使用本机 qq-music-cli 只读导出歌单到 latest.json"
echo "  [2] 导入已有本地歌单文件（JSON / JSONL / CSV / M3U8）"
echo "  [3] 在浏览器查看社区开源项目源码与安装说明 (${REPO_URL})"
echo "  [Q] 退出 / Quit"
printf "请输入选项 [1/2/3/Q]: "
read -r choice || exit 0

case "${choice}" in
  1)
    if CLI_BIN="$(command -v qq-music-cli 2>/dev/null)"; then
      export_via_cli "${CLI_BIN}"
    else
      echo ""
      echo "未检测到 qq-music-cli。"
      echo "qq-music-cli is not installed in your PATH."
      echo "请先审阅社区开源仓库并按其官方说明自行安装：${REPO_URL}"
      echo "Please review the community repository and install manually: ${REPO_URL}"
      printf "是否现在用浏览器打开仓库页面？[y/N]: "
      read -r open_yn || exit 0
      if [[ "${open_yn}" == "y" || "${open_yn}" == "Y" ]]; then
        open "${REPO_URL}" || true
      fi
    fi
    ;;
  2)
    import_existing_playlist
    ;;
  3)
    open "${REPO_URL}" || true
    echo "已打开 ${REPO_URL}。"
    ;;
  q|Q)
    echo "已退出。/ Exited."
    ;;
  *)
    echo "无效选项。/ Invalid option."
    exit 1
    ;;
esac

echo ""
pause_if_tty
