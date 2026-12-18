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
                    LOG_DIR, PROCESSED_DIR, ROOT, ts_to_local)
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
    ap.add_argument("--offline", action="store_true", help="只讀快取、絕不連網（重產報告用）")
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
            if args.offline:
                a = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {"ok": False, "reason": "離線模式且無快取"}
            else:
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
                # 文章頁沒有「時間」欄（例如 NBA 板自動產生的 [BOX ] 戰報）→ 無從比對，不算不一致
                "time_result": "無法核對" if dt_diff is None else ("一致" if dt_diff <= 60 else "不一致"),
                "web_push": a["push"], "web_boo": a["boo"], "web_arrow": a["arrow"], "web_nrec": web_nrec,
                "nrec_result": judge_nrec(int(r["nrec"]), web_nrec, a["push"], a["boo"]),
                "note": "" if web_ts else "文章頁沒有時間欄（自動產生的戰報或編輯過標頭）",
            })
        rows.append(row)
        print(f"  {r['board']:<13} {r['aid']}  時間:{row['time_result']}  推噓:{row['nrec_result']}")
    s = f.summary({"sampled": len(rows), "offline": args.offline})
    # 報告寫「累計」連網核對統計：快取裡的文章頁來自先前真正連網的核對（例如主擷取後再補抓新看板）
    runs = [json.loads(x) for x in (LOG_DIR / "runs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    net = [r for r in runs if r.get("run") == "verify" and r.get("requests")]
    if net:
        s = dict(s, requests=sum(r["requests"] for r in net),
                 wall_seconds=round(sum(r.get("wall_seconds") or 0 for r in net), 1),
                 passes=len(net), finished_at=net[-1].get("finished_at"))
    out = pd.DataFrame(rows)
    out.to_csv(PROCESSED_DIR / "verify_sample.csv", index=False)
    write_report(out, s, args)


def write_report(out: pd.DataFrame, s: dict, args) -> None:
    def cnt(col, val):
        return int((out[col] == val).sum())

    lines = [
        "# 必做查證紀錄：每板抽 10 篇與網頁核對", "",
        f"- 核對時間：{s.get('finished_at', f'{datetime.now():%Y-%m-%dT%H:%M}')[:16].replace('T', ' ')}；抽樣：每板 {args.n} 篇、隨機種子 {args.seed}（可重現）",
        f"- 請求：累計 {s['requests']} 次、耗時 {s['wall_seconds']} 秒" + (f"（分 {s['passes']} 次執行，之後的執行只對新抽到的文章連網）" if s.get('passes', 1) > 1 else "") + "；只解析時間與推/噓/→ 數量，不保存內文",
        "- 判定規則：時間差 ≤ 60 秒為一致；推噓數換成列表頁顯示規則後相同為一致，差 ≤ 2 為小差異（原因見文末「差異逐篇說明」）", "",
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
    odd = out[(out.time_result != "一致") | (out.nrec_result != "一致")]
    lines += ["", "## 差異清單", ""]
    lines.append("全部一致。" if odd.empty else "\n".join(
        f"- {r['board']} [{str(r['title']).replace('|', '｜')[:28]}]({r['url']})：時間 {r['time_result']}、推噓 {r['nrec_result']}"
        f"（資料集 {r['ours_nrec']}，網頁 推 {r['web_push']}／噓 {r['web_boo']}）{('；' + r['note']) if isinstance(r['note'], str) and r['note'] else ''}"
        for _, r in odd.iterrows()))
    notes = ROOT / "docs" / "查證差異說明.md"
    if notes.exists():  # 人工逐篇說明（重產報告時不會被覆蓋）
        lines += ["", notes.read_text(encoding="utf-8").strip()]
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "查證紀錄.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n時間一致 {cnt('time_result', '一致')}/{len(out)}；推噓一致 {cnt('nrec_result', '一致')}、"
          f"小差異 {cnt('nrec_result', '小差異')}、不一致 {cnt('nrec_result', '不一致')}")
    print("→ data/processed/verify_sample.csv、docs/查證紀錄.md")


if __name__ == "__main__":
    main()
