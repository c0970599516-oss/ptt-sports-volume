"""依標題關鍵字標註事件與主題。規則只放在 Skill 資料夾的 rules.json（單一來源）。

  uv run ptt_volume/tag_events.py                 # 標註 → data/processed/posts_tagged.csv.gz、events_observed.json
  uv run ptt_volume/tag_events.py --audit 200     # 另外匯出抽查樣本 data/processed/tag_audit_sample.csv（給 Subagent 抽查）

標註規則見 .claude/skills/ptt-event-tagging/SKILL.md。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PROCESSED_DIR, ROOT  # noqa: E402

RULES_PATH = ROOT / ".claude" / "skills" / "ptt-event-tagging" / "rules.json"
FLAGS = re.IGNORECASE | re.ASCII   # ASCII：讓 \b 在中英文交界也成立（中文字不算 \w）


def load_rules():
    rules = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    d = rules["defaults"]
    for ev in rules["events"]:
        s = datetime.strptime(ev["start"], "%Y-%m-%d")
        e = datetime.strptime(ev["end"], "%Y-%m-%d")
        ev["_win_start"] = (s - timedelta(days=ev.get("pre_days", d["pre_days"]))).strftime("%Y-%m-%d")
        ev["_win_end"] = (e + timedelta(days=ev.get("post_days", d["post_days"]))).strftime("%Y-%m-%d")
        for r in ev["rules"]:
            r["_re"] = re.compile(r["pattern"], FLAGS)
    for t in rules["topics"]:
        t["_re"] = re.compile(t["pattern"], FLAGS)
    rules["events"].sort(key=lambda ev: (ev["priority"], ev["start"]))
    return rules


def tag_event(board: str, date: str, title: str, events) -> tuple:
    """回傳 (event_id, 命中的關鍵字)；沒有則 ("", "")。"""
    for ev in events:
        if not (ev["_win_start"] <= date <= ev["_win_end"]):
            continue
        for r in ev["rules"]:
            if "*" in r["boards"] or board in r["boards"]:
                m = r["_re"].search(title)
                if m:
                    return ev["id"], m.group(0)
    return "", ""


def tag_topics(title: str, topics) -> str:
    return ";".join(t["id"] for t in topics if t["_re"].search(title))


def observed_windows(df: pd.DataFrame, rules) -> list:
    """每個事件：標註文章數、高峰日、推定高峰期（標註量 ≥ 高峰 25% 的第一天到最後一天）。"""
    out = []
    for ev in rules["events"]:
        g = df[df["event_id"] == ev["id"]]
        item = {k: ev[k] for k in ("id", "name", "sport", "kind", "start", "end", "official")}
        item["tagged_posts"] = int(len(g))
        item["boards"] = g["board"].value_counts().to_dict()
        if len(g):
            daily = g.groupby("date").size()
            item["peak_date"] = daily.idxmax()
            item["peak_posts"] = int(daily.max())
            hot = daily[daily >= max(2, 0.25 * daily.max())]
            if hot.empty:  # 每天最多 1 篇：推定期間退回高峰日
                hot = daily[daily == daily.max()]
            item["observed_start"], item["observed_end"] = hot.index.min(), hot.index.max()
        out.append(item)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", type=int, default=0, help="匯出抽查樣本筆數（標註與未標註各半）")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    rules = load_rules()
    df = pd.read_csv(PROCESSED_DIR / "posts.csv.gz", dtype={"title": str})
    df["title"] = df["title"].fillna("")
    res = [tag_event(b, d, t, rules["events"]) for b, d, t in zip(df["board"], df["date"], df["title"])]
    df["event_id"] = [r[0] for r in res]
    df["event_hit"] = [r[1] for r in res]
    df["topics"] = [tag_topics(t, rules["topics"]) for t in df["title"]]
    df.to_csv(PROCESSED_DIR / "posts_tagged.csv.gz", index=False)

    obs = observed_windows(df, rules)
    (PROCESSED_DIR / "events_observed.json").write_text(
        json.dumps({"rules_version": rules["version"], "events": obs}, ensure_ascii=False, indent=2), encoding="utf-8")
    n_ev = int((df["event_id"] != "").sum())
    print(f"共 {len(df):,} 篇；事件標註 {n_ev:,} 篇（{n_ev / len(df):.1%}）；有主題標註 {(df['topics'] != '').mean():.1%}")
    for o in obs:
        flag = "" if o["official"] else "（日期推定）"
        print(f"  {o['name']:<28}{flag} {o['tagged_posts']:>6,} 篇  高峰 {o.get('peak_date', '–')}")

    if args.audit:
        half = args.audit // 2
        tagged = df[df["event_id"] != ""]
        # 未標註樣本只取「事件期間、同看板」的文章，才抽得到漏標
        in_window = pd.Series(False, index=df.index)
        for ev in rules["events"]:
            in_window |= (df["date"] >= ev["start"]) & (df["date"] <= ev["end"])
        untagged = df[(df["event_id"] == "") & in_window]
        a = tagged.sample(min(half, len(tagged)), random_state=args.seed)
        b = untagged.sample(min(args.audit - len(a), len(untagged)), random_state=args.seed)
        audit = pd.concat([a, b]).sample(frac=1, random_state=args.seed)
        names = {ev["id"]: ev["name"] for ev in rules["events"]}
        audit["event_name"] = audit["event_id"].map(names).fillna("")
        audit[["board", "date", "title", "event_id", "event_name", "event_hit", "topics"]].to_csv(
            PROCESSED_DIR / "tag_audit_sample.csv", index=False)
        print(f"抽查樣本 {len(audit)} 筆（標註 {len(a)}、事件期間未標註 {len(b)}）→ data/processed/tag_audit_sample.csv")


if __name__ == "__main__":
    main()
