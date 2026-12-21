# 把講稿 Markdown 轉成可列印的 HTML（A4），再由 make_script_pdfs.sh 用 Chrome 輸出 PDF。只支援講稿用到的語法。
import re, sys, html, pathlib
src, out, title = sys.argv[1], sys.argv[2], sys.argv[3]
def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    s = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1', s)
    s = re.sub(r'(https?://[^\s<）)]+)', r'<a href="\1">\1</a>', s)
    return s
lines = pathlib.Path(src).read_text().splitlines()
o, lst = [], None
def close():
    global lst
    if lst: o.append(f'</{lst}>'); lst = None
for ln in lines:
    if not ln.strip(): close(); continue
    m = re.match(r'^(#{1,3}) (.*)', ln)
    if m: close(); n=len(m.group(1)); o.append(f'<h{n}>{inline(m.group(2))}</h{n}>'); continue
    if ln.strip() == '---': close(); o.append('<hr>'); continue
    m = re.match(r'^- (.*)', ln)
    if m:
        if lst != 'ul': close(); o.append('<ul>'); lst = 'ul'
        o.append(f'<li>{inline(m.group(1))}</li>'); continue
    m = re.match(r'^\d+\. (.*)', ln)
    if m:
        if lst != 'ol': close(); o.append('<ol>'); lst = 'ol'
        o.append(f'<li>{inline(m.group(1))}</li>'); continue
    close(); o.append(f'<p>{inline(ln)}</p>')
close()
css = '''@page { size: A4; margin: 18mm 18mm 20mm }
body { font-family: 'Noto Sans TC', 'PingFang TC', sans-serif; font-size: 11.5pt; line-height: 1.75; color: #1b1e26; -webkit-print-color-adjust: exact; print-color-adjust: exact }
h1 { font-size: 19pt; line-height: 1.35; margin: 0 0 4mm; padding: 4mm 5mm; background: #1f3fb0; color: #ffe866; border-radius: 2mm }
h2 { font-size: 14pt; margin: 7mm 0 2mm; padding-bottom: 1mm; border-bottom: 1.5pt solid #1f3fb0; color: #1f3fb0; break-after: avoid }
h3 { font-size: 12pt; margin: 5mm 0 1.5mm; color: #14161c; break-after: avoid }
h3 + p { margin-top: 0 }
p { margin: 0 0 2.5mm; orphans: 2; widows: 2 }
ul, ol { margin: 0 0 3mm; padding-left: 6mm } li { margin: 0 0 1mm }
b { color: #1f3fb0 } code { font-family: 'JetBrains Mono', monospace; font-size: 10pt }
a { color: #1f3fb0; text-decoration: none }
hr { border: 0; border-top: 1pt solid #c5c9d2; margin: 5mm 0 }'''
fonts = '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;700&family=JetBrains+Mono&display=swap">'
pathlib.Path(out).write_text(f'<!doctype html><html lang="zh-TW"><head><meta charset="utf-8"><title>{html.escape(title)}</title>{fonts}<style>{css}</style></head><body>{"".join(o)}</body></html>')
