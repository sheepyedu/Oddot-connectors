#!/bin/bash
set -euo pipefail

# Oddot Keep Fitness Kit Helper (GPS-Stripped GPX & Workout Summaries)
DOCS_DIR="${HOME}/Documents"
IMPORTS_ROOT="${HOME}/Documents/Oddot-Imports"
IMPORT_DIR="${HOME}/Documents/Oddot-Imports/keep-fitness"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SAMPLE_GPX="${SCRIPT_DIR}/sample-keep-fitness.gpx"
SAMPLE_JSON="${SCRIPT_DIR}/sample-keep-fitness.json"

if [[ -L "$HOME/Documents/Oddot-Imports" || -L "${IMPORT_DIR}" ]]; then
  echo "安全拦截：禁止向符号链接目录写入 / Refusing symlinked directory." >&2
  exit 1
fi
for p in "${DOCS_DIR}" "${IMPORTS_ROOT}" "${IMPORT_DIR}"; do
  if [[ -L "${p}" ]]; then
    echo "安全拦截：禁止向符号链接目录写入 / Refusing symlinked directory: ${p}" >&2
    exit 1
  fi
done

mkdir -p "${IMPORTS_ROOT}" "${IMPORT_DIR}"

for p in "${IMPORTS_ROOT}" "${IMPORT_DIR}"; do
  if [[ -L "${p}" ]]; then
    echo "安全拦截：禁止向符号链接目录写入 / Refusing symlinked directory: ${p}" >&2
    exit 1
  fi
done
chmod 700 "${IMPORT_DIR}"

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

json_escape() {
  local s="${1:-}"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  s="${s//$'\r'/}"
  s="${s//$'\n'/\\n}"
  s="${s//$'\t'/\\t}"
  printf '%s' "$s"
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

safe_copy_file() {
  local src="$1"
  local dst="$2"
  if [[ -L "${src}" ]]; then
    echo "安全拦截：禁止导入符号链接 / Symlinks are rejected for safety: ${src}" >&2
    exit 1
  fi
  if [[ ! -f "${src}" ]]; then
    echo "文件不存在 / File not found: ${src}" >&2
    exit 1
  fi
  if [[ -L "${dst}" ]]; then
    echo "安全拦截：目标文件为符号链接，已拒绝覆盖 / Refusing symlink destination: ${dst}" >&2
    exit 1
  fi
  if [[ -e "${dst}" && "${src}" -ef "${dst}" ]]; then
    echo "源与目标为同一文件，已跳过复制 / Source and destination are identical, skipped: ${dst}"
    return 0
  fi
  cp -f -- "${src}" "${dst}"
  echo "已安全复制到 / Copied safely to: ${dst}"
}

cat <<'BANNER'
======================================================================
  Oddot 奇异点 · Keep 运动（去坐标 GPX 与摘要离线导入助手）
  Keep Fitness GPS-Stripped GPX & Workout Summary Helper
======================================================================
  隐私与准确度承诺 / Privacy & Accuracy Guarantees:
  - 100% 本地离线解析标准 GPX 1.0/1.1 与运动摘要 CSV/JSON/JSONL。
  - 全部 GPS 经纬度与起终点轨迹点在内存计算距离后即刻彻底剥离，
    绝不保存原始坐标，严密保护您的家庭与办公住址隐私。
  - 按 (本地日期, 时长秒数, 运动类型) 严格去重；缺少距离的摘要
    保持「未记录」，绝不估算或虚构里程。
  - 非医疗诊断声明：所有数据仅供个人训练复盘。
======================================================================
BANNER

echo ""
echo "导入目录 / Import folder: ${IMPORT_DIR}"
echo ""
echo "请选择操作 / Choose an action:"
echo "  [1] 拖入 Keep 导出的 .gpx / .csv / .json / .jsonl 文件或目录"
echo "      Copy local .gpx / .csv / .json / .jsonl workout file into import folder"
echo "  [2] 复制内置示例 GPX 与摘要 (sample-keep-fitness.gpx + .json)"
echo "      Copy sample GPX & workout summary into import folder"
echo "  [0] 仅打开导入目录 / Exit and open import folder"
echo ""
if ! read -r -p "请输入选项 [0-2] (默认 1): " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
CHOICE="${CHOICE:-1}"

case "${CHOICE}" in
  1)
    echo ""
    read -r -p "请拖入本地运动文件 (.gpx/.csv/.json/.jsonl) 后回车 / Drag workout file here: " RAW_PATH || RAW_PATH=""
    SRC_PATH="$(clean_path "${RAW_PATH}")"
    if [[ -z "${SRC_PATH}" ]]; then
      echo "未选择文件，已跳过 / No file provided, skipped."
      exit 0
    fi
    if [[ -L "${SRC_PATH}" ]]; then
      echo "安全拦截：禁止导入符号链接 / Symlinks are rejected for safety." >&2
      exit 1
    fi
    if [[ -f "${SRC_PATH}" ]]; then
      DST_PATH="${IMPORT_DIR}/$(basename -- "${SRC_PATH}")"
      safe_copy_file "${SRC_PATH}" "${DST_PATH}"
    elif [[ -d "${SRC_PATH}" ]]; then
      COUNT=0
      while IFS= read -r -d '' f; do
        if [[ -L "${f}" ]]; then
          continue
        fi
        dst="${IMPORT_DIR}/$(basename -- "${f}")"
        if [[ -L "${dst}" ]]; then
          echo "安全拦截：目标文件为符号链接，已拒绝覆盖 / Refusing symlink destination: ${dst}" >&2
          exit 1
        fi
        if [[ -e "${dst}" && "${f}" -ef "${dst}" ]]; then
          continue
        fi
        cp -f -- "${f}" "${dst}"
        COUNT=$((COUNT + 1))
      done < <(find "${SRC_PATH}" -maxdepth 2 -type f \( -iname '*.gpx' -o -iname '*.csv' -o -iname '*.json' -o -iname '*.jsonl' \) -print0)
      echo "已安全复制 ${COUNT} 个运动文件到 / Copied ${COUNT} workout files to: ${IMPORT_DIR}"
    else
      echo "路径不存在 / Path not found: ${SRC_PATH}" >&2
      exit 1
    fi
    ;;
  2)
    COPIED=0
    if [[ -f "${SAMPLE_GPX}" ]]; then
      safe_copy_file "${SAMPLE_GPX}" "${IMPORT_DIR}/sample-keep-fitness.gpx"
      COPIED=$((COPIED + 1))
    fi
    if [[ -f "${SAMPLE_JSON}" ]]; then
      safe_copy_file "${SAMPLE_JSON}" "${IMPORT_DIR}/sample-keep-fitness.json"
      COPIED=$((COPIED + 1))
    fi
    if [[ "${COPIED}" -eq 0 ]]; then
      echo "未找到示例文件 / Sample files not found." >&2
      exit 1
    fi
    echo "已复制 ${COPIED} 个示例运动文件到 / Copied ${COPIED} sample files to: ${IMPORT_DIR}"
    ;;
  0)
    echo "已退出 / Done."
    ;;
  *)
    echo "无效选项 / Invalid choice: ${CHOICE}" >&2
    exit 1
    ;;
esac

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "${IMPORT_DIR}" | pbcopy || true
  echo "导入目录路径已复制到剪贴板 / Folder path copied to clipboard."
fi

echo ""
echo "下一步 / Next step:"
echo "  在奇异点 (Oddot) 打开「Keep 运动（去坐标 GPX 与摘要）」，选择："
echo "  ${IMPORT_DIR}"
echo "  点击「连接并同步」即可自动去坐标并生成运动索引。"

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "${IMPORT_DIR}" || true
fi

pause_if_tty
