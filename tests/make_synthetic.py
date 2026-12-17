"""產生「合成」測試資料（只用於離線開發與測試，不是 PTT 真實數據，不可發布）。

  PTT_DATA_DIR=... PTT_CACHE_DIR=... python3 tests/make_synthetic.py
"""
import json, math, os, random, sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ptt_volume"))
from common import BOARDS, CACHE_DIR, DATA_DIR, TZ_TAIPEI, pseudonymize  # noqa

random.seed(1)
BASE = {"Baseball": 260, "MLB": 45, "NBA": 300, "basketballTW": 40, "WorldCup": 25, "Badminton": 8,
        "Tennis": 6, "Volleyball": 4, "TableTennis": 3, "Golf": 2, "NFL": 3, "Olympics_ISG": 1}
SEASON = {"Baseball": range(3, 11), "MLB": range(3, 11), "NBA": [10, 11, 12, 1, 2, 3, 4, 5, 6],
          "basketballTW": [10, 11, 12, 1, 2, 3, 4, 5, 6], "WorldCup": [8, 9, 10, 11, 12, 1, 2, 3, 4, 5], "NFL": [9, 10, 11, 12, 1, 2]}
BUMPS = [("Baseball", "2024-11-12", "2024-11-25", 3.0, "12強 中華隊"), ("Baseball", "2026-03-05", "2026-03-17", 2.5, "WBC 經典賽"),
         ("Badminton", "2026-09-19", "2026-10-04", 3.5, "亞運 中華隊"), ("Volleyball", "2025-08-22", "2025-09-10", 2.5, "女排 世錦賽"),
         ("Olympics_ISG", "2026-02-06", "2026-02-22", 8, "冬奧"), ("WorldCup", "2026-06-11", "2026-07-19", 3, "世界盃"),
         ("Tennis", "2025-06-30", "2025-07-13", 2, "溫網"), ("NBA", "2025-02-02", "2025-02-06", 2.5, "交易 Luka"),
         ("TableTennis", "2026-09-19", "2026-10-04", 3, "亞運"), ("Golf", "2025-04-10", "2025-04-13", 3, "名人賽")]
start, end = datetime(2024, 10, 20), datetime(2026, 12, 10)
plan = {"start": "2024-11-01", "end": "2026-11-30", "boards": []}
for b in BOARDS:
    name = b["board"]; entries = []
    day = start
    while day <= end:
        lam = BASE[name] * (1.0 if name not in SEASON or day.month in SEASON[name] else 0.45)
        lam *= 1 + 0.15 * math.sin(day.toordinal() / 3.5)
        kw = "閒聊"
        for bb, s, e, f, k in BUMPS:
            if bb == name and s <= day.strftime("%Y-%m-%d") <= e:
                lam *= f; kw = k
        n = max(0, int(random.gauss(lam, math.sqrt(lam) + 0.5)))
        for i in range(n):
            ts = int((day.replace(tzinfo=TZ_TAIPEI) + timedelta(seconds=random.randint(0, 86399))).timestamp())
            dt = datetime.fromtimestamp(ts, TZ_TAIPEI)
            deleted = random.random() < 0.03
            nrec = min(100, int(random.expovariate(1 / 12)))
            cat = random.choice(["新聞", "閒聊", "問題", "分享", "討論"])
            title = f"[{cat}] {kw if random.random() < 0.6 else '日常'} 合成標題 {i}"
            entries.append({"aid": None if deleted else f"M.{ts}.A.{random.randint(0, 4095):03X}", "ts": None if deleted else ts,
                            "title": None if deleted else title, "category": "" if deleted else cat, "is_reply": random.random() < 0.2,
                            "nrec_raw": "爆" if nrec == 100 else str(nrec), "nrec": nrec, "mmdd": f"{dt.month}/{dt.day:02d}",
                            "author": "" if deleted else pseudonymize(f"user{random.randint(1, BASE[name] * 40)}"), "deleted": deleted, "_sort": ts})
        day += timedelta(days=1)
    entries.sort(key=lambda e: e["_sort"])
    pages = [entries[i:i + 20] for i in range(0, len(entries), 20)]
    d = CACHE_DIR / "index" / name; d.mkdir(parents=True, exist_ok=True)
    for p, ents in enumerate(pages, 1):
        for e in ents: e.pop("_sort", None)
        (d / f"{p:06d}.json").write_text(json.dumps({"ok": True, "prev_page": p - 1, "entries": ents, "_fetched_at": "synthetic"}, ensure_ascii=False))
    plan["boards"].append({"board": name, "url_name": name, "available": True, "latest": len(pages), "first": 1, "last": len(pages),
                           "fetch_from": 1, "fetch_to": len(pages), "pages": len(pages)})
plan["estimate"] = {"note": "synthetic"}
DATA_DIR.mkdir(parents=True, exist_ok=True)
(DATA_DIR / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
(DATA_DIR / "SYNTHETIC").write_text("合成測試資料，不可發布")
print("synthetic ok", sum(b["pages"] for b in plan["boards"]), "pages")
