"""必做查證：每個看板隨機抽 10 篇，回到文章網頁核對「發文時間」與「推噓數」。

  uv run ptt_volume/verify.py            # 需連到 PTT，請在你自己的終端機執行
  uv run ptt_volume/verify.py --n 10 --seed 2026

文章頁只解析出時間與推/噓/→ 數量寫入快取，不保存內文與推文內容。
輸出：data/processed/verify_sample.csv、docs/查證紀錄.md
判定：
  時間  ：列表時間戳（文章代碼 M.<unix>）與文章頁「時間」欄差 ≤ 60 秒 → 一致
  推噓數：把文章頁 推−噓 換成列表頁顯示規則（爆=100、X1=-10…）後與資料集比較
          相同 → 一致；差 ≤ 2 → 小差異（擷取後又有人推文）；其餘 → 不一致
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (BASE_URL, CACHE_DIR, DATA_DIR, DEFAULT_DELAY, DEFAULT_JITTER,  # noqa: E402
                    PROCESSED_DIR, ROOT, ts_to_local)
from fetcher import FetchError, PoliteFetcher  # noqa: E402
from parse import nrec_from_counts, parse_article  # noqa: E402
import json  # noqa: E402


def judge_nrec(ours: int, web: int, push: int, boo: int) -> str:
    if ours == web:
        return "一致"
    if ours == 100 and push - boo >= 100:
        return "一致"
    if abs(ours - web) <= 2:
        return "小差異"
    return "不一致"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    ap.add_argument("--jitter", type=float, default=DEFAULT_JITTER)
    args = ap.parse_args()

    plan = json.loads((DATA_DIR / "plan.json").read_text(encoding="utf-8"))
    url_name = {b["board"]: b.get("url_name", b["board"]) for b in plan["boards"]}
    posts = pd.read_csv(PROCESSED_DIR / "posts_full.csv.gz")
    live = posts[~posts["deleted"].astype(bool)]
    sample = (live.groupby("board", group_keys=False)
                  .apply(lambda g: g.sample(min(args.n, len(g)), random_state=args.seed)))
    f = PoliteFetcher(args.delay, args.jitter, "verify")
    rows = []
    print(f"抽查 {len(sample)} 篇（每板 {args.n} 篇，seed={args.seed}）")
    for _, r in sample.iterrows():
        url = f"{BASE_URL}/bbs/{url_name[r['board']]}/{r['aid']}.html"
        cache = CACHE_DIR / "articles" / r["board"] / f"{r['aid']}.json"
        row = {"board": r["board"], "aid": r["aid"], "url": url, "title": r["title"],
               "ours_time": r["datetime"], "ours_nrec": int(r["nrec"]), "index_fetched_at": None}
        try:
            a = f.fetch_parsed(url, cache, parse_article)
        except FetchError as ex:
            a = {"ok": False, "reason": str(ex)}
        if not a.get("ok"):
            row.update({"web_time": None, "time_result": "無法核對", "web_push": None, "web_boo": None,
                        "web_nrec": None, "nrec_result": "無法核對", "note": a.get("reason", "")})
        else:
            web_ts = a.get("posted_ts")
            dt_diff = abs(web_ts - int(r["ts"])) if web_ts else None
            web_nrec = nrec_from_counts(a["push"], a["boo"])
            row.update({
                "web_time": ts_to_local(web_ts).strftime("%Y-%m-%d %H:%M:%S") if web_ts else a.get("time_raw"),
                "time_diff_sec": dt_diff,
                "time_result": "一致" if dt_diff is not None and dt_diff <= 60 else "不一致",
                "web_push": a["push"], "web_boo": a["boo"], "web_arrow": a["arrow"], "web_nrec": web_nrec,
                "nrec_result": judge_nrec(int(r["nrec"]), web_nrec, a["push"], a["boo"]),
                "note": "" if web_ts else "文章頁沒有時間欄（可能是轉錄或編輯過標頭）",
            })
        rows.append(row)
        print(f"  {r['board']:<13} {r['aid']}  時間:{row['time_result']}  推噓:{row['nrec_result']}")
    s = f.summary({"sampled": len(rows)})
    out = pd.DataFrame(rows)
    out.to_csv(PROCESSED_DIR / "verify_sample.csv", index=False)
    write_report(out, s, args)


def write_report(out: pd.DataFrame, s: dict, args) -> None:
    def cnt(col, val):
        return int((out[col] == val).sum())

    lines = [
        "# 必做查證紀錄：每板抽 10 篇與網頁核對", "",
        f"- 執行時間：{datetime.now():%Y-%m-%d %H:%M}；抽樣：每板 {args.n} 篇、隨機種子 {args.seed}（可重現）",
        f"- 請求：{s['requests']} 次、耗時 {s['wall_seconds']} 秒；只解析時間與推/噓/→ 數量，不保存內文",
        "- 判定規則：時間差 ≤ 60 秒為一致；推噓數換成列表頁顯示規則後相同為一致，差 ≤ 2 為小差異（擷取後又有推文）", "",
        "## 總結", "",
        f"| 項目 | 一致 | 小差異 | 不一致 | 無法核對 |", "|---|---|---|---|---|",
        f"| 發文時間 | {cnt('time_result', '一致')} | – | {cnt('time_result', '不一致')} | {cnt('time_result', '無法核對')} |",
        f"| 推噓數 | {cnt('nrec_result', '一致')} | {cnt('nrec_result', '小差異')} | {cnt('nrec_result', '不一致')} | {cnt('nrec_result', '無法核對')} |",
        "", "## 各板", "", "| 看板 | 抽樣 | 時間一致 | 推噓一致 | 推噓小差異 | 推噓不一致 |", "|---|---|---|---|---|---|",
    ]
    for b, g in out.groupby("board"):
        lines.append(f"| {b} | {len(g)} | {(g.time_result == '一致').sum()} | {(g.nrec_result == '一致').sum()} | "
                     f"{(g.nrec_result == '小差異').sum()} | {(g.nrec_result == '不一致').sum()} |")
    lines += ["", "## 逐篇明細（可點連結人工複核）", "",
              "| 看板 | 文章 | 資料集時間 | 網頁時間 | 資料集推噓 | 網頁 推/噓 | 判定 |", "|---|---|---|---|---|---|---|"]
    for _, r in out.iterrows():
        title = str(r["title"]).replace("|", "｜")[:28]
        web_pb = f"{r['web_push']}/{r['web_boo']}" if pd.notna(r.get("web_push")) else "–"
        lines.append(f"| {r['board']} | [{title}]({r['url']}) | {r['ours_time']} | {r.get('web_time') or '–'} | "
                     f"{r['ours_nrec']} | {web_pb} | {r['time_result']}／{r['nrec_result']} |")
    bad = out[(out.time_result == "不一致") | (out.nrec_result == "不一致")]
    lines += ["", "## 不一致的處理", ""]
    lines.append("沒有不一致。" if bad.empty else
                 "以下文章需人工點開確認原因（常見：文章被修改標頭、推文被板主刪除、擷取後隔很久才核對）：\n\n"
                 + "\n".join(f"- {r['board']} {r['aid']}：{r['note'] or '待查'}" for _, r in bad.iterrows()))
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "查證紀錄.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n時間一致 {cnt('time_result', '一致')}/{len(out)}；推噓一致 {cnt('nrec_result', '一致')}、"
          f"小差異 {cnt('nrec_result', '小差異')}、不一致 {cnt('nrec_result', '不一致')}")
    print("→ data/processed/verify_sample.csv、docs/查證紀錄.md")


if __name__ == "__main__":
    main()
