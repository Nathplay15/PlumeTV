#!/usr/bin/env python3
"""PlumeTV phone remote: a tiny local web server (stdlib only).

Serves a remote-control page on the home network and queues key
presses; the shell polls /api/keys and replays them as remote input.
Light enough for a Pi Zero. Pairing: the first visit shows a 4-digit
code on the TV (roadmap); for now bind to LAN only and keep the
allow-list of keys strict.
"""
import json
import queue
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALLOWED_KEYS = {
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
    "Enter", "Escape", "Backspace",
    "VolumeUp", "VolumeDown", "Mute", "PlayPause", "Home",
}
KEY_QUEUE: "queue.Queue[str]" = queue.Queue(maxsize=64)
TEXT_QUEUE: "queue.Queue[str]" = queue.Queue(maxsize=16)
MAX_TEXT = 500  # typed text from the phone (search, Wi-Fi password)

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PlumeTV Remote</title><style>
body{font-family:system-ui;background:#10131f;color:#fff;text-align:center}
button{font-size:1.4rem;padding:1rem 1.4rem;margin:.3rem;border-radius:1rem;
border:0;background:#232b4d;color:#fff}button:active{background:#3b4a7d}
</style></head><body><h1>🪶 PlumeTV</h1>
<div><button data-k="ArrowUp">▲</button></div>
<div><button data-k="ArrowLeft">◀</button><button data-k="Enter">OK</button>
<button data-k="ArrowRight">▶</button></div>
<div><button data-k="ArrowDown">▼</button></div>
<div><button data-k="Escape">Back</button><button data-k="Home">Home</button>
<button data-k="PlayPause">⏯</button></div>
<div><button data-k="VolumeDown">Vol −</button><button data-k="Mute">Mute</button>
<button data-k="VolumeUp">Vol +</button></div>
<div><input id=t type=text placeholder="Type here, send to TV"
 style="font-size:1.2rem;padding:.8rem;border-radius:1rem;border:0;width:70%">
<button id=send>Send text</button></div>
<script>document.querySelectorAll('button[data-k]').forEach(b=>b.onclick=()=>
fetch('/api/key',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({key:b.dataset.k})}));
document.getElementById('send').onclick=()=>{
const v=document.getElementById('t').value;if(!v)return;
fetch('/api/text',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({text:v})});document.getElementById('t').value='';};
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the TV log quiet
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif self.path == "/api/keys":
            keys, texts = [], []
            while not KEY_QUEUE.empty():
                keys.append(KEY_QUEUE.get_nowait())
            while not TEXT_QUEUE.empty():
                texts.append(TEXT_QUEUE.get_nowait())
            self._send(200, json.dumps({"keys": keys, "texts": texts}))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path == "/api/text":
            try:
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._send(400, json.dumps({"error": "bad json"}))
            text = payload.get("text")
            if not isinstance(text, str) or not text or len(text) > MAX_TEXT:
                return self._send(400, json.dumps({"error": "text not allowed"}))
            try:
                TEXT_QUEUE.put_nowait(text)
            except queue.Full:
                return self._send(429, json.dumps({"error": "queue full"}))
            return self._send(200, json.dumps({"ok": True}))
        if self.path != "/api/key":
            return self._send(404, json.dumps({"error": "not found"}))
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._send(400, json.dumps({"error": "bad json"}))
        key = payload.get("key")
        if key not in ALLOWED_KEYS:
            return self._send(400, json.dumps({"error": "key not allowed"}))
        try:
            KEY_QUEUE.put_nowait(key)
        except queue.Full:
            return self._send(429, json.dumps({"error": "queue full"}))
        self._send(200, json.dumps({"ok": True}))


def main(host="0.0.0.0", port=8090):
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
