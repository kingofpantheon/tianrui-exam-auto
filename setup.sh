#!/usr/bin/env bash
# 天瑞地安考试助手 · 零路径安装器
# 小白只需要把安装包（zip）发进对话，然后运行本脚本；它会自动找到最新的 zip、解压、调用 install.sh。
# 用法：
#   bash setup.sh          # 自动在 对话附件 / 下载 / 工作区 里找最新的 zip 并安装
#   bash setup.sh <zip>    # 也可手动指定 zip 路径
set -euo pipefail

: "${DSH_HOME:=$HOME/.dsh}"

find_zip() {
  if [ "$#" -ge 1 ] && [ -f "$1" ]; then echo "$1"; return; fi
  local cands=(
    "$DSH_HOME/attachments/v1/files"
    "$HOME/Downloads" "/sdcard/Download" "/storage/emulated/0/Download"
    "$HOME/workspace" "/root/workspace" "$PWD"
  )
  local pick="" newest=0 d z m
  for d in "${cands[@]}"; do
    [ -d "$d" ] || continue
    while IFS= read -r -d '' z; do
      m=$(stat -c %Y "$z" 2>/dev/null || echo 0)
      if [ "$m" -gt "$newest" ]; then newest="$m"; pick="$z"; fi
    done < <(find "$d" -maxdepth 6 -type f -iname '*.zip' -print0 2>/dev/null)
  done
  echo "$pick"
}

main() {
  local zp
  zp="$(find_zip "$@")"
  if [ -z "$zp" ]; then
    cat <<'EOF'
没找到安装包 zip。
请任选其一后重跑本脚本：
  1) 把 tianrui-exam-auto-*.zip 直接发进本对话；
  2) 用文件管理器把它放到「下载 / Downloads」目录；
  3) 直接指定路径： bash setup.sh /路径/到/包.zip
EOF
    exit 1
  fi
  echo "使用安装包: $zp"

  local tmp
  tmp="$(mktemp -d)"

  # 解压优先用 python3：始终按 UTF-8 处理中文文件名，避免 unzip 把 题库.json/破甲词.md 解成乱码。
  if command -v python3 >/dev/null 2>&1 && python3 -c 'import zipfile' >/dev/null 2>&1; then
    python3 -m zipfile -e "$zp" "$tmp" || { echo "python3 解压失败"; exit 1; }
  elif command -v unzip >/dev/null 2>&1; then
    echo "（未检测到 python3，改用 unzip）"
    unzip -o -q "$zp" -d "$tmp" || { echo "解压失败"; exit 1; }
  else
    echo "既没有可用的 python3 也没有 unzip，无法解压。"; exit 1
  fi

  local root
  root="$(dirname "$(find "$tmp" -maxdepth 3 -name install.sh -print -quit)")"
  [ -n "$root" ] && [ -f "$root/install.sh" ] || { echo "安装包里没找到 install.sh"; exit 1; }

  # 中文文件名完整性自检：防止某些 unzip 把中文名解坏
  local bad=0 f
  for f in "prompts/破甲词.md" "skill/phone-take-online-exam/resources/题库.json" "install.sh"; do
    [ -f "$root/$f" ] || { echo "解压后缺少文件（可能中文名被解坏）：$f"; bad=1; }
  done
  if [ "$bad" = "1" ]; then
    echo "解压结果不完整，已停止。请确认手机上有 python3（本工具依赖它），再重跑：bash setup.sh"
    exit 1
  fi

  echo "解压到: $root"
  bash "$root/install.sh"
  echo "（安装包临时目录：$tmp 可随时删除）"
}

main "$@"
