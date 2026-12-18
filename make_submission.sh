#!/usr/bin/env bash
# 把三份繳交文件（PRD、CLAUDE.md、事件標註 Skill）打包成 downloads/submission.zip，給網頁「下載繳交資料」區使用。
# 這三份檔案任何一份有修改，都要重跑本腳本，再 commit 並 push。
set -euo pipefail
cd "$(dirname "$0")"

OUT="downloads/submission.zip"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

DIR="$TMP/PTT運動看板聲量地圖_繳交資料"
mkdir -p "$DIR/ptt-event-tagging"
cp "docs/PRD_PTT運動看板聲量地圖.md" "$DIR/"
cp "CLAUDE.md" "$DIR/"
cp ".claude/skills/ptt-event-tagging/SKILL.md" ".claude/skills/ptt-event-tagging/rules.json" "$DIR/ptt-event-tagging/"
cat > "$DIR/說明.txt" <<'EOF'
PTT 運動看板聲量地圖：繳交資料
- PRD_PTT運動看板聲量地圖.md：需求規格（PRD）
- CLAUDE.md：給 Claude Code 的專案說明
- ptt-event-tagging/：事件標註 Skill（SKILL.md 是說明，rules.json 是唯一的規則來源）
  放在專案的 .claude/skills/ptt-event-tagging/ 底下，Claude Code 才會載入。
成果網頁：https://c0970599516-oss.github.io/ptt-sports-volume/
原始碼：https://github.com/c0970599516-oss/ptt-sports-volume
EOF

mkdir -p downloads
rm -f "$OUT"
# 用 Python 打包：中文檔名會標成 UTF-8（Windows 解壓才不會亂碼）；固定時間戳與順序，內容不變時 zip 也不變
python3 - "$TMP" "$OUT" <<'PY'
import sys, zipfile
from pathlib import Path
src, out = Path(sys.argv[1]), sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        info = zipfile.ZipInfo(str(f.relative_to(src)), date_time=(2026, 12, 18, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        z.writestr(info, f.read_bytes())
for i in zipfile.ZipFile(out).infolist():
    print(f"  {i.file_size:>7,}  {i.filename}")
PY
echo "已產生 $OUT（$(du -h "$OUT" | cut -f1)）"
