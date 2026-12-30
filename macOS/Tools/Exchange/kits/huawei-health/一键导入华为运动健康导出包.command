#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET_DIR="$HOME/Documents/Oddot-Imports/huawei-health"
pause_if_tty() {
  if [[ -t 0 ]]; then
    read -r -p "按回车键关闭窗口 / Press Enter to close..." _ || true
  fi
}

if [[ -L "$HOME/Documents" || -L "$HOME/Documents/Oddot-Imports" || -L "$TARGET_DIR" ]]; then
  echo "安全拦截：导入目录或其上级路径为软链接（symlink），已中止。" >&2
  pause_if_tty
  exit 1
fi
mkdir -p "$TARGET_DIR"
chmod 700 "$TARGET_DIR"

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

copy_if_different() {
  local src="$1"
  local dest="$2"
  if [[ -L "$src" ]]; then
    echo "安全拦截：不允许导入符号链接 / Symlinks are rejected: $src" >&2
    pause_if_tty
    exit 1
  fi
  if [[ -L "$dest" ]]; then
    echo "安全拦截：目标文件为软链接，拒绝覆盖 / Refusing symlink destination: $dest" >&2
    pause_if_tty
    exit 1
  fi
  if [[ -e "$dest" && "$src" -ef "$dest" ]]; then
    echo "文件已在目标目录中，无需重复复制 / File already in target folder: $dest"
    return 0
  fi
  local tmp="${dest}.tmp.$$"
  cp -p -- "$src" "$tmp"
  chmod 600 "$tmp"
  mv -f "$tmp" "$dest"
}

echo "================================================================"
echo "  Oddot · 华为运动健康本地隐私导出包导入助手"
echo "  Oddot · Huawei Health Local Privacy Export Helper"
echo "================================================================"
echo ""
echo "说明 / Notice:"
echo "  - 100% 本地离线解析，无需合作伙伴审核，数据绝不上传第三方健康云。"
echo "  - 自动按 (本地日期, 设备) 去重防双计，保留原始本地时区。"
echo "  - 非医疗诊断声明：所有指标仅供个人健康趋势整理，不构成医疗建议。"
echo ""
echo "导入目录 / Import folder:"
echo "  $TARGET_DIR"
echo ""
echo "请将华为运动健康导出的 .zip / .json / .csv 文件拖入此窗口后回车，"
echo "或直接回车以复制内置示例档案 (sample-huawei-health.json):"
echo "(Drag your Huawei Health export file here, or press Enter for sample)"
if ! read -r -p "> " INPUT_PATH; then echo "已退出（无交互输入）。"; exit 0; fi
INPUT_PATH="$(clean_path "$INPUT_PATH")"

if [[ -z "$INPUT_PATH" ]]; then
  if [[ -f "$SCRIPT_DIR/sample-huawei-health.json" ]]; then
    copy_if_different "$SCRIPT_DIR/sample-huawei-health.json" "$TARGET_DIR/sample-huawei-health.json"
    echo "已复制示例健康档案到: $TARGET_DIR/sample-huawei-health.json"
  else
    echo "未找到示例文件，请手动将导出包放入: $TARGET_DIR"
  fi
else
  if [[ -L "$INPUT_PATH" ]]; then
    echo "安全拦截：不允许导入符号链接 / Symlinks are rejected for safety." >&2
    exit 1
  fi
  if [[ ! -f "$INPUT_PATH" ]]; then
    echo "文件不存在 / File not found: $INPUT_PATH" >&2
    exit 1
  fi
  copy_if_different "$INPUT_PATH" "$TARGET_DIR/$(basename "$INPUT_PATH")"
  echo "已就绪 / Ready at: $TARGET_DIR/$(basename "$INPUT_PATH")"
fi

if [[ -t 0 && -t 1 ]] && command -v pbcopy >/dev/null 2>&1; then
  printf '%s' "$TARGET_DIR" | pbcopy
  echo ""
  echo "已将导入目录路径复制到剪贴板 / Folder path copied to clipboard:"
  echo "  $TARGET_DIR"
fi

if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
  open "$TARGET_DIR"
fi

echo ""
echo "下一步 / Next step:"
echo "  打开奇异点「华为运动健康」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"

echo ""
pause_if_tty
