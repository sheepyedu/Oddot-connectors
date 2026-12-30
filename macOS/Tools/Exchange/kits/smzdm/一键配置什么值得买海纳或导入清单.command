#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TARGET_DIR="$HOME/Documents/Oddot-Imports/smzdm"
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
echo "  Oddot · 什么值得买海纳比价 & 本地关注好价清单助手"
echo "  Oddot · SMZDM Haina Deals & Local Watchlist Helper"
echo "================================================================"
echo ""
echo "导入目录 / Import folder:"
echo "  $TARGET_DIR"
echo ""
echo "请选择模式 / Choose an option:"
echo "  [1] 导入本地个人好价清单 (JSON/CSV) 或体验示例清单"
echo "      Import local personal watchlist (JSON/CSV) or copy sample"
echo "  [2] 打开什么值得买海纳 Skills 控制台 (https://ai.zhidemai.com/skills) 获取 x-api-key"
echo "      Open SMZDM Haina Open Platform to copy your partner key"
echo ""
if ! read -r -p "请输入选项 [1/2] (默认 1): " CHOICE; then echo "已退出（无交互输入）。"; exit 0; fi
CHOICE="${CHOICE:-1}"

if [[ "$CHOICE" == "2" ]]; then
  echo ""
  echo "正在打开海纳 Skills 控制台 / Opening https://ai.zhidemai.com/skills ..."
  if [[ -t 0 && -t 1 ]] && command -v open >/dev/null 2>&1; then
    open "https://ai.zhidemai.com/skills"
  fi
  echo ""
  echo "下一步 / Next steps:"
  echo "  1. 登录海纳开放平台并申请/复制个人合作凭据（仅存在 macOS 钥匙串）。"
  echo "  2. 官方远程 MCP 端点：https://gw-openapi.zhidemai.com/ai-mcp/streamable/mcp（鉴权头 x-api-key）。"
  echo "  3. 打开奇异点「什么值得买 · 海纳比价」，粘贴 x-api-key → 勾选确认 → 点「连接并同步」。"
  echo "  3. 仅支持官方 HTTPS 白名单只读检索，价格以商城结算页为准。"
  pause_if_tty
  exit 0
fi

echo ""
echo "请将个人好价清单文件 (.json / .jsonl / .csv) 拖入此窗口后回车，"
echo "或直接回车以复制内置示例模板 (sample-smzdm.json):"
echo "(Drag a watchlist file here and press Enter, or press Enter for sample)"
if ! read -r -p "> " INPUT_PATH; then echo "已退出（无交互输入）。"; exit 0; fi
INPUT_PATH="$(clean_path "$INPUT_PATH")"

if [[ -z "$INPUT_PATH" ]]; then
  if [[ -f "$SCRIPT_DIR/sample-smzdm.json" ]]; then
    copy_if_different "$SCRIPT_DIR/sample-smzdm.json" "$TARGET_DIR/sample-smzdm.json"
    echo "已复制示例清单到: $TARGET_DIR/sample-smzdm.json"
  else
    echo "未找到示例文件，请将 JSON/CSV 放入: $TARGET_DIR"
  fi
else
  if [[ -L "$INPUT_PATH" ]]; then
    echo "安全拦截：不允许导入符号链接文件 / Symlinks are rejected for safety." >&2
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
echo "  打开奇异点「什么值得买 · 海纳比价」（已自动检测导入目录，或点「自动检测导入目录」）→ 勾选确认 → 点「连接并同步」。"

echo ""
pause_if_tty
