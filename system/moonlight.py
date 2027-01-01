"""Games of a PC on the TV, with Moonlight (the open client of Sunshine
and GeForce Experience) and a pad.

Its own windows are made for a desktop. PlumeTV only uses its commands
(pair, list, stream), and shows the PCs and the games itself."""
import os
import re
import secrets
import signal
import subprocess
import time
import urllib.parse

from . import device
from .widgets import act, ask, go, item, row, screen

CONF = ".config/Moonlight Game Streaming Project/Moonlight.conf"
MODES = {"720-60": ("--720", "60"), "1080-30": ("--1080", "30"),
         "1080-60": ("--1080", "60"), "4k-60": ("--4K", "60")}
# No window, for the commands that only answer with text.
HIDDEN = ["env", "QT_QPA_PLATFORM=offscreen", "QT_QUICK_BACKEND=software"]


def parse_browse(text, kind):
    """avahi-browse -rpt: {address: name} of this kind of service."""
    found = {}
    for line in text.splitlines():
        part = line.split(";")
        if part[0] == "=" and len(part) > 8 and part[2] == "IPv4" and \
                part[4] == kind:
            name = re.sub(r"\\(\d{3})", lambda m: chr(int(m[1])), part[3])
            found[part[7]] = name
    return found


def browse(kind):
    """Machines of this home that announce a service."""
    _, out = device.run(["avahi-browse", "-rpt", kind], 8)
    return parse_browse(out, kind)


def parse_games(text):
    """moonlight list: one name by line."""
    return [line.strip() for line in text.splitlines() if line.strip()][:80]


def paired(conf, host):
    """Moonlight wrote the certificate of this PC."""
    groups = {}
    for line in conf.splitlines():
        m = re.match(r"(\d+)\\(\w+)=(.*)", line)
        if m:
            groups.setdefault(m[1], {})[m[2]] = m[3].strip('"')
    return any(host in (g.get("localaddress"), g.get("manualaddress"),
                        g.get("hostname")) and "BEGIN CERT" in
               g.get("srvcert", "") for g in groups.values())


class Moonlight:
    def __init__(self, core):
        self.core = core
        self.found = {}
        self.games = {}     # host -> (time, names or None when not paired)
        self.pin = None     # {"host", "code"} while a PC waits for it
        self.proc = None

    @property
    def hosts(self):
        kept = self.core.state.data.get("moonlight", {}).get("hosts", {})
        return {**self.found, **kept}

    def look(self):
        self.found = browse("_nvstream._tcp")

    def keep(self, host, name):
        data = self.core.state.data.setdefault("moonlight", {})
        data.setdefault("hosts", {})[host] = name
        self.core.state.save()

    def known(self, host):
        try:
            return paired((self.core.home / CONF).read_text(
                "utf-8", "replace"), host)
        except OSError:
            return False

    def ask_games(self, host):
        ok, out = device.as_user([*HIDDEN, "moonlight-qt", "list", host],
                                 timeout=30)
        self.games[host] = (time.time(), parse_games(out) if ok else None)

    def pair(self, host):
        """The code is ours: shown big on the TV, typed on the PC."""
        code = f"{secrets.randbelow(9000) + 1000}"
        self.pin = {"host": host, "code": code}
        try:
            self.proc = subprocess.Popen(
                ["runuser", "-u", device.USER, "--", *HIDDEN, "moonlight-qt",
                 "pair", host, "--pin", code], start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
            end = time.monotonic() + 180
            while time.monotonic() < end and self.proc.poll() is None and \
                    self.pin and not self.known(host):
                time.sleep(1)
            time.sleep(1)
        finally:
            if self.proc:
                try:
                    os.killpg(self.proc.pid, signal.SIGTERM)
                except OSError:
                    pass
                self.proc.wait(10)
            self.proc = self.pin = None
        if self.known(host):
            self.keep(host, self.hosts.get(host, host))
            self.ask_games(host)

    @property
    def mode(self):
        """What this board decodes without effort, unless chosen."""
        small = self.core.state.light
        return self.core.state.data.get("moonlight", {}).get(
            "mode", "720-60" if small else "1080-60")

    def command(self, host, game):
        size, fps = MODES[self.mode]
        return ["moonlight-qt", "stream", host, game, size, "--fps", fps,
                "--display-mode", "fullscreen", "--no-quit-after"]


def page(core, path, query):
    t, me = core.state.t, core.moonlight
    title = core.app_name("moonlight")
    if core.which("moonlight-qt") is None:
        busy = "install:moonlight" in core.jobs
        return screen(title, [row("", [item(
            t("installing" if busy else "install"),
            None if busy else act("install", id="moonlight"),
            icon="download")], "wide")], refresh=3 if busy else None)
    if path[:1] == ["pc"] and len(path) > 1:
        return pc(core, path[1])
    busy = "moonlight-look" in core.jobs
    if not busy and not me.found and not query.get("seen"):
        core.spawn("moonlight-look", me.look)
        busy = True
    pcs = [item(name, go("app/moonlight/pc/" + urllib.parse.quote(
        host, safe="")), icon="display", id=host, subtitle=host)
        for host, name in me.hosts.items()]
    return screen(title, [row("", pcs + [item(
        t("add_pc"), act("moonlight_add", ask(t("add_pc"),
                                              core.lan_prefix())),
        icon="plus", id="add")], "list")],
        subtitle=t("searching") if busy and not pcs else
        None if pcs else t("moonlight_help"), refresh=3 if not pcs else None)


def pc(core, host):
    t, me = core.state.t, core.moonlight
    name = me.hosts.get(host, host)
    if me.pin and me.pin["host"] == host:
        return screen(name, [row("", [item(t("cancel"), act(
            "moonlight_cancel"), icon="stop")], "wide")], hero={
                "title": me.pin["code"], "icon": "key", "text": t(
                    "moonlight_pin", address=f"https://{host}:47990")},
            refresh=2)
    asked, games = me.games.get(host, (0, None))
    if time.time() - asked > 120 and f"moonlight:{host}" not in core.jobs:
        core.spawn(f"moonlight:{host}", me.ask_games, host)
    busy = f"moonlight:{host}" in core.jobs
    rows = [row(t("games"), [item(g, act("moonlight_play", host=host, game=g),
                                  icon="game", id=f"g:{g}")
                             for g in games or []], "channel")]
    if not games and not busy:
        rows.append(row("", [item(t("pair_pc"), act(
            "moonlight_pair", host=host), icon="link", id="pair")], "wide"))
    if games:
        rows.append(row(t("picture"), [item(
            m.replace("-", "p · ").replace("4kp", "4K") + " fps",
            act("moonlight_mode", mode=m), icon="display", id=m,
            badge="✓" if m == me.mode else None) for m in MODES
            if not (m == "4k-60" and core.state.model not in (
                "pi4", "pi5"))], "wide"))
    return screen(name, rows, subtitle=t("loading") if busy and not games
                  else t("moonlight_quit") if games else t("moonlight_help"),
                  refresh=2 if busy else None)
