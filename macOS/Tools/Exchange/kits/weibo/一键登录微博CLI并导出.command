#!/bin/bash
set -euo pipefail
umask 077

OUT_DIR="${HOME}/Documents/Oddot-Imports/weibo"
OUT_FILE="${OUT_DIR}/latest.json"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_FILE="${SCRIPT_DIR}/sample-weibo.json"
OFFICIAL_URL="https://open.weibo.com/cli"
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
  奇异点 Oddot · 微博官方 weibo-cli 一键只读导出助手
  Oddot · Official Weibo CLI Read-Only Export Helper
========================================================================
  通道来源 / Source : 微博开放平台官方 weibo-cli (https://open.weibo.com/cli)
  权限范围 / Scope  : 严格只读（时间线 / 热搜 / 搜索），绝不发博、转发、评论或点赞
  输出目录 / Output : ~/Documents/Oddot-Imports/weibo/latest.json
========================================================================

BANNER

find_weibo_cli() {
  if command -v weibo-cli >/dev/null 2>&1; then
    command -v weibo-cli
    return 0
  fi
  if command -v weibo >/dev/null 2>&1; then
    command -v weibo
    return 0
  fi
  return 1
}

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

copy_sample_file() {
  if [[ ! -f "${SAMPLE_FILE}" || -L "${SAMPLE_FILE}" ]]; then
    echo "未找到示例文件 sample-weibo.json。" >&2
    return 1
  fi
  local dest="${OUT_DIR}/sample-weibo.json"
  if [[ -L "${dest}" ]]; then
    echo "安全拦截：目标文件为软链接，拒绝覆盖：${dest}" >&2
    exit 1
  fi
  if [[ -e "${dest}" && "${SAMPLE_FILE}" -ef "${dest}" ]]; then
    echo "示例文件已在导入目录中：${dest}"
  else
    TMP_STAGE="${OUT_DIR}/.tmp-sample.$$.json"
    cp -p -- "${SAMPLE_FILE}" "${TMP_STAGE}"
    chmod 600 "${TMP_STAGE}"
    mv -f "${TMP_STAGE}" "${dest}"
    TMP_STAGE=""
    echo "已复制示例文件到：${dest}"
  fi
  echo "下一步：打开奇异点「微博」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
}

import_existing_file() {
  echo ""
  echo "请将已导出的微博 JSON / JSONL 文件拖入此窗口后按回车："
  echo "Drag and drop an exported Weibo JSON/JSONL file here and press Enter:"
  read -r RAW_PATH || exit 0
  local src
  src="$(clean_dragged_path "${RAW_PATH}")"
  if [[ -z "${src}" ]]; then
    echo "未输入文件路径，已取消。/ No file provided. Cancelled."
    exit 0
  fi
  if [[ -L "${src}" ]]; then
    echo "错误：为保障安全，不支持导入符号链接文件。/ Error: Symlinks are rejected."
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
    json|jsonl|ndjson) ;;
    *)
      echo "错误：仅支持 .json / .jsonl / .ndjson 文件。/ Error: Unsupported extension."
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
    TMP_STAGE="${OUT_DIR}/.tmp-import.$$.${ext}"
    cp -p -- "${src}" "${TMP_STAGE}"
    chmod 600 "${TMP_STAGE}"
    mv -f "${TMP_STAGE}" "${dest}"
  fi
  TMP_STAGE=""
  echo ""
  echo "已完成导入 / Imported successfully:"
  echo "  -> ${dest}"
  echo "下一步：打开奇异点「微博」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
  echo "Return to Oddot -> Weibo connector -> select ~/Documents/Oddot-Imports/weibo and click Sync."
}

run_official_cli_export() {
  local cli_bin="$1"
  echo "检测到官方 CLI / Found CLI: ${cli_bin}"
  echo ""
  echo "请选择只读操作 / Choose a read-only action:"
  echo "  [1] 登录官方 weibo-cli 并导出关注时间线 (home_timeline -> latest.json)"
  echo "  [2] 导出微博实时热搜 (hot -> latest.json)"
  echo "  [3] 按关键词只读搜索并导出 (search -> latest.json)"
  echo "  [4] 导入已有本地微博 JSON/JSONL 文件"
  echo "  [5] 复制内置示例文件 (sample-weibo.json) 立即体验离线同步"
  echo "  [Q] 退出 / Quit"
  printf "请输入选项 [1/2/3/4/5/Q]: "
  read -r choice || exit 0

  case "${choice}" in
    1|2|3) ;;
    4)
      import_existing_file
      return 0
      ;;
    5)
      copy_sample_file
      return 0
      ;;
    q|Q)
      echo "已退出。/ Exited."
      exit 0
      ;;
    *)
      echo "无效选项。/ Invalid choice."
      exit 1
      ;;
  esac

  TMP_OUT="${OUT_DIR}/.tmp-weibo.$$.json"
  TMP_ERR="${OUT_DIR}/.tmp-weibo.$$.err"

  if [[ "${choice}" == "1" ]]; then
    echo ""
    echo "提示：若尚未登录，请先按官方 weibo-cli 提示完成扫码/OAuth 登录。"
    echo "Tip: If not logged in yet, complete the official weibo-cli login prompt first."
    if ! "${cli_bin}" timeline --format json >"${TMP_OUT}" 2>"${TMP_ERR}"; then
      echo ""
      echo "导出未完成（可能是未登录、令牌失效或触发平台安全验证）。已保留原有本地快照。"
      echo "Export stopped (login required, token expired, or verification triggered). Previous cache preserved."
      echo "请先手动运行官方登录命令后重试，绝不绕过任何平台验证："
      echo "  ${cli_bin} login"
      if [[ -s "${TMP_ERR}" ]]; then
        echo "--- CLI 输出摘要 / CLI diagnostic ---"
        head -n 12 "${TMP_ERR}"
      fi
      exit 1
    fi
  elif [[ "${choice}" == "2" ]]; then
    if ! "${cli_bin}" hot --format json >"${TMP_OUT}" 2>"${TMP_ERR}"; then
      echo ""
      echo "热搜导出失败（如遇平台验证或频控，已停止并保留旧快照）。"
      echo "Hot-topic export failed. Previous snapshot preserved."
      if [[ -s "${TMP_ERR}" ]]; then
        head -n 12 "${TMP_ERR}"
      fi
      exit 1
    fi
  elif [[ "${choice}" == "3" ]]; then
    printf "请输入只读检索关键词 / Enter search keyword: "
    read -r kw || exit 0
    if [[ -z "${kw}" ]]; then
      echo "关键词为空，已取消。/ Empty keyword. Cancelled."
      exit 1
    fi
    if ! "${cli_bin}" search "${kw}" --format json >"${TMP_OUT}" 2>"${TMP_ERR}"; then
      echo ""
      echo "搜索导出失败（如遇认证失效或平台验证，已停止并保留旧快照）。"
      echo "Search export failed. Previous snapshot preserved."
      if [[ -s "${TMP_ERR}" ]]; then
        head -n 12 "${TMP_ERR}"
      fi
      exit 1
    fi
  fi

  if grep -Eiq '(captcha|slider|verify|verification|验证码|安全验证|人机验证|滑块|风控)' "${TMP_OUT}" "${TMP_ERR}" 2>/dev/null; then
    echo "检测到平台安全验证提示，已立即中止并保留旧快照。"
    echo "Platform verification challenge detected. Stopped cleanly; prior snapshot preserved."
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
  echo "导出成功 / Export completed:"
  echo "  -> ${OUT_FILE}"
  echo "下一步：打开奇异点「微博」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"
  echo "Return to Oddot -> Weibo connector and click Connect and sync."
}

if CLI_BIN="$(find_weibo_cli)"; then
  run_official_cli_export "${CLI_BIN}"
else
  echo "未在当前终端 PATH 中检测到官方 weibo-cli。"
  echo "Official weibo-cli was not found in your PATH."
  echo ""
  echo "请选择操作 / Choose an option:"
  echo "  [O] 在浏览器打开微博官方 CLI 下载与安装指引 (${OFFICIAL_URL})"
  echo "  [I] 已有微博导出的 JSON/JSONL 文件，立即导入到 Oddot 目录"
  echo "  [S] 复制内置示例文件 (sample-weibo.json) 立即体验离线同步"
  echo "  [Q] 退出 / Quit"
  printf "请输入选项 [O/I/S/Q]: "
  read -r action || exit 0
  case "${action}" in
    o|O)
      open "${OFFICIAL_URL}" || true
      echo "已打开 ${OFFICIAL_URL}，安装并登录 weibo-cli 后再次双击本脚本即可一键导出。"
      echo "Opened ${OFFICIAL_URL}. Re-run this script after installing weibo-cli."
      ;;
    i|I)
      import_existing_file
      ;;
    s|S)
      copy_sample_file
      ;;
    *)
      echo "已退出。/ Exited."
      ;;
  esac
fi

echo ""
pause_if_tty
