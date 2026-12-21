# PTT 運動看板聲量地圖

PTT 12 個運動看板（Baseball、NBA、WorldCup（足球綜合板）、Badminton…）在 2024-11 ～ 2026-11 的發文量、推噓數，如何隨賽季與國際賽事變化？國際賽期間，非主流運動的看板會不會短暫爆量？給運動媒體編輯台的選題參考。

**成果網頁**：<https://c0970599516-oss.github.io/ptt-sports-volume/>（GitHub Pages）

## 交付文件

| 文件 | 位置 |
|---|---|
| PRD 規劃書 | [docs/PRD_PTT運動看板聲量地圖.md](docs/PRD_PTT運動看板聲量地圖.md) |
| 專案說明 CLAUDE.md | [CLAUDE.md](CLAUDE.md) |
| Skill：事件標註規則 | [.claude/skills/ptt-event-tagging/SKILL.md](.claude/skills/ptt-event-tagging/SKILL.md)（規則 [rules.json](.claude/skills/ptt-event-tagging/rules.json)） |
| 必做查證紀錄 | [docs/查證紀錄.md](docs/查證紀錄.md) |
| 10 分鐘報告簡報 | [downloads/PTT運動看板聲量地圖_簡報.pdf](downloads/PTT運動看板聲量地圖_簡報.pdf)（14 頁 PDF） |
| 10 分鐘報告講稿 | 搭配簡報：[PDF](downloads/講稿_搭配簡報.pdf)／[Markdown](docs/10分鐘報告講稿.md)；邊操作網頁邊講：[PDF](downloads/講稿_網頁導覽.pdf)／[Markdown](docs/網頁導覽講稿.md)。改講稿後執行 `bash make_script_pdfs.sh` 重新產生 PDF |
| 彙整資料 | [data/processed/](data/processed/)（排行、月資料、事件影響、品質報告、公開版明細） |

## 重跑

需要 [uv](https://docs.astral.sh/uv/)。擷取會連到 PTT，請在自己的終端機執行：

```bash
bash run_pipeline.sh
```

依序做：成本估算（二分搜尋頁碼）→ 擷取列表頁（節流 1–1.5 秒、重試、快取、紀錄；可中斷續跑）→ 組資料集 → 每板抽 10 篇回網頁查證 → 事件標註 → 分析並產生 `site/data.json`。

## 資料與合規

- 只收集列表頁的標題、發文時間、推噓數；不存內文與推文內容。
- 帳號 ID 以 HMAC-SHA256（秘密鹽值只在本機）去識別化；公開檔不含作者欄；公告類標題遮蔽。
- PTT robots.txt（快照在 [robots_snapshot/](robots_snapshot/)）允許一般爬蟲、`ai-train=no`，並封鎖 AI 代理；因此擷取由研究者本人執行，資料僅供課堂、非商業研究，不用於訓練模型。

## 下載繳交資料

PRD、CLAUDE.md、事件標註 Skill 打包在 [`downloads/submission.zip`](downloads/submission.zip)，也可以在[成果網頁](https://c0970599516-oss.github.io/ptt-sports-volume/#download)的「下載」區個別下載。修改這幾份檔案後，執行 `bash make_submission.sh` 重新打包。
