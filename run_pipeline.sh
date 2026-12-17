#!/usr/bin/env bash
# 一鍵擷取＋分析。請在「你自己的終端機」執行（PTT robots.txt 封鎖 AI 代理，不能由 Claude 代跑）。
#   bash run_pipeline.sh            # 全部
#   DELAY=1.5 bash run_pipeline.sh  # 想更慢、更客氣
# 可隨時 Ctrl-C；重跑會從快取接續，不會重抓已完成的頁面。
set -euo pipefail
cd "$(dirname "$0")"
DELAY="${DELAY:-1.0}"

echo "== 1/6 成本估算（W06）：二分搜尋研究期間頁碼 =="
if [ ! -f data/plan.json ]; then
  uv run ptt_volume/scrape.py plan --delay "$DELAY"
else
  echo "已有 data/plan.json，略過（要重估請先刪除它）"
fi

echo "== 2/6 擷取列表頁（節流、重試、快取、紀錄）=="
uv run ptt_volume/scrape.py fetch --delay "$DELAY"

echo "== 3/6 組資料集與品質檢查 =="
uv run ptt_volume/build_dataset.py

echo "== 4/6 必做查證：每板抽 10 篇回網頁核對 =="
uv run ptt_volume/verify.py --delay "$DELAY"

echo "== 5/6 事件標註（規則在 .claude/skills/ptt-event-tagging/rules.json）=="
uv run ptt_volume/tag_events.py --audit 200

echo "== 6/6 分析並產生網頁資料 site/data.json =="
uv run ptt_volume/analyze.py

echo
echo "完成。回到 Claude Code 說「資料跑完了」，接下來的 Subagent 抽查、情報摘要與 GitHub 更新由 Claude 處理。"
