"""PTT 運動看板列表頁擷取（只取標題、時間、推噓數等聚合欄位）。

兩個步驟，都要在「你自己的終端機」執行（PTT robots.txt 封鎖 Claude 代理，見 README）：

  uv run ptt_volume/scrape.py plan            # 二分搜尋找出研究期間的頁碼範圍，估算請求量與耗時（W06）
  uv run ptt_volume/scrape.py fetch           # 依 plan 逐頁擷取（可中斷，重跑會從快取接續）

常用選項：--boards Baseball NBA（只跑部分看板）、--delay 1.0、--jitter 0.5、--refresh（忽略快取）
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (BASE_URL, BOARDS, CACHE_DIR, DATA_DIR, DEFAULT_DELAY, DEFAULT_JITTER,  # noqa: E402
                    END_DATE, START_DATE, to_ts)
from fetcher import FetchError, PoliteFetcher  # noqa: E402
from parse import parse_index  # noqa: E402

PLAN_PATH = DATA_DIR / "plan.json"
MARGIN_PAGES = 1  # 起訖各多抓 1 頁，吸收頁碼微小位移與時間戳不嚴格遞增


class Board:
    def __init__(self, fetcher: PoliteFetcher, name: str, refresh: bool):
        self.f = fetcher
        self.name = name
        self.refresh = refresh
        self.latest = None
        self.latest_page = None
        self._mem = {}

    def resolve(self, candidates):
        for cand in candidates:
            url = f"{BASE_URL}/bbs/{cand}/index.html"
            page = self.f.fetch_parsed(url, None, parse_index, use_cache=False, store=False)
            if page.get("ok") and page.get("prev_page") is not None:
                self.name = page.get("canonical") or cand
                self.latest = page["prev_page"] + 1
                self.latest_page = page
                return True
            print(f"  {cand}: 無法使用（{page.get('reason') or '找不到分頁連結'}）")
        return False

    def page(self, p: int) -> dict:
        if p in self._mem:
            return self._mem[p]
        if p == self.latest:
            data = self.latest_page
        else:
            url = f"{BASE_URL}/bbs/{self.name}/index{p}.html"
            cache = CACHE_DIR / "index" / self.name / f"{p:06d}.json"
            data = self.f.fetch_parsed(url, cache, parse_index, use_cache=not self.refresh)
        self._mem[p] = data
        return data

    def median_ts(self, p: int):
        """頁面時間戳中位數；整頁都是刪文時往後找鄰頁。"""
        for q in range(p, min(p + 6, self.latest + 1)):
            ts = [e["ts"] for e in self.page(q).get("entries", []) if e.get("ts")]
            if ts:
                return statistics.median(ts)
        return None

    def first_page_on_or_after(self, ts_target: int) -> int:
        lo, hi = 1, self.latest
        while lo < hi:
            mid = (lo + hi) // 2
            m = self.median_ts(mid)
            if m is None or m < ts_target:
                lo = mid + 1
            else:
                hi = mid
        return lo


def selected_boards(args):
    if not args.boards:
        return BOARDS
    want = {b.lower() for b in args.boards}
    return [b for b in BOARDS if b["board"].lower() in want]


def cmd_plan(args):
    f = PoliteFetcher(args.delay, args.jitter, "plan")
    start_ts, end_ts = to_ts(args.start), to_ts(args.end, end_of_day=True)
    plan = {"start": args.start, "end": args.end, "boards": []}
    print(f"研究期間 {args.start} ~ {args.end}；節流 {args.delay}+U(0,{args.jitter}) 秒/請求")
    for meta in selected_boards(args):
        print(f"[{meta['board']}]")
        b = Board(f, meta["board"], args.refresh)
        try:
            if not b.resolve([meta["board"]] + meta["aliases"]):
                plan["boards"].append({"board": meta["board"], "available": False})
                continue
            first = b.first_page_on_or_after(start_ts)
            after_end = b.first_page_on_or_after(end_ts + 1)
            last = after_end if after_end == b.latest else max(first, after_end - 1)
            s, e = max(1, first - MARGIN_PAGES), min(b.latest, last + MARGIN_PAGES)
            n = e - s + 1
            print(f"  看板名 {b.name}、最新頁 {b.latest}、研究期間頁 {first}~{last}（含邊界 {s}~{e}，共 {n} 頁 ≈ {n * 20:,} 篇）")
            plan["boards"].append({"board": meta["board"], "url_name": b.name, "available": True,
                                   "latest": b.latest, "first": first, "last": last,
                                   "fetch_from": s, "fetch_to": e, "pages": n})
        except FetchError as ex:
            print(f"  失敗：{ex}")
            plan["boards"].append({"board": meta["board"], "available": False, "error": str(ex)})
    summ = f.summary()
    total = sum(x.get("pages", 0) for x in plan["boards"])
    spr = summ["sec_per_request"] or (args.delay + args.jitter / 2)
    avg_bytes = summ["bytes"] / max(1, summ["requests"])
    plan["estimate"] = {
        "plan_requests": summ["requests"],
        "plan_wall_seconds": summ["wall_seconds"],
        "measured_sec_per_request": spr,
        "avg_latency_ms": summ["avg_latency_ms"],
        "fetch_requests": total,
        "fetch_hours": round(total * spr / 3600, 2),
        "fetch_megabytes": round(total * avg_bytes / 1e6, 1),
        "delay": args.delay, "jitter": args.jitter,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    est = plan["estimate"]
    if args.boards and PLAN_PATH.exists():
        # 只補估部分看板：保留既有計畫的其他看板，原始估算不動，本次估算另記一筆
        old = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
        names = {b["board"] for b in plan["boards"]}
        valid = {b["board"] for b in BOARDS}
        kept = [b for b in old["boards"] if b["board"] not in names and b["board"] in valid]
        order = {b["board"]: i for i, b in enumerate(BOARDS)}
        plan["boards"] = sorted(kept + plan["boards"], key=lambda b: order.get(b["board"], 99))
        plan["estimate"] = old.get("estimate", est)
        plan["estimate_addons"] = old.get("estimate_addons", []) + [dict(est, boards=sorted(names))]
    PLAN_PATH.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== 成本估算（W06）===")
    print(f"plan 階段：{summ['requests']} 次請求、{summ['wall_seconds']} 秒（實測 {spr} 秒/請求，平均延遲 {summ['avg_latency_ms']} ms）")
    print(f"fetch 階段：約 {est['fetch_requests']:,} 次請求、約 {est['fetch_hours']} 小時、約 {est['fetch_megabytes']} MB 下載")
    print(f"已寫入 {PLAN_PATH.relative_to(PLAN_PATH.parent.parent)}；確認後執行：uv run ptt_volume/scrape.py fetch")


def cmd_fetch(args):
    if not PLAN_PATH.exists():
        sys.exit("找不到 data/plan.json，請先執行 plan。")
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    want = {b["board"] for b in selected_boards(args)}
    todo = [b for b in plan["boards"] if b.get("available") and b["board"] in want]
    total = sum(b["pages"] for b in todo)
    f = PoliteFetcher(args.delay, args.jitter, "fetch")
    done, t0, failed = 0, time.time(), []
    print(f"共 {len(todo)} 個看板、{total:,} 頁；節流 {args.delay}+U(0,{args.jitter}) 秒。Ctrl-C 可中斷，重跑會從快取接續。")
    try:
        for bp in todo:
            name = bp["url_name"]
            for p in range(bp["fetch_from"], bp["fetch_to"] + 1):
                url = f"{BASE_URL}/bbs/{name}/index{p}.html"
                cache = CACHE_DIR / "index" / name / f"{p:06d}.json"
                try:
                    f.fetch_parsed(url, cache, parse_index, use_cache=not args.refresh)
                except FetchError as ex:
                    failed.append(url)
                    print(f"\n  ✗ {ex}")
                done += 1
                if done % 25 == 0 or done == total:
                    el = time.time() - t0
                    net = max(1, f.stats["requests"])
                    eta = (total - done) * (el / net if f.stats["requests"] else 0)
                    print(f"\r  {bp['board']:<13} {done:>6,}/{total:,} 頁  已用 {el / 60:5.1f} 分"
                          f"  請求 {f.stats['requests']:,}  快取命中 {f.stats['cache_hits']:,}"
                          f"  預估剩餘 {eta / 60:5.1f} 分   ", end="", flush=True)
    except KeyboardInterrupt:
        print("\n中斷；已擷取的頁面都在快取中，重跑 fetch 會接續。")
    print()
    s = f.summary({"pages_planned": total, "pages_done": done, "failed": len(failed)})
    print(f"完成 {done:,}/{total:,} 頁；實際請求 {s['requests']:,}、重試 {s['retries']}、失敗 {len(failed)}、"
          f"快取命中 {s['cache_hits']:,}、耗時 {s['wall_seconds'] / 60:.1f} 分、下載 {s['bytes'] / 1e6:.1f} MB")
    print(f"請求紀錄：logs/{s['log_file']}；統計附加在 logs/runs.jsonl")
    if failed:
        print("有失敗的頁面，稍後重跑 fetch 即可補抓。")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["plan", "fetch"])
    ap.add_argument("--boards", nargs="*", help="只處理這些看板（預設全部）")
    ap.add_argument("--start", default=START_DATE)
    ap.add_argument("--end", default=END_DATE)
    ap.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    ap.add_argument("--jitter", type=float, default=DEFAULT_JITTER)
    ap.add_argument("--refresh", action="store_true", help="忽略快取重抓")
    args = ap.parse_args()
    if args.delay < 0.5:
        sys.exit("--delay 不可小於 0.5 秒（節流下限）。")
    {"plan": cmd_plan, "fetch": cmd_fetch}[args.cmd](args)


if __name__ == "__main__":
    main()
