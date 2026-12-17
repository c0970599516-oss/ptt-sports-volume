"""離線測試用的假 PTT 伺服器（合成資料，不連網）：Baseball 有 60 頁，第 30 頁第一次請求回 503 測重試。"""
import sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
START, END, PAGES = 1717171200, 1765900800, 60   # 2024-06-01 ~ 2025-12-17（合成）
hits = {}
def page_html(p, latest):
    step = (END - START) / (PAGES * 20)
    rows = []
    for i in range(20):
        ts = int(START + ((p - 1) * 20 + i) * step)
        if i == 7:
            rows.append(f'<div class="r-ent"><div class="nrec"></div><div class="title">\n(本文已被刪除) [x{i}]\n</div><div class="meta"><div class="author">-</div><div class="date"> 1/01</div></div></div>')
        else:
            rows.append(f'<div class="r-ent"><div class="nrec"><span class="hl f3">{i}</span></div><div class="title">\n<a href="/bbs/Baseball/M.{ts}.A.{i:03X}.html">[閒聊] 測試 {p}-{i}</a>\n</div><div class="meta"><div class="author">user{i}</div><div class="date"> 1/01</div></div></div>')
    prev = f'<a class="btn wide" href="/bbs/Baseball/index{p-1}.html">&lsaquo; 上頁</a>' if p > 1 else '<a class="btn wide disabled">&lsaquo; 上頁</a>'
    return f'<div class="btn-group btn-group-paging">{prev}</div>' + "".join(rows)
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        hits[self.path] = hits.get(self.path, 0) + 1
        if self.path == "/bbs/Baseball/index30.html" and hits[self.path] == 1:
            self.send_response(503); self.end_headers(); return
        if self.path.startswith("/bbs/Baseball/index"):
            tail = self.path.rsplit("index", 1)[1].replace(".html", "")
            p = int(tail) if tail else PAGES
            body = page_html(p, PAGES).encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(body); return
        self.send_response(404); self.end_headers()
HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
