"""聲量分析：時間序列、排行、季節性、國際賽事前後比較、異常高峰。輸出網頁用的 site/data.json 與 CSV 表。

  uv run ptt_volume/analyze.py

指標定義（網頁與 PRD 共用）：
  發文量      未刪除文章篇數（列表頁可見者）
  推噓淨值    列表頁推噓欄換成數字（爆=100、X1=-10…）的合計；單篇上限 100，是「推文量」的保守代理
  爆文        推噓欄為「爆」（推−噓 ≥ 100）的篇數
  參與帳號    當月發文的不重複作者代號數（HMAC 去識別化，只在本機計算）
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import BOARDS, DATA_DIR, LOG_DIR, PROCESSED_DIR, ROOT  # noqa: E402
from tag_events import load_rules  # noqa: E402

import os
SITE_DATA = Path(os.environ.get("PTT_SITE_DATA", ROOT / "site" / "data.json"))

# 賽季月份（用於季節性：季內 vs 季外）。None = 全年巡迴賽，不分季內外。
SEASON_MONTHS = {
    "Baseball": [3, 4, 5, 6, 7, 8, 9, 10], "MLB": [3, 4, 5, 6, 7, 8, 9, 10],
    "NBA": [10, 11, 12, 1, 2, 3, 4, 5, 6], "basketballTW": [10, 11, 12, 1, 2, 3, 4, 5, 6],
    "NFL": [9, 10, 11, 12, 1, 2],
    # WorldCup（足球綜合板）討論集中在世界盃等大賽，不跟歐洲聯賽季節走 → 視為賽會驅動、不分季內外
    "WorldCup": None,
    "Badminton": None, "Tennis": None, "Volleyball": None, "TableTennis": None,
    "Golf": None, "Olympics_ISG": None,
}

# 事件影響判定門檻（不要為了讓結論出現而調低）
BASE_FROM, BASE_TO = 35, 8     # 基準期：開幕前 35~8 天（28 天）
POST_FROM, POST_TO = 8, 35     # 事後期：閉幕後 8~35 天
PEAK_RATIO = 1.5               # 高峰日 ≥ 基準中位數 × 1.5
PEAK_Z = 3.0                   # 且穩健 z ≥ 3（MAD；以 3 日滾動平均計）
POISSON_P = 0.001              # 且 3 日總篇數在基準 Poisson 分布下 p < 0.001
POST_BACK = 1.25               # 事後期平均 < 基準 × 1.25 → 「短暫」
CONFOUND_PAD = 2  # 高峰日落在該板單項賽事 ±2 天內 → 同期干擾，不歸因給綜合賽會
SPIKE_Z, SPIKE_RATIO, SPIKE_MIN = 4.0, 1.8, 10


def d(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d")


def robust_stats(x: np.ndarray):
    med = float(np.median(x)) if len(x) else 0.0
    mad = float(np.median(np.abs(x - med))) * 1.4826 if len(x) else 0.0
    return med, max(mad, 1.0)


def main():
    plan = json.loads((DATA_DIR / "plan.json").read_text(encoding="utf-8"))
    rules = load_rules()
    posts = pd.read_csv(PROCESSED_DIR / "posts_tagged.csv.gz", dtype={"title": str, "topics": str, "event_id": str, "aid": str}, low_memory=False)
    posts[["topics", "event_id", "title"]] = posts[["topics", "event_id", "title"]].fillna("")
    full_path = PROCESSED_DIR / "posts_full.csv.gz"
    full = pd.read_csv(full_path, usecols=["board", "date", "author", "deleted"]) if full_path.exists() else None

    boards = [b for b in BOARDS if b["board"] in set(posts["board"])]
    dates = pd.date_range(plan["start"], plan["end"], freq="D").strftime("%Y-%m-%d")
    posts["month"] = posts["date"].str[:7]
    posts["baoh"] = (posts["nrec"] >= 100).astype(int)

    # ---------- 1. 日序列 ----------
    daily = {}
    for b in boards:
        g = posts[posts["board"] == b["board"]]
        agg = g.groupby("date").agg(posts=("aid", "size"), nrec=("nrec", "sum"), baoh=("baoh", "sum"),
                                    tagged=("event_id", lambda s: int((s != "").sum())))
        agg = agg.reindex(dates, fill_value=0)
        daily[b["board"]] = agg
    series = {k: {c: v[c].astype(int).tolist() for c in ("posts", "nrec", "baoh", "tagged")} for k, v in daily.items()}

    # ---------- 2. 月參與帳號 ----------
    authors = {}
    if full is not None:
        live = full[~full["deleted"].astype(bool) & full["author"].notna()]
        live = live.assign(month=live["date"].str[:7])
        authors = live.groupby(["board", "month"])["author"].nunique().unstack(fill_value=0)

    # ---------- 3. 季節性 ----------
    months = sorted(posts["month"].unique())
    season, monthly_rows = {}, []
    for b in boards:
        dd = daily[b["board"]].copy()
        dd["month"] = dd.index.str[:7]
        m = dd.groupby("month")["posts"].agg(["sum", "size"])
        avg = (m["sum"] / m["size"])
        overall = dd["posts"].mean() or 1
        idx = (avg / overall).round(3)
        sm = SEASON_MONTHS.get(b["board"])
        if sm:
            mon = dd.index.str[5:7].astype(int)
            ins, outs = dd["posts"][np.isin(mon, sm)].mean(), dd["posts"][~np.isin(mon, sm)].mean()
            ratio = round(float(ins / outs), 2) if outs else None
        else:
            ratio = None
        cal = dd.groupby(dd.index.str[5:7].astype(int))["posts"].mean()
        season[b["board"]] = {
            "monthly_avg": [round(float(avg.get(mo, 0)), 1) for mo in months],
            "monthly_index": [float(idx.get(mo, 0)) for mo in months],
            "calendar_index": [round(float(cal.get(i, 0) / overall), 3) for i in range(1, 13)],
            "season_months": sm, "in_off_ratio": ratio,
            "peak_month": avg.idxmax(), "low_month": avg.idxmin(),
        }
        for mo in months:
            monthly_rows.append({"board": b["board"], "month": mo, "avg_daily_posts": round(float(avg.get(mo, 0)), 2),
                                 "index": float(idx.get(mo, 0)),
                                 "authors": int(authors.loc[b["board"], mo]) if len(authors) and b["board"] in authors.index and mo in authors.columns else None})
    pd.DataFrame(monthly_rows).to_csv(PROCESSED_DIR / "monthly.csv", index=False)

    # ---------- 4. 排行 ----------
    ranking = []
    for b in boards:
        g = posts[posts["board"] == b["board"]]
        dd = daily[b["board"]]
        y25 = dd.loc["2025-01-01":"2025-11-30", "posts"].sum()
        y26 = dd.loc["2026-01-01":"2026-11-30", "posts"].sum()
        au = authors.loc[b["board"]] if len(authors) and b["board"] in authors.index else None
        ranking.append({
            "board": b["board"], "zh": b["zh"], "sport": b["sport"], "tier": b["tier"],
            "posts": int(len(g)), "avg_daily": round(len(g) / len(dates), 1),
            "nrec_sum": int(g["nrec"].sum()), "avg_nrec": round(float(g["nrec"].mean()), 2),
            "baoh": int(g["baoh"].sum()), "baoh_per_1k": round(1000 * g["baoh"].mean(), 2),
            "reply_ratio": round(float(g["is_reply"].astype(bool).mean()), 3),
            "news_ratio": round(float((g["category"] == "新聞").mean()), 3),
            "tagged_ratio": round(float((g["event_id"] != "").mean()), 3),
            "yoy_growth": round(float(y26 / y25 - 1), 3) if y25 else None,
            "avg_monthly_authors": int(au.mean()) if au is not None else None,
        })
    ranking.sort(key=lambda r: -r["posts"])
    for i, r in enumerate(ranking, 1):
        r["rank_posts"] = i
    pd.DataFrame(ranking).to_csv(PROCESSED_DIR / "ranking.csv", index=False)

    # ---------- 5. 事件影響（子問題） ----------
    obs = {e["id"]: e for e in json.loads((PROCESSED_DIR / "events_observed.json").read_text(encoding="utf-8"))["events"]}
    windows = []  # (ev, es, ee)
    for ev in rules["events"]:
        o = obs.get(ev["id"], {})
        es, ee = d(ev["start"]), d(ev["end"])
        if not ev["official"] and o.get("observed_start"):
            es, ee = d(o["observed_start"]), d(o["observed_end"])
        if ee == es:
            es, ee = es - timedelta(days=1), ee + timedelta(days=1)
        windows.append((ev, es, ee))
    impact = []
    for ev, es, ee in windows:
        edge = es - timedelta(days=BASE_FROM) < d(plan["start"]) or ee + timedelta(days=POST_TO) > d(plan["end"])
        for b in boards:
            if not relevant(ev, b):
                continue
            m = assess(daily[b["board"]], es, ee)
            if m is None:
                continue
            m.update({"event": ev["id"], "event_name": ev["name"], "event_sport": ev["sport"], "kind": ev["kind"],
                      "board": b["board"], "tier": b["tier"], "edge_of_period": edge,
                      "window_start": es.strftime("%Y-%m-%d"), "window_end": ee.strftime("%Y-%m-%d")})
            # 同期干擾：綜合賽會（或他項運動）期間，該板自己的單項賽事也在進行，高峰無法歸因給這個賽事
            m["confounded_by"] = ""
            if ev["sport"] != b["sport"] and m["verdict"] != "無明顯變化":
                pk = d(m["peak_date"])
                hit = [ev2["name"] for ev2, es2, ee2 in windows
                       if ev2 is not ev and ev2["sport"] == b["sport"]
                       and es2 - timedelta(days=CONFOUND_PAD) <= pk <= ee2 + timedelta(days=CONFOUND_PAD)]
                if hit:
                    m["confounded_by"] = "、".join(hit)
                    m["verdict"] = "同期干擾"
            impact.append(m)
    pd.DataFrame(impact).to_csv(PROCESSED_DIR / "event_impact.csv", index=False)

    # 安慰劑檢定：在「沒有任何事件」的隨機 10 天窗口套用同一規則，得到每板的誤報率
    rng = np.random.default_rng(20261217)
    busy = set()
    for ev, es, ee in windows:
        for k in range(-BASE_FROM, (ee - es).days + POST_TO + 1):
            busy.add((es + timedelta(days=k)).strftime("%Y-%m-%d"))
    placebo = {}
    cands = [x for x in dates[BASE_FROM:-POST_TO] if x not in busy]
    for b in boards:
        hits, n = 0, 0
        for x in rng.choice(cands, size=min(200, len(cands)), replace=False) if cands else []:
            es = d(x)
            m = assess(daily[b["board"]], es, es + timedelta(days=9))
            if m is not None:
                n += 1
                hits += m["verdict"] != "無明顯變化"
        placebo[b["board"]] = {"windows": n, "false_positive_rate": round(hits / n, 3) if n else None}

    # ---------- 6. 異常高峰（不預設事件，讓資料說話） ----------
    spikes = {}
    names = {ev["id"]: ev["name"] for ev in rules["events"]}
    topic_names = {t["id"]: t["name"] for t in rules["topics"]}
    for b in boards:
        s = daily[b["board"]]["posts"]
        med = s.shift(1).rolling(28, min_periods=14).median()
        mad = (s.shift(1).rolling(28, min_periods=14).apply(lambda x: np.median(np.abs(x - np.median(x))), raw=True) * 1.4826).clip(lower=1)
        z = (s - med) / mad
        flag = (z >= SPIKE_Z) & (s >= SPIKE_RATIO * med.clip(lower=1)) & (s >= SPIKE_MIN)
        eps, cur = [], None
        for day in s.index[flag.fillna(False).values]:
            dt = d(day)
            if cur and (dt - d(cur["end"])).days <= 2:
                cur["end"] = day
            else:
                cur = {"start": day, "end": day}
                eps.append(cur)
        out = []
        g = posts[posts["board"] == b["board"]]
        for ep in eps:
            win = s.loc[ep["start"]:ep["end"]]
            pk = win.idxmax()
            gg = g[(g["date"] >= ep["start"]) & (g["date"] <= ep["end"])]
            ev_counts = gg.loc[gg["event_id"] != "", "event_id"].value_counts()
            tp = gg["topics"].str.split(";").explode()
            tp = tp[tp != ""].value_counts()
            top_titles = g[g["date"] == pk].sort_values("nrec", ascending=False).head(3)
            out.append({
                "start": ep["start"], "end": ep["end"], "peak_date": pk, "peak_posts": int(win.max()),
                "baseline": float(med.loc[pk]), "ratio": round(float(win.max() / max(med.loc[pk], 1)), 2),
                "event": names.get(ev_counts.index[0], "") if len(ev_counts) else "",
                "event_share": round(float(ev_counts.iloc[0] / len(gg)), 2) if len(ev_counts) and len(gg) else 0,
                "topics": [topic_names[t] for t in tp.index[:3]],
                "top_titles": [{"title": t, "nrec": int(n)} for t, n in zip(top_titles["title"], top_titles["nrec"])],
            })
        out.sort(key=lambda x: -x["ratio"])
        spikes[b["board"]] = out[:10]

    # ---------- 7. 主題結構 ----------
    topic_share = {}
    for b in boards:
        g = posts[posts["board"] == b["board"]]
        tp = g["topics"].str.split(";").explode()
        topic_share[b["board"]] = {t["name"]: round(float((tp == t["id"]).sum() / max(len(g), 1)), 4) for t in rules["topics"]}

    # ---------- 8. Google Trends（延伸挑戰，有資料才做） ----------
    trends = trends_compare(daily)

    # ---------- 9. 成本與查證摘要 ----------
    runs = []
    if (LOG_DIR / "runs.jsonl").exists():
        runs = [json.loads(x) for x in (LOG_DIR / "runs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    cost = {"estimate": plan.get("estimate"), "estimate_addons": plan.get("estimate_addons", []), "runs": {}}
    for r in runs:  # 每種 run 把「實際有發請求」的各次執行加總（例如主擷取＋之後補抓的看板）
        if not r.get("requests"):
            continue
        c = cost["runs"].setdefault(r["run"], {"requests": 0, "retries": 0, "errors": 0, "wall_seconds": 0.0,
                                               "bytes": 0, "passes": [], "finished_at": None})
        for k in ("requests", "retries", "errors", "bytes"):
            c[k] += int(r.get(k) or 0)
        c["wall_seconds"] = round(c["wall_seconds"] + float(r.get("wall_seconds") or 0), 1)
        c["passes"].append({"requests": r["requests"], "wall_seconds": r.get("wall_seconds"),
                            "finished_at": r.get("finished_at")})
        c["finished_at"] = r.get("finished_at")
    for c in cost["runs"].values():
        c["sec_per_request"] = round(c["wall_seconds"] / c["requests"], 2) if c["requests"] else None
    costs_path = DATA_DIR / "cost_summary.json"
    if cost["runs"]:
        costs_path.write_text(json.dumps(cost, ensure_ascii=False, indent=2), encoding="utf-8")
    elif costs_path.exists():
        cost = json.loads(costs_path.read_text(encoding="utf-8"))
    verify = None
    vpath = PROCESSED_DIR / "verify_sample.csv"
    if vpath.exists():
        v = pd.read_csv(vpath)
        verify = {"n": int(len(v)),
                  "time": v["time_result"].value_counts().to_dict(),
                  "nrec": v["nrec_result"].value_counts().to_dict(),
                  "by_board": {bd: {"n": int(len(gg)), "time_ok": int((gg.time_result == "一致").sum()),
                                    "nrec_ok": int((gg.nrec_result == "一致").sum()),
                                    "nrec_small": int((gg.nrec_result == "小差異").sum())}
                               for bd, gg in v.groupby("board")}}
    quality = json.loads((PROCESSED_DIR / "quality.json").read_text(encoding="utf-8"))
    audit = None
    apath = PROCESSED_DIR / "tag_audit_result.json"
    if apath.exists():
        audit = json.loads(apath.read_text(encoding="utf-8"))

    events_out = []
    for ev in rules["events"]:
        o = obs.get(ev["id"], {})
        item = {k: ev[k] for k in ("id", "name", "sport", "kind", "start", "end", "official")}
        item.update({
            "observed_start": o.get("observed_start"), "observed_end": o.get("observed_end"),
            "tagged_posts": o.get("tagged_posts", 0), "peak_date": o.get("peak_date"),
            "boards": [r["board"] for r in BOARDS if r["board"] in ev_boards(ev)],
        })
        events_out.append(item)

    site = {
        "meta": {"start": plan["start"], "end": plan["end"], "generated_at": datetime.now().isoformat(timespec="minutes"),
                 "total_posts": int(len(posts)), "rules_version": rules["version"],
                 "synthetic": bool(quality.get("synthetic", False))},
        "boards": [{k: b[k] for k in ("board", "zh", "sport", "tier")} for b in boards],
        "dates": list(dates), "months": months, "series": series,
        "authors": {bd: [int(authors.loc[bd, m]) if m in authors.columns else 0 for m in months]
                    for bd in (authors.index if len(authors) else [])},
        "ranking": ranking, "season": season, "events": events_out, "impact": impact,
        "spikes": spikes, "topics": topic_share, "topic_names": [t["name"] for t in rules["topics"]],
        "trends": trends, "placebo": placebo, "cost": cost, "verify": verify, "quality": quality, "audit": audit,
        "thresholds": {"peak_ratio": PEAK_RATIO, "peak_z": PEAK_Z, "post_back": POST_BACK, "confound_pad": CONFOUND_PAD,
                       "base": [BASE_FROM, BASE_TO], "post": [POST_FROM, POST_TO], "poisson_p": POISSON_P},
    }
    SITE_DATA.parent.mkdir(parents=True, exist_ok=True)
    SITE_DATA.write_text(json.dumps(clean_nan(site), ensure_ascii=False, separators=(",", ":"), allow_nan=False),
                         encoding="utf-8")
    print_summary(ranking, impact, season, placebo)
    print(f"\n→ site/data.json（{SITE_DATA.stat().st_size / 1e3:.0f} KB）、data/processed/ranking.csv、monthly.csv、event_impact.csv")


def clean_nan(x):
    """JSON 不接受 NaN：遞迴換成 null。"""
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    if isinstance(x, dict):
        return {k: clean_nan(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean_nan(v) for v in x]
    return x


def relevant(ev, b) -> bool:
    """只比對有意義的組合：同運動、綜合賽事，或規則明確點名該看板（不含 *）。"""
    if ev["sport"] in (b["sport"], "綜合"):
        return True
    return any(b["board"] in r["boards"] for r in ev["rules"])


def poisson_sf(k: int, lam: float) -> float:
    """P(X >= k), X ~ Poisson(lam)。"""
    if k <= 0:
        return 1.0
    lam = max(lam, 1e-9)
    if lam > 500:  # 常態近似
        return 0.5 * math.erfc((k - 0.5 - lam) / math.sqrt(2 * lam))
    term = math.exp(-lam)
    cdf = term
    for i in range(1, k):
        term *= lam / i
        cdf += term
    return max(0.0, 1.0 - cdf)


def assess(dd: pd.DataFrame, es: datetime, ee: datetime):
    """事件窗口 vs 基準期。高峰用 3 日滾動平均，降低小看板單日雜訊。"""
    s = dd["posts"]
    r3 = s.rolling(3, center=True, min_periods=2).mean()
    f = lambda x: x.strftime("%Y-%m-%d")  # noqa: E731
    base = s.loc[f(es - timedelta(days=BASE_FROM)):f(es - timedelta(days=BASE_TO))]
    base3 = r3.loc[base.index].values
    evw = s.loc[f(es):f(ee)]
    post = s.loc[f(ee + timedelta(days=POST_FROM)):f(ee + timedelta(days=POST_TO))]
    if len(base) < 14 or len(evw) == 0:
        return None
    med, mad = robust_stats(base3)
    base_mean = max(float(base.mean()), 0.1)
    ev3 = r3.loc[evw.index]
    peak_date = ev3.idxmax()
    peak3 = float(ev3.max())
    z = (peak3 - med) / mad
    peak_ratio = peak3 / max(med, 1.0)
    k3 = int(round(peak3 * 3))
    p = poisson_sf(k3, base_mean * 3)
    post_ratio = float(post.mean()) / base_mean if len(post) else None
    tagged_peak = int(dd.loc[peak_date, "tagged"])
    if peak_ratio >= PEAK_RATIO and z >= PEAK_Z and p < POISSON_P and k3 >= 6:
        verdict = "短暫高峰" if post_ratio is not None and post_ratio < POST_BACK else "高峰後維持"
    else:
        verdict = "無明顯變化"
    return {
        "base_mean": round(base_mean, 1), "base_median3": round(med, 1), "event_mean": round(float(evw.mean()), 1),
        "lift": round(float(evw.mean()) / base_mean, 2), "peak3": round(peak3, 1), "peak_day_posts": int(s.loc[peak_date]),
        "peak_date": peak_date, "peak_ratio": round(peak_ratio, 2), "z": round(z, 1), "p_poisson": float(f"{p:.2g}"),
        "post_ratio": round(post_ratio, 2) if post_ratio is not None else None,
        "tagged_in_event": int(dd.loc[evw.index, "tagged"].sum()),
        "tagged_share_peak": round(tagged_peak / max(int(s.loc[peak_date]), 1), 2),
        "verdict": verdict,
    }


def ev_boards(ev) -> set:
    s = set()
    for r in ev["rules"]:
        s |= {b["board"] for b in BOARDS} if "*" in r["boards"] else set(r["boards"])
    return s


def trends_compare(daily) -> list:
    """data/trends/<看板>.csv：Google Trends「時間趨勢」匯出檔（週資料、台灣）。與該板週發文量比相關。"""
    out = []
    tdir = DATA_DIR / "trends"
    if not tdir.exists():
        return out
    for f in sorted(tdir.glob("*.csv")):
        board = f.stem
        if board not in daily:
            continue
        raw = f.read_text(encoding="utf-8-sig").splitlines()
        hdr = next(i for i, line in enumerate(raw) if line.split(",")[0] in ("Week", "週", "週次", "Day", "日"))
        t = pd.read_csv(f, skiprows=hdr, encoding="utf-8-sig")
        t.columns = ["week", "trend"] + list(t.columns[2:])
        t["trend"] = pd.to_numeric(t["trend"].astype(str).str.replace("<1", "0"), errors="coerce")
        t["week"] = pd.to_datetime(t["week"])
        p = daily[board]["posts"].copy()
        p.index = pd.to_datetime(p.index)
        wk = p.resample("W-SAT").sum()  # Google Trends 週資料以週日開始
        wk.index = wk.index - pd.Timedelta(days=6)
        m = t.set_index("week")["trend"].to_frame().join(wk.rename("ptt"), how="inner").dropna()
        if len(m) < 10:
            continue
        lags = {lag: round(float(m["trend"].corr(m["ptt"].shift(lag))), 3) for lag in range(-2, 3)}
        out.append({"board": board, "term": t.columns[1] if len(t.columns) > 1 else "", "weeks": int(len(m)),
                    "pearson": round(float(m["trend"].corr(m["ptt"])), 3),
                    "spearman": round(float(m["trend"].corr(m["ptt"], method="spearman")), 3),
                    "lags": lags, "week": m.index.strftime("%Y-%m-%d").tolist(),
                    "trend": m["trend"].astype(int).tolist(), "ptt": m["ptt"].astype(int).tolist()})
    return out


def print_summary(ranking, impact, season, placebo=None):
    print("=== 聲量排行（發文量）===")
    for r in ranking:
        g = f"{r['yoy_growth']:+.0%}" if r["yoy_growth"] is not None else "–"
        print(f"  {r['rank_posts']:>2}. {r['board']:<13} {r['posts']:>8,} 篇  日均 {r['avg_daily']:>7}  爆文 {r['baoh']:>5}  2026 vs 2025 {g}")
    print("=== 季節性（季內/季外）===")
    for b, s in season.items():
        print(f"  {b:<13} 高峰月 {s['peak_month']}  低谷月 {s['low_month']}  季內/季外 {s['in_off_ratio']}")
    if placebo:
        print("=== 安慰劑（隨機無事件窗口）誤報率 ===")
        print("  " + "  ".join(f"{k}:{v['false_positive_rate']}" for k, v in placebo.items()))
    print("=== 國際賽事 × 非主流看板：短暫高峰 ===")
    for x in impact:
        if x["tier"] == "非主流" and x["verdict"] != "無明顯變化":
            extra = f"（同期：{x['confounded_by']}）" if x.get("confounded_by") else ""
            print(f"  {x['event_name']:<26} {x['board']:<12} 高峰 {x['peak_date']} ×{x['peak_ratio']}  z={x['z']}  p={x['p_poisson']}  事後 ×{x['post_ratio']}  標註占比 {x['tagged_share_peak']}  {x['verdict']}{extra}")


if __name__ == "__main__":
    main()
