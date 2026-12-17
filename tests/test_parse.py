"""離線測試解析器（不連網）：uv run tests/test_parse.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ptt_volume"))
from parse import parse_index, parse_article, parse_nrec, nrec_from_counts  # noqa: E402

FX = Path(__file__).parent / "fixtures"
idx = parse_index(200, (FX / "index_sample.html").read_text(), "https://www.ptt.cc/bbs/Baseball/index.html")
e = idx["entries"]
assert idx["prev_page"] == 15233 and idx["canonical"] == "Baseball"
assert len(e) == 4, len(e)                      # 置底文排除
assert e[0]["nrec"] == 100 and e[0]["ts"] == 1732460000 and "&" in e[0]["title"]
assert e[0]["author"].startswith("u") and "testuser1" not in str(e)   # 帳號已去識別化
assert e[1]["deleted"] and e[1]["title"] is None and "badguy" not in str(e)
assert e[2]["nrec"] == -20 and e[2]["is_reply"] and e[2]["category"] == "問題"
assert e[3]["title"] == "[公告]（標題已遮蔽）" and "someid" not in str(e)
art = parse_article(200, (FX / "article_sample.html").read_text(), "")
assert art["posted_ts"] == 1732460000, art
assert (art["push"], art["boo"], art["arrow"]) == (2, 1, 1)
assert "testuser1" not in str(art)
assert [parse_nrec(x) for x in ["", "爆", "XX", "X3", "17"]] == [0, 100, -100, -30, 17]
assert [nrec_from_counts(p, b) for p, b in [(120, 3), (3, 5), (0, 25), (0, 150), (9, 0)]] == [100, 0, -20, -100, 9]
print("parse 測試全部通過")
