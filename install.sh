#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
DSH_HOME="${DSH_HOME:-$HOME/.dsh}"
DEST="$DSH_HOME/skills/phone-take-online-exam"

mkdir -p "$DEST"
cp -a "$ROOT/skill/phone-take-online-exam/." "$DEST/"
echo "已安装 skill 到: $DEST"

if command -v python3 >/dev/null 2>&1; then
  echo "Python: $(python3 --version 2>&1)"
else
  echo "警告: 未找到 python3" >&2
fi

if command -v tesseract >/dev/null 2>&1; then
  echo "Tesseract: $(tesseract --version 2>&1 | head -n 1)"
  if tesseract --list-langs 2>/dev/null | grep -q '^chi_sim$'; then
    echo "中文 OCR: chi_sim OK"
  else
    echo "警告: 未找到 chi_sim 语言包" >&2
  fi
else
  echo "警告: 未找到 tesseract，请安装 tesseract-ocr 与 tesseract-ocr-chi-sim" >&2
fi
