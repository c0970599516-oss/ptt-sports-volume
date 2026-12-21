#!/usr/bin/env bash
# 把 docs/ 裡的兩份講稿轉成 downloads/ 裡的 PDF。講稿有改就重跑，再 commit 並 push。
set -euo pipefail
cd "$(dirname "$0")"
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
build() {  # $1=講稿檔名（不含 .md）  $2=輸出 PDF 名稱  $3=標題
  python3 tools/md2html.py "docs/$1.md" "$TMP/$2.html" "$3"
  "$CHROME" --headless=new --disable-gpu --no-first-run --user-data-dir="$TMP/profile" \
    --no-pdf-header-footer --virtual-time-budget=15000 --print-to-pdf="downloads/$2.pdf" "file://$TMP/$2.html" >/dev/null 2>&1
  echo "已產生 downloads/$2.pdf"
}
build "10分鐘報告講稿" "講稿_搭配簡報" "10 分鐘報告講稿（搭配簡報）"
build "網頁導覽講稿" "講稿_網頁導覽" "10 分鐘報告講稿（網頁導覽版）"
