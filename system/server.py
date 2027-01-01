"""HTTP front of the core: TV interface (loopback) and phone remote."""
import hashlib
import io
import json
import mimetypes
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import content, device, spotify
from .actions import is_lan

mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("text/javascript", ".js")
MAX_BODY = 200_000


class Images:
    """Thumbnails, resized photos, remote covers and service logos."""

    def __init__(self, core):
        self.core = core
        self.cache = core.state.dir / "images"
        self.lock = threading.Semaphore(1 if core.state.light else 3)
        self.missing = {}

    def resized(self, data, width, height):
        from PIL import Image, ImageOps
        with Image.open(data) as im:
            if im.width * im.height > 120_000_000:
                raise ValueError("image too large")
            im.draft("RGB", (width, height))  # fast JPEG downscale
            im = ImageOps.exif_transpose(im)
            im.thumbnail((width, height))
            alpha = im.mode in ("RGBA", "LA", "P")
            out = io.BytesIO()
            im.convert("RGBA" if alpha else "RGB").save(
                out, "PNG" if alpha else "JPEG", quality=82)
        return out.getvalue()

    def cached(self, key, make):
        name = self.cache / hashlib.sha1(key.encode()).hexdigest()
        if name.exists():
            return name.read_bytes()
        if time.time() - self.missing.get(key, 0) < 600:
            return None
        with self.lock:
            try:
                data = make()
            except Exception:  # unreadable picture: remember, show icon
                self.missing[key] = time.time()
                return None
        self.cache.mkdir(parents=True, exist_ok=True)
        self.trim()
        tmp = name.with_suffix(f".{secrets.token_hex(3)}")
        tmp.write_bytes(data)
        tmp.replace(name)
        return data

    def trim(self, limit=1500):
        files = list(self.cache.iterdir())
        if len(files) > limit:
            files.sort(key=lambda p: p.stat().st_mtime)
            for old in files[:limit // 3]:
                old.unlink(missing_ok=True)

    def local(self, path, width, height):
        real = self.core.media_path(path)
        if real.suffix.lower() not in content.IMAGE:
            return None
        stamp = real.stat().st_mtime
        return self.cached(f"{real}:{stamp}:{width}", lambda: self.resized(
            real, width, height))

    def fetch(self, url, timeout=8):
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 PlumeTV"})
        with self.core.opener(req, timeout=timeout) as resp:
            return resp.read(12_000_000)

    def remote(self, url, width, height):
        if not url.startswith(("http://", "https://")):
            return None
        key = re.sub(r"(api_key|X-Plex-Token)=[^&]+", "", url)
        return self.cached(f"{key}:{width}", lambda: self.resized(
            io.BytesIO(self.fetch(url)), width, height))

    def logo(self, app_id):
        app = self.core.store.catalog.get(app_id)
        bundled = self.core.state.root / f"catalog/logos/{app_id}.png"
        if bundled.exists():
            return bundled.read_bytes()
        if not app or app["type"] != "web":
            return None
        return self.cached(f"logo:{app_id}", lambda: self.site_icon(
            app["install"]["url"]))

    def site_icon(self, url):
        """The service's own touch icon, from its own website."""
        page = self.fetch(url).decode("utf-8", "replace")
        links = re.findall(r"<link\b[^>]*apple-touch-icon[^>]*>", page, re.I)
        hrefs = [m.group(1) for m in (re.search(
            r"href=[\"']([^\"']+)", tag) for tag in links) if m]
        for href in [*reversed(hrefs), "/apple-touch-icon.png"]:
            try:
                return self.resized(io.BytesIO(self.fetch(
                    urllib.parse.urljoin(url, href.replace("&amp;", "&")))),
                    256, 256)
            except Exception:
                continue
        raise ValueError("no icon")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    core = images = None

    def log_message(self, *args):
        pass

    def reply(self, code, body=b"", ctype="application/json", **headers):
        if isinstance(body, (dict, list)):
            body = content.dump(body)
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        headers.setdefault("Cache_Control", "no-store")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("too large")
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data

    def do_GET(self):
        self.handle_safely(self.get)

    def do_POST(self):
        self.handle_safely(self.post)

    def handle_safely(self, method):
        try:
            url = urllib.parse.urlsplit(self.path)
            method(urllib.parse.unquote(url.path),
                   dict(urllib.parse.parse_qsl(url.query)))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (ValueError, OSError) as exc:
            self.close_connection = True
            self.reply(400, {"error": str(exc)[:200]})


class TvHandler(Handler):
    """Interface API. A page opened in the TV browser must not be able
    to drive it: Host is checked (DNS rebinding), cross-site requests
    are refused, and the API needs a header only same-origin code can
    send."""

    def allowed(self, api):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        if self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            # Embedding is refused; navigating to the interface is fine.
            return not api and self.headers.get("Sec-Fetch-Dest") == \
                "document"
        return not api or self.headers.get("X-PlumeTV") == "1"

    def get(self, path, query):
        core = self.core
        if path == "/api/health":  # read by the update watchdog
            return self.reply(200, {"ui": time.time() - core.last_beat < 60})
        if not self.allowed(path.startswith("/api/")):
            return self.reply(403, {"error": "forbidden"})
        if path == "/api/boot":
            return self.reply(200, core.boot())
        if path == "/api/screen":
            return self.reply(200, core.screen(query.get("path", "home")))
        if path == "/api/events":
            if not core.last_beat:
                up = float(device.read_text("/proc/uptime").split()[0] or 0)
                if up < 600:  # not when only the service restarts
                    core.mark("start, from the power to the interface", up)
            core.last_beat = time.time()
            if query.get("draw"):
                core.mark("slowest picture of the interface",
                          float(query["draw"]) / 1000)
            return self.reply(200, core.wait_events(
                int(query.get("since", 0))))
        small = core.state.light
        size = (int(query.get("w", 0)) or (1280 if small else 1920),
                int(query.get("h", 0)) or (720 if small else 1080))
        if path == "/thumb":
            return self.image(self.images.local(query["path"], 480, 360))
        if path == "/photo":
            return self.image(self.images.local(query["path"], *size))
        if path == "/img":
            return self.image(self.images.remote(query["u"], *size))
        if path.startswith("/logo/"):
            return self.image(self.images.logo(Path(path).stem))
        if path == "/qr.png":
            return self.image(qr(core.remote_url()))
        if path == "/qr-wifi.png" and core.hotspot:
            return self.image(qr("WIFI:T:WPA;S:{ssid};P:{password};;".format(
                **core.hotspot)))
        if path == "/qr-page.png":  # v=: another one for another address
            return self.image(qr({"spotify": spotify.KEY_PAGE, "report":
                                  core.report.url}.get(query["name"])))
        return self.static(path)

    def post(self, path, query):
        if not self.allowed(True):
            return self.reply(403, {"error": "forbidden"})
        data = self.body()
        if path == "/api/action":
            return self.reply(200, self.core.action(
                str(data.get("action")), data.get("args") or {}))
        if path == "/api/session":
            self.core.session_event(data)
            return self.reply(200, {})
        if path == "/api/overlay":
            self.core.overlay_event(data)
            return self.reply(200, {})
        return self.reply(404, {"error": "not found"})

    def image(self, data):
        if not data:
            return self.reply(404, {"error": "no image"},
                              Cache_Control="max-age=60")
        ctype = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
        return self.reply(200, data, ctype, Cache_Control="max-age=86400")

    def static(self, path):
        base = self.core.state.root / "shell"
        rel = path.lstrip("/") or "index.html"
        target = (base / rel).resolve()
        if not target.is_relative_to(base.resolve()) or \
                not target.is_file():
            return self.reply(404, {"error": "not found"})
        ctype = mimetypes.guess_type(target.name)[0] or \
            "application/octet-stream"
        if ctype.startswith("text/"):
            ctype += "; charset=utf-8"
        fixed = target.suffix in (".woff2", ".svg", ".png", ".jpg", ".ttf")
        return self.reply(200, target.read_bytes(), ctype, Cache_Control=(
            "max-age=86400" if fixed else "no-cache"))


def qr(text):
    if not text:
        return None
    import subprocess
    try:
        return subprocess.run(["qrencode", "-t", "PNG", "-s", "12", "-m", "2",
                               "-o", "-", text], capture_output=True,
                              timeout=8).stdout or None
    except (OSError, subprocess.TimeoutExpired):
        return None


class RemoteHandler(Handler):
    """Phone remote. Home network only, paired with the 6-digit code
    displayed on the TV; five wrong codes change the code."""
    tokens: dict = {}
    failures = 0
    guard = threading.Lock()
    KEYS = {"up", "down", "left", "right", "ok", "back", "home", "menu",
            "volup", "voldown", "mute", "play", "search"}

    def usable(self):
        return self.core.state.settings["remoteServer"] and \
            is_lan(self.client_address[0])

    def paired(self):
        jar = SimpleCookie(self.headers.get("Cookie") or "")
        token = jar["plume"].value if "plume" in jar else ""
        saved = self.core.state.secrets.get("phones", [])
        return hashlib.sha256(token.encode()).hexdigest() in saved

    def read_report(self, token):
        """Only on the home network, with the address of the QR code,
        during a quarter of an hour."""
        text = self.core.report.read(token) if is_lan(
            self.client_address[0]) else None
        if text is None:
            time.sleep(.5)
            return self.reply(404, {"error": "not found"})
        t = self.core.state.t
        page = (self.core.state.root / "shell/report.html").read_text("utf-8")
        words = {k: t(k) for k in ("report", "report_phone", "copy",
                                   "copied", "download")}
        return self.html(page, {**words, "text": text}, " blob:")

    def html(self, page, words, more=""):
        return self.reply(200, page.replace("/*STRINGS*/{}", json.dumps(
            words).replace("<", "\\u003c")), "text/html; charset=utf-8",
            Referrer_Policy="no-referrer", Content_Security_Policy=(
                f"default-src 'self'{more}; style-src 'unsafe-inline'; "
                "script-src 'unsafe-inline'; frame-ancestors 'none'"))

    def get(self, path, query):
        if path.startswith("/report/"):
            return self.read_report(path[8:])
        if not self.usable():
            return self.reply(403, {"error": "off"})
        if path == "/api/typing":
            if not self.paired():
                return self.reply(401, {"error": "pair first"})
            return self.reply(200, self.core.wanted_text() or {})
        if path != "/":
            return self.reply(404, {"error": "not found"})
        t = self.core.state.t
        page = (self.core.state.root / "shell/remote.html").read_text("utf-8")
        words = {k: t(k) for k in ("phone_remote", "code", "send_text",
                                   "next", "wrong_pin", "search",
                                   "enter_code", "type_here", "speak",
                                   "speak_keyboard", "listening")}
        return self.html(page, words)

    def notify(self):
        """Home Assistant: a message, the camera of the door."""
        key = self.core.state.secrets.get("notify")
        data = self.body()
        if not key or not is_lan(self.client_address[0]) or \
                not secrets.compare_digest(str(data.get("key") or "")
                                           .encode(), key.encode()):
            time.sleep(1)
            return self.reply(403, {"error": "wrong key"})
        return self.reply(200, {"ok": self.core.notice(data)})

    def post(self, path, query):
        if path == "/api/notify":
            return self.notify()
        if not self.usable():
            return self.reply(403, {"error": "off"})
        # JSON content type forces a CORS preflight: no cross-site post.
        if "application/json" not in (self.headers.get("Content-Type") or ""):
            return self.reply(415, {"error": "json only"})
        data, core = self.body(), self.core
        if path == "/api/pair":
            return self.pair(str(data.get("code") or ""))
        if not self.paired():
            return self.reply(401, {"error": "pair first"})
        core.last_phone = True
        if path == "/api/key" and data.get("key") in self.KEYS:
            if core.inputs:
                core.inputs.tap(data["key"])
            else:
                core.emit("key", key=data["key"])
            return self.reply(200, {"ok": True})
        if path == "/api/text" and isinstance(data.get("text"), str):
            text = data["text"][:500]
            if core.running and core.inputs:
                core.inputs.type_text(text)
                if data.get("enter") is True:
                    core.inputs.press_combo("enter")
            else:
                core.emit("text", text=text, enter=data.get("enter") is True)
            return self.reply(200, {"ok": True})
        if path == "/api/voice" and isinstance(data.get("text"), str) and \
                data["text"].strip():
            return self.reply(200, {"ok": True, "did": core.hear(
                data["text"][:200])})
        return self.reply(400, {"error": "bad request"})

    def pair(self, code):
        cls, core = RemoteHandler, self.core
        with cls.guard:
            if not secrets.compare_digest(code.encode(),
                                          core.pair_code.encode()):
                cls.failures += 1
                if cls.failures >= 5:
                    cls.failures = 0
                    core.pair_code = f"{secrets.randbelow(10**6):06d}"
                    core.emit("refresh")
                time.sleep(1)
                return self.reply(403, {"error": "wrong code"})
            cls.failures = 0
            token = secrets.token_urlsafe(24)
            phones = core.state.secrets.get("phones", [])
            core.state.set_secret("phones", [*phones, hashlib.sha256(
                token.encode()).hexdigest()][-20:])
        core.toast(core.state.t("phone_paired"), "phone")
        return self.reply(200, {"ok": True}, Set_Cookie=(
            f"plume={token}; Path=/; Max-Age=31536000; HttpOnly; "
            "SameSite=Strict"))


class DualStack(ThreadingHTTPServer):
    daemon_threads = True


class CaptiveHandler(Handler):
    """While the box shares its own Wi-Fi, phones that check for the
    internet are sent to the remote page, which opens by itself."""

    def get(self, path, query):
        if not self.core.hotspot:
            return self.reply(404, {"error": "off"})
        return self.reply(302, Location=self.core.remote_url())

    def post(self, path, query):
        return self.reply(404, {"error": "off"})


def serve_captive(core):
    if getattr(core, "captive", None):
        return
    try:
        core.captive = make_server(core, ("0.0.0.0", 80), CaptiveHandler)
    except OSError as exc:  # the QR code still works
        print(f"captive page: {exc}", flush=True)
        return
    threading.Thread(target=core.captive.serve_forever, daemon=True).start()


def make_server(core, address, handler):
    bound = type(handler.__name__, (handler,), {
        "core": core, "images": Images(core)})
    return DualStack(address, bound)


def serve(core, host="127.0.0.1", port=8080, remote_port=8090):
    remote = make_server(core, ("0.0.0.0", remote_port), RemoteHandler)
    threading.Thread(target=remote.serve_forever, daemon=True).start()
    make_server(core, (host, port), TvHandler).serve_forever()


