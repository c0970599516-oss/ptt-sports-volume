# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案性質

PTT 運動看板聲量地圖：分析 12 個 PTT 運動看板在 2024-11-01 ～ 2026-11-30 的發文量、推噓數與賽季、國際賽事的關係，給運動媒體編輯台當選題參考。課程「運動情報蒐集與大數據分析實務研究」第 9 題。

- 需求規格：`docs/PRD_PTT運動看板聲量地圖.md`
- 事件標註 Skill：`.claude/skills/ptt-event-tagging/`（`SKILL.md` 說明＋`rules.json` 唯一規則來源）
- 成果網頁：根目錄 `index.html` + `site/`（GitHub Pages 從 main 根目錄發布，`.nojekyll` 不可刪）
- GitHub：<https://github.com/c0970599516-oss/ptt-sports-volume>（公開）。**每次修改都要 commit 並 push**，網頁資料重建後也要推。
- 繳交包：`bash make_submission.sh` 把 PRD、CLAUDE.md、Skill（SKILL.md＋rules.json）打包成 `downloads/submission.zip`，網頁「下載」區提供下載。**這幾份檔案有改就要重跑，再 commit 並 push**。
- 報告講稿：`docs/10分鐘報告講稿.md`（搭配簡報）、`docs/網頁導覽講稿.md`（邊操作網頁邊講）。改了就跑 `bash make_script_pdfs.sh` 重新產生 `downloads/講稿_*.pdf`，再 commit 並 push。簡報 PDF 是 `downloads/PTT運動看板聲量地圖_簡報.pdf`。

文件、程式註解、使用者訊息皆使用繁體中文。

## 最重要的規則：Claude 不連 PTT

ptt.cc 的 robots.txt 明確 `Disallow` ClaudeBot、Claude-User、anthropic-ai（快照在 `robots_snapshot/`）。**不要用 Bash、curl、瀏覽器或 Subagent 請求 ptt.cc 的任何頁面**（robots.txt 本身除外），也不要用 `run_in_terminal` 代為啟動擷取。需要新資料時，請使用者在自己的終端機執行 `bash run_pipeline.sh`（或其中單一步驟）。Claude 負責寫程式、讀彙整後的資料、做分析與網頁。

## 環境

uv 管理（Python 3.9）：`uv add` 加套件，不要用 pip；`uv run` 執行。擷取與解析只用標準函式庫；分析用 pandas。

## 常用指令

```bash
bash run_pipeline.sh                           # 使用者執行：plan → fetch → build → verify → tag → analyze
uv run ptt_volume/build_dataset.py             # 快取 → data/processed/posts*.csv.gz、quality.json（不連網）
uv run ptt_volume/tag_events.py --audit 200    # 事件標註＋抽查樣本（不連網）
uv run ptt_volume/analyze.py                   # 分析 → site/data.json 與 CSV（不連網）
uv run tests/test_parse.py                     # 解析器離線測試
```

離線開發（不碰真實資料）：設 `PTT_DATA_DIR`、`PTT_CACHE_DIR`、`PTT_LOG_DIR`、`PTT_SITE_DATA` 指到暫存資料夾，執行 `tests/make_synthetic.py` 產生**合成**資料（會寫入 `SYNTHETIC` 標記，網頁顯示紅色警示）；擷取流程用 `tests/mock_ptt_server.py` 搭配 `PTT_BASE_URL` 測。合成資料絕不可放進 repo 的 `data/` 或 `site/data.json`。

預覽網頁：`.claude/launch.json`（在上層 course 資料夾）的 `ptt-volume-site`（埠 5090）。

## 架構

`ptt_volume/`：
1. `common.py`：看板清單（含別名、主流／非主流）、研究期間、節流預設、路徑、HMAC 去識別化。
2. `fetcher.py`：`PoliteFetcher`，四件必做事（節流、重試、快取、紀錄）都在這裡。
3. `parse.py`：列表頁與文章頁解析；只回傳聚合欄位，帳號在這裡就轉成代號。
4. `scrape.py`：`plan`（二分搜尋頁碼＋成本估算 → `data/plan.json`）、`fetch`（逐頁擷取到 `cache/index/`）。
5. `build_dataset.py`：快取 → 明細與品質報告。
6. `verify.py`：每板抽 10 篇回文章頁核對時間與推噓數 → `docs/查證紀錄.md`。
7. `tag_events.py`：讀 Skill 的 `rules.json` 標註事件與主題。
8. `analyze.py`：排行、季節性、事件影響（子問題）、安慰劑檢定、異常高峰、Trends 比較 → `site/data.json`。

網頁：`index.html`（結構）、`site/index.css`、`site/index.js`（依課程前端規範 HTML/CSS/JS 分檔）；數字全部由 JS 從 `site/data.json` 計算，不要手改 HTML 裡的數字。編輯台的解讀文字放 `site/editorial.json`。

## 規則

- 不要為了讓結論出現而調低 `analyze.py` 開頭的門檻（高峰 ×1.5、z ≥ 3、Poisson p < 0.001、事後 < ×1.25）。
- 事件關鍵字只改 `rules.json`，並在 `SKILL.md` 變更紀錄寫一行；改完要重跑標註與 Subagent 抽查。
- 隱私：`.salt`、`cache/`、`logs/`、`data/processed/posts_full.csv.gz` 不提交；公開檔不得含作者欄。不要把帳號 ID 或代號寫進網頁、文件或對話摘要。
- 查證有「不一致」時要逐篇說明原因再交付。
