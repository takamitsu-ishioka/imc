"""Implementation for imc_masked_web_review.sh; do not run directly. Standard library only."""
import html
import http.server
import ipaddress
import os
import re
import secrets
import socketserver
import sys
import threading
import time
import urllib.parse

NETWORK, PORT, DIR, MINUTES = ipaddress.ip_interface(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
PENDING, MAP = os.path.join(DIR, "pending.tsv"), os.path.join(DIR, "map.tsv")
SECRET = "/" + secrets.token_urlsafe(24)
LOCK = threading.Lock()
result = []
MARK = re.compile(r"〔([^〔〕]*)〕")
THING = re.compile(r"(?:URL|メール|場所|ホスト|番号|追加)\d+")
STYLE = """i{font-style:normal;color:#8fe0a8;text-decoration:underline dotted}
body{margin:0 auto;max-width:720px;padding:12px;background:#101614;color:#e6efe9;font:17px/1.7 system-ui,sans-serif}
article{background:#17201c;border-radius:8px;margin:10px 0;padding:8px 12px;overflow-wrap:anywhere}small{color:#8fa398}b{font-weight:600}
button,input{font:inherit;color:inherit;background:#1d2a24;border:1px solid #3d5247;border-radius:8px;padding:10px 14px;margin:4px 0;max-width:100%;box-sizing:border-box}
.yes{background:#245c3b}.no{background:#6b2f2a}"""


def read():
    with open(PENDING, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def plain(text):
    """Pseudonyms read as ordinary names; URL1 and the like keep their brackets."""
    return MARK.sub(lambda m: m[0] if THING.fullmatch(m[1]) else m[1], text)


def mask(word, name):
    """Replace one more word in the pending text and remember it in the map. Labels stay whole."""
    word, name = word.strip(), name.strip()
    if not word or re.search(r"[\t\r\n〔〕]", word + name):
        return "使えない語です（空、または 〔〕 を含む）"
    lines, hits = [], 0
    known = open(MAP, encoding="utf-8").read() if os.path.exists(MAP) else ""
    label = f"〔{name}〕" if name else f"〔追加{known.count('〔追加') + 1}〕"
    for line in read().splitlines():
        cells = line.split("\t", 4)
        parts = re.split(r"(〔[^〔〕]*〕)", cells[4])
        for i in range(0, len(parts), 2):
            parts[i], n = re.subn(re.escape(word), lambda m: label, parts[i], flags=re.I)
            hits += n
        lines.append("\t".join(cells[:4] + ["".join(parts)]))
    if not hits:
        return "本文に見つかりません。画面から写して貼ってください"
    write(PENDING, "\n".join(lines) + "\n")
    write(MAP, known + f"{label}\t{word}\n")
    return f"{hits} か所を伏せました"


def page(note):
    color = lambda s: MARK.sub(lambda m: f"<i>{m[0] if THING.fullmatch(m[1]) else m[1]}</i>", s)
    rows = []
    for line in read().splitlines():
        number, at, reply, who, text = (html.escape(c) for c in line.split("\t", 4))
        rows.append(f"<article><small>{number}　{at.replace('T', ' ')}{'　↩ ' + reply if reply else ''}</small><br><b>{color(who)}</b><br>{color(text)}</article>")
    form = lambda act, label, css: f'<form method="post"><input type="hidden" name="act" value="{act}"><button class="{css}">{label}</button></form>'
    return (f"<h1>伏せ漏れの確認（{len(rows)} 件）</h1><p>{html.escape(note)}</p><p><i>緑の字</i>は仮名です。<b>緑でない名前があれば、伏せ漏れです。</b></p><p>名前・あだ名・社内用語・見せられない話が残っていないか、読んでください。</p>"
            + "".join(rows)
            + '<form method="post"><input type="hidden" name="act" value="mask"><input name="word" placeholder="伏せ漏れの語" autocomplete="off" aria-label="伏せ漏れの語"> <input name="name" placeholder="仮名（例: 剛田。空でもよい）" autocomplete="off" aria-label="仮名"> <button>この語を伏せる</button></form>'
            + form("approve", "承認する（AI が読んでよい）", "yes") + form("discard", "破棄する", "no"))


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 20

    def answer(self, status, body, location=None):
        data = ('<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>確認</title><style>'
                + STYLE + "</style>" + body).encode()
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"), ("Referrer-Policy", "same-origin"),
                     ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        ok = (ipaddress.ip_address(self.client_address[0]) in NETWORK.network
              and secrets.compare_digest(urllib.parse.urlsplit(self.path).path.encode(), SECRET.encode()))
        if not ok:
            self.answer(404, "<p>ありません</p>")
        return ok

    def do_GET(self):
        if self.allowed():
            with LOCK:
                note = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("n", [""])[0]
                self.answer(200, "<p>もう終わりました。この画面は閉じてかまいません。</p>" if result else page(note))

    def do_POST(self):
        if not self.allowed():
            return
        size = self.headers.get("Content-Length", "")
        if not size.isdigit() or int(size) > 4000:
            self.answer(400, "<p>送られた内容が大きすぎます</p>")
            return
        form = urllib.parse.parse_qs(self.rfile.read(int(size)).decode("utf-8", "replace"))
        act = form.get("act", [""])[0]
        with LOCK:
            if result:
                self.answer(200, "<p>もう終わりました。</p>")
            elif act == "mask":
                self.answer(303, "", SECRET + "?" + urllib.parse.urlencode({"n": mask(form.get("word", [""])[0], form.get("name", [""])[0])}))
            elif act == "approve":
                target = os.path.join(DIR, time.strftime("approved_%Y%m%dT%H%M%S.tsv"))
                write(target, "# 名前はすべて仮名\n" + plain(read()))
                os.remove(PENDING)
                result.append(target)
                self.answer(200, "<h1>承認しました</h1><p>この画面は閉じてかまいません。</p>")
            elif act == "discard":
                os.remove(PENDING)
                result.append("")
                self.answer(200, "<h1>破棄しました</h1><p>伏せた文は消しました。</p>")
            else:
                self.answer(400, "<p>分からない操作です</p>")
        if result:
            threading.Thread(target=self.server.shutdown).start()

    def log_message(self, *args):
        pass  # the path is the secret


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer looks the address up in DNS here, which can hang for a LAN address.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


server = Server((str(NETWORK.ip), PORT), Handler)
timer = threading.Timer(MINUTES * 60, server.shutdown)
timer.daemon = True
timer.start()
print(f"Open on the phone, on the same Wi-Fi: http://{NETWORK.ip}:{PORT}{SECRET}", file=sys.stderr, flush=True)
server.serve_forever()
if not result:
    print(f"imc_masked_web_review: nobody decided in {MINUTES} minutes. {PENDING} is kept. Next: run again.", file=sys.stderr)
    sys.exit(3)
if not result[0]:
    print("imc_masked_web_review: discarded.", file=sys.stderr)
    sys.exit(2)
print(result[0])
print("imc_masked_web_review: approved. Next: the AI may read the file above.", file=sys.stderr)
