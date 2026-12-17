"""PTT 網頁版 HTML 解析：只取聚合欄位（標題、時間、推噓數、作者代號），不保留內文。"""
from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Optional

from common import TZ_TAIPEI, pseudonymize

RE_PREV = re.compile(r'href="/bbs/([^/"]+)/index(\d+)\.html"[^>]*>\s*(?:&lsaquo;|‹)\s*上頁')
RE_NREC = re.compile(r'<div class="nrec">\s*(?:<span[^>]*>)?([^<]*)')
RE_LINK = re.compile(
    r'<div class="title">\s*<a href="/bbs/[^/"]+/(M\.(\d{9,11})\.A\.[0-9A-Fa-f]{3})\.html"[^>]*>(.*?)</a>',
    re.S)
RE_AUTHOR = re.compile(r'<div class="author">([^<]*)</div>')
RE_DATE = re.compile(r'<div class="date">\s*([^<]*?)\s*</div>')
RE_CATEGORY = re.compile(r'^(?:(?:Re|Fw|RE|FW|re|fw)\s*:\s*)*\[([^\]]{1,8})\]')
RE_REPLY = re.compile(r'^(Re|RE|re|Fw|FW|fw)\s*:')

# 公告／板務文常在標題列出被處分的帳號，標題一律遮蔽。
MASK_CATEGORIES = {"公告", "板務", "版務", "水桶", "檢舉", "申訴", "退文"}


def parse_nrec(s: str) -> int:
    """index 頁推噓欄：空=0（含 -1~-9）、數字、爆=100(以上)、X1..X9=-10..-90、XX=-100(以下)。"""
    s = (s or "").strip()
    if not s:
        return 0
    if s == "爆":
        return 100
    if s == "XX":
        return -100
    if s.startswith("X") and s[1:].isdigit():
        return -10 * int(s[1:])
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def _mask_title(title: str) -> tuple:
    m = RE_CATEGORY.match(title)
    cat = m.group(1).strip() if m else ""
    if cat in MASK_CATEGORIES:
        return f"[{cat}]（標題已遮蔽）", cat
    return title, cat


def parse_index(status, text: str, final_url: str) -> dict:
    """解析看板列表頁。回傳 {ok, prev_page, entries:[...]}；置底文（r-list-sep 之後）排除。"""
    if status != 200:
        return {"ok": False, "reason": f"HTTP {status}", "entries": []}
    if "/ask/over18" in final_url:
        return {"ok": False, "reason": "over18", "entries": []}
    m = RE_PREV.search(text)
    prev_page = int(m.group(2)) if m else None
    canonical = m.group(1) if m else None
    body = text.split('<div class="r-list-sep"></div>')[0]
    entries = []
    for chunk in body.split('<div class="r-ent">')[1:]:
        nrec_m = RE_NREC.search(chunk)
        raw_nrec = html.unescape(nrec_m.group(1)).strip() if nrec_m else ""
        date_m = RE_DATE.search(chunk)
        mmdd = date_m.group(1).strip() if date_m else ""
        link = RE_LINK.search(chunk)
        if link:
            aid, ts, raw_title = link.group(1), int(link.group(2)), link.group(3)
            title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
            title, cat = _mask_title(title)
            author_m = RE_AUTHOR.search(chunk)
            author = html.unescape(author_m.group(1)).strip() if author_m else ""
            entries.append({
                "aid": aid, "ts": ts, "title": title, "category": cat,
                "is_reply": bool(RE_REPLY.match(title)),
                "nrec_raw": raw_nrec, "nrec": parse_nrec(raw_nrec),
                "mmdd": mmdd, "author": pseudonymize(author), "deleted": False,
            })
        else:
            # 已刪文：標題形如「(本文已被刪除) [帳號]」，帳號一律丟棄。
            entries.append({
                "aid": None, "ts": None, "title": None, "category": "",
                "is_reply": False, "nrec_raw": raw_nrec, "nrec": parse_nrec(raw_nrec),
                "mmdd": mmdd, "author": "", "deleted": True,
            })
    return {"ok": True, "prev_page": prev_page, "canonical": canonical, "entries": entries}


RE_META = re.compile(
    r'<span class="article-meta-tag">\s*([^<]*?)\s*</span>\s*<span class="article-meta-value">([^<]*)</span>')
RE_PUSH_TAG = re.compile(r'<span class="[^"]*push-tag">\s*([^<\s]+)\s*</span>')


def parse_article(status, text: str, final_url: str) -> dict:
    """解析文章頁：只取發文時間與推/噓/→ 數量，不保留內文與推文內容。"""
    if status != 200:
        return {"ok": False, "reason": f"HTTP {status}"}
    meta = {k: html.unescape(v).strip() for k, v in RE_META.findall(text)}
    posted = None
    if meta.get("時間"):
        try:
            dt = datetime.strptime(meta["時間"], "%a %b %d %H:%M:%S %Y").replace(tzinfo=TZ_TAIPEI)
            posted = int(dt.timestamp())
        except ValueError:
            posted = None
    tags = RE_PUSH_TAG.findall(text)
    push = sum(1 for t in tags if t == "推")
    boo = sum(1 for t in tags if t == "噓")
    arrow = sum(1 for t in tags if t == "→")
    return {"ok": True, "posted_ts": posted, "time_raw": meta.get("時間"),
            "push": push, "boo": boo, "arrow": arrow}


def nrec_from_counts(push: int, boo: int) -> int:
    """把文章頁推噓數換成 index 頁的顯示規則（上限 100、下限 -100、X 以十為單位）。"""
    net = push - boo
    if net >= 100:
        return 100
    if net <= -100:
        return -100
    if net <= -10:
        return -10 * (abs(net) // 10)
    if net < 0:
        return 0  # -1 ~ -9 在列表頁顯示為空白
    return net
