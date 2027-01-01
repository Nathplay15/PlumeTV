"""Spotify Connect: the box in the list of devices of the Spotify app.

Done by Spotify Soloist, the official program of Spotify for boards
like the Raspberry Pi. It may not be given away with PlumeTV: the box
fetches it from Spotify, and again every two weeks because each build
stops working after 90 days. It needs a Premium account and a key that
Spotify gives to its owner; that key stays on the box.

Soloist plays, this file talks to it (its local WebSocket) to show the
song, to drive it with the remote and to share one volume."""
import base64
import json
import os
import platform
import shutil
import socket
import struct
import sys
import tarfile
import threading
import time

from . import device

KEY_PAGE = "https://developer.spotify.com/dashboard/soloist"
BUILDS = "https://soloist-builds.spotifycdn.com/soloist_release_{}.tar.gz"
MACHINES = {"aarch64": "arm64", "armv7l": "arm32", "x86_64": "x86_64"}
UNIT = "plumetv-spotify.service"
DATA = "/var/lib/plumetv-spotify"
PORT = 8098
FRESH = 14 * 86400


class Link:
    """The little of WebSocket that a local program needs."""

    def __init__(self, port=PORT, timeout=5):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        self.file = self.sock.makefile("rb")
        if b" 101 " not in self.file.readline():
            raise OSError("not a websocket")
        while self.file.readline().strip():
            pass
        self.sock.settimeout(None)
        self.lock = threading.Lock()

    def frame(self, kind, data):
        mask, size = os.urandom(4), len(data)
        head = bytes([0x80 | kind]) + (
            bytes([0x80 | size]) if size < 126 else
            b"\xfe" + struct.pack(">H", size) if size < 65536 else
            b"\xff" + struct.pack(">Q", size))
        with self.lock:
            self.sock.sendall(head + mask + bytes(
                b ^ mask[n % 4] for n, b in enumerate(data)))

    def send(self, message):
        self.frame(1, json.dumps(message).encode())

    def read(self):
        """The next message, None when the other side leaves."""
        whole = b""
        while True:
            head = self.file.read(2)
            if len(head) < 2:
                return None
            size = head[1] & 127
            if size > 125:
                wide = 2 if size == 126 else 8
                size = int.from_bytes(self.file.read(wide), "big")
            if size > 4_000_000:
                raise OSError("message too large")
            data, kind = self.file.read(size), head[0] & 15
            if kind == 8:
                return None
            if kind == 9:
                self.frame(10, data)
            elif kind in (0, 1, 2):
                whole += data
                if head[0] & 0x80:
                    return json.loads(whole)

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def describe(entity):
    """Title, artist and cover of what Spotify plays."""
    deco = (entity or {}).get("decorations") or {}

    def name(e):
        return (((e or {}).get("entity") or {}).get("decorations") or {}
                ).get("identity", {}).get("name", "")
    covers = {c.get("size"): c.get("url") for c in
              (deco.get("visual_identity") or {}).get("cover") or []}
    return {"title": (deco.get("identity") or {}).get("name", ""),
            "artist": ", ".join(filter(None, map(
                name, deco.get("creators") or []))),
            "album": name(deco.get("parent")),
            "uri": (entity or {}).get("uri", ""),
            "image": covers.get("large") or covers.get("default")
            or next(iter(covers.values()), "")}


class Spotify:
    def __init__(self, core):
        self.core = core
        self.program = core.state.dir / "bin/soloist"
        self.link = None
        self.logged = self.active = self.playing = False
        self.song, self.queue = {}, []
        self.held = 0            # we asked for a pause at that time
        self.began = False

    # -- installed, switched on ------------------------------------------
    @property
    def possible(self):
        """Spotify has no build for the processor of the first Pi Zero."""
        return self.core.state.model != "zero" and \
            platform.machine() in MACHINES

    @property
    def on(self):
        return bool(self.core.state.data.get("spotify"))

    def fetch(self):
        """The current build, from Spotify itself."""
        folder = self.program.parent
        folder.mkdir(parents=True, exist_ok=True)
        pack, fresh = folder / "soloist.tgz", folder / "soloist.new"
        try:
            self.core.ota._download(BUILDS.format(
                MACHINES[platform.machine()]), pack)
            with tarfile.open(pack, "r:gz") as tar:
                inside = tar.getmember("soloist")
                if not inside.isfile() or inside.size > 200_000_000:
                    raise ValueError("unexpected file from Spotify")
                with tar.extractfile(inside) as src, open(fresh, "wb") as out:
                    shutil.copyfileobj(src, out)
            with open(fresh, "rb") as fh:
                if fh.read(4) != b"\x7fELF":
                    raise ValueError("unexpected file from Spotify")
            fresh.chmod(0o755)
            fresh.replace(self.program)
        finally:
            pack.unlink(missing_ok=True)
            fresh.unlink(missing_ok=True)
        self.core.state.data["soloist"] = time.time()
        self.core.state.save()

    def keep_fresh(self):
        """Called every hour: a build that expires must never be seen."""
        age = time.time() - self.core.state.data.get("soloist", 0)
        if self.on and not self.playing and (
                age > FRESH or not self.program.exists()):
            self.fetch()
            device.run(["systemctl", "restart", UNIT], 30)

    def switch_on(self, key):
        """With the key that Spotify gave to the owner of the box."""
        key = "".join(key.split())
        if not 8 <= len(key) <= 4096 or not key.isascii() or \
                not key.isprintable():
            raise ValueError("key")
        if not self.program.exists():
            self.fetch()
        device.service(UNIT, False)  # it must not run meanwhile
        device.run(["install", "-d", "-m", "700", "-o", device.USER, "-g",
                    device.USER, DATA])
        ok, out = device.as_user([str(self.program), "setup-api-key",
                                  "--data-dir", DATA], stdin=key + "\n")
        if not ok:
            raise OSError(out[-120:] or "soloist")
        self.core.state.data["spotify"] = True
        self.core.state.save()
        device.service(UNIT, True)
        self.begin()

    def switch_off(self):
        device.service(UNIT, False)
        self.core.state.data.pop("spotify", None)
        self.core.state.save()
        for folder in (DATA, "/var/cache/plumetv-spotify"):
            shutil.rmtree(folder, ignore_errors=True)  # key and account
        if self.link:
            self.link.close()

    # -- conversation -----------------------------------------------------
    def begin(self):
        if self.on and not self.began:
            self.began = True
            threading.Thread(target=self.follow, daemon=True,
                             name="spotify").start()

    def follow(self):
        while self.on:
            try:
                self.link = Link()
                while (message := self.link.read()) is not None:
                    self.hear(message)
            except (OSError, ValueError) as exc:
                if self.link:
                    print(f"spotify: {exc!r}", file=sys.stderr)
            self.link = None
            if self.logged or self.playing:
                self.logged = self.active = self.playing = False
                self.core.emit("refresh")
            time.sleep(5)
        self.began = False

    def hear(self, m):
        kind, before = m.get("type"), (self.logged, self.active,
                                       self.playing, self.song)
        if kind == "auth_state":
            self.logged = bool(m.get("logged_in"))
            self.active = bool(m.get("is_active"))
        elif kind == "device_changed":
            self.active = bool(m.get("is_active"))
        elif kind == "playback_state":
            self.active = bool(m.get("is_active"))
            self.song = describe(m.get("item"))
            self.status(m.get("status"))
        elif kind == "track_changed":
            self.song = describe(m.get("item"))
        elif kind == "playback_changed":
            self.status(m.get("status"))
        elif kind == "volume_changed" and self.active:
            self.core.volume_from_spotify(int(m.get("volume") or 0))
        elif kind == "queue_changed":
            self.queue = [describe(q.get("item")) for q in
                          (m.get("upcoming") or [])[:10]]
        elif kind == "error":
            print(f"spotify: {m.get('message')}", file=sys.stderr)
        now = (self.logged, self.active, self.playing, self.song)
        if now != before:
            if self.playing and self.song.get("title") and \
                    self.song != before[3]:
                self.core.toast(" · ".join(filter(None, (
                    self.song["title"], self.song["artist"]))), "music")
            self.core.emit("refresh")

    def status(self, text):
        self.playing = text in ("playing", "buffering") and self.active
        if self.playing and time.time() - self.held > 4:
            # Somebody chose the TV on a phone: one sound at a time.
            self.core.make_room()

    def send(self, command, **fields):
        if not self.link:
            return False
        try:
            self.link.send({"type": "command", "command": command, **fields})
            return True
        except OSError:
            return False

    def pause(self):
        """A film or the radio starts here."""
        if self.playing:
            self.held = time.time()
            self.playing = False
            self.send("pause")

    def toggle(self):
        if not self.playing:
            self.core.make_room()
        return self.send("pause" if self.playing else "play")


def player_row(core):
    """The song, for the home screen."""
    from .widgets import go, item
    here = core.spotify
    if not (here.active and here.song.get("title")):
        return []
    return [item(here.song["title"], go("app/spotify-connect"),
                 id="spotify-now", icon="music",
                 subtitle=here.song["artist"] or "Spotify")]


def page(core, path, query):
    from .widgets import act, ask, go, item, row, screen
    t, me = core.state.t, core.spotify
    title = "Spotify Connect"
    logo = {"image": "/logo/spotify-connect.png", "color": "#1db954"}
    if not me.possible:
        return screen(title, [row("", [item(t("home"), go("home"),
                                            icon="home")], "wide")],
                      hero={"title": title, "text": t("spotify_zero"),
                            **logo})
    busy = "spotify" in core.jobs
    if not me.on or path[:1] == ["key"]:
        buttons = [item(t("installing") if busy else t("spotify_key"),
                        None if busy else act("spotify_key", ask(
                            t("spotify_key"))), icon="key", id="key")]
        return screen(title, [row("", buttons, "wide")], hero={
            "title": title, "text": t("spotify_steps"), "poster": True,
            "plain": True, "image": "/qr-page.png?name=spotify"},
            refresh=3 if busy else None)
    manage = row(t("system"), [
        item(t("spotify_key"), go("app/spotify-connect/key"), icon="key",
             id="key"),
        item(t("off"), act("spotify_off", confirm=f"Spotify · {t('off')} ?"),
             icon="power", id="off")], "wide")
    if not (me.active and me.song.get("title")):
        return screen(title, [manage], hero={
            "title": t("spotify_ready"), "text": t("spotify_choose") if
            me.link else t("loading"), **logo},
            refresh=None if me.link else 3)
    song = me.song
    drive = [item(t("previous"), act("spotify", command="skip_prev"),
                  icon="back", id="prev"),
             item(t("pause" if me.playing else "play"),
                  act("spotify", command="toggle"), id="toggle",
                  icon="pause" if me.playing else "play"),
             item(t("next"), act("spotify", command="skip_next"),
                  icon="next", id="next")]
    return screen(title, [row("", drive, "wide"), row(t("up_next"), [item(
        q["title"], None, image=q["image"], icon="music",
        subtitle=q["artist"], id=f"q{n}") for n, q in enumerate(me.queue)
        if q["title"]], "square"), manage], focus="toggle", hero={
            "title": song["title"], "subtitle": song["artist"],
            "text": song["album"], "image": song["image"], "plain": True,
            "poster": True, "icon": "music"})
