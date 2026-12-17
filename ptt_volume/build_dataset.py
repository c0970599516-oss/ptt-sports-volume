"""把快取中的列表頁組成文章明細表，並做資料品質檢查。

  uv run ptt_volume/build_dataset.py

輸出（data/processed/）：
  posts_full.csv.gz   含作者代號（HMAC 去識別化），只留本機、不提交
  posts.csv.gz        公開版：不含作者欄、不含刪文
  quality.json        各板篇數、刪文比例、日期欄與時間戳不一致數、時間戳逆序數
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CACHE_DIR, DATA_DIR, PROCESSED_DIR, TZ_TAIPEI, to_ts  # noqa: E402


def load_board(bp: dict) -> pd.DataFrame:
    rows, missing = [], 0
    for p in range(bp["fetch_from"], bp["fetch_to"] + 1):
        path = CACHE_DIR / "index" / bp["url_name"] / f"{p:06d}.json"
        if not path.exists():
            missing += 1
            continue
        page = json.loads(path.read_text(encoding="utf-8"))
        for i, e in enumerate(page.get("entries", [])):
            e = dict(e)
            e.update({"page": p, "pos": i, "fetched_at": page.get("_fetched_at")})
            rows.append(e)
    df = pd.DataFrame(rows)
    df.attrs["missing_pages"] = missing
    return df


def main():
    plan = json.loads((DATA_DIR / "plan.json").read_text(encoding="utf-8"))
    start_ts, end_ts = to_ts(plan["start"]), to_ts(plan["end"], end_of_day=True)
    frames, quality = [], {"start": plan["start"], "end": plan["end"], "boards": {}}
    for bp in plan["boards"]:
        if not bp.get("available"):
            continue
        df = load_board(bp)
        missing = df.attrs.get("missing_pages", 0)
        if df.empty:
            print(f"{bp['board']}: 快取中沒有資料，略過（先跑 scrape.py fetch）")
            continue
        df = df.sort_values(["page", "pos"]).reset_index(drop=True)
        # 刪文沒有時間戳：用同頁前一篇（再不行用後一篇）的時間代替，只用來計數。
        df["ts"] = df["ts"].ffill().bfill()
        df = df.dropna(subset=["ts"])
        df["ts"] = df["ts"].astype("int64")
        dup = int(df["aid"].dropna().duplicated().sum())
        df = df[~(df["aid"].notna() & df["aid"].duplicated())]
        n_all = len(df)
        df = df[(df["ts"] >= start_ts) & (df["ts"] <= end_ts)].copy()
        df.insert(0, "board", bp["board"])
        dt = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert(TZ_TAIPEI)
        df["datetime"] = dt.dt.strftime("%Y-%m-%d %H:%M:%S")
        df["date"] = dt.dt.strftime("%Y-%m-%d")
        # 一致性檢查：列表頁的 M/DD 應等於時間戳換算的台北日期
        live = df[~df["deleted"]]
        mmdd_from_ts = pd.to_datetime(live["ts"], unit="s", utc=True).dt.tz_convert(TZ_TAIPEI)
        mmdd_from_ts = mmdd_from_ts.dt.month.astype(str) + "/" + mmdd_from_ts.dt.day.map("{:02d}".format)
        mmdd_bad = int((live["mmdd"].str.strip() != mmdd_from_ts).sum())
        live_ts = live["ts"].values
        inversions = int(sum(1 for a, b in zip(live_ts, live_ts[1:]) if b < a - 3600))
        quality["boards"][bp["board"]] = {
            "pages": bp["pages"], "missing_pages": missing,
            "rows_in_pages": n_all, "posts_in_range": int(len(df)),
            "deleted": int(df["deleted"].sum()),
            "deleted_ratio": round(float(df["deleted"].mean()), 4) if len(df) else None,
            "duplicate_aid_dropped": dup,
            "mmdd_mismatch": mmdd_bad,
            "ts_inversions_over_1h": inversions,
            "first_post": df["datetime"].min(), "last_post": df["datetime"].max(),
        }
        frames.append(df)
        q = quality["boards"][bp["board"]]
        print(f"{bp['board']:<13} {q['posts_in_range']:>8,} 篇（刪文 {q['deleted']:,}）"
              f"  日期欄不一致 {mmdd_bad}  逆序 {inversions}  缺頁 {q['missing_pages']}")
    posts = pd.concat(frames, ignore_index=True)
    cols = ["board", "aid", "ts", "datetime", "date", "title", "category", "is_reply",
            "nrec", "nrec_raw", "deleted", "author", "page"]
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    posts[cols].to_csv(PROCESSED_DIR / "posts_full.csv.gz", index=False)
    public = posts[~posts["deleted"]][[c for c in cols if c not in ("author", "deleted")]]
    public.to_csv(PROCESSED_DIR / "posts.csv.gz", index=False)
    quality["total_posts"] = int(len(posts))
    quality["synthetic"] = (DATA_DIR / "SYNTHETIC").exists()  # 只有離線測試資料會有這個標記
    (PROCESSED_DIR / "quality.json").write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n共 {len(posts):,} 篇 → data/processed/posts_full.csv.gz（本機）、posts.csv.gz（公開版）、quality.json")


if __name__ == "__main__":
    main()
