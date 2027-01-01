"""A page about the health of the box, for whoever helps.

The TV shows a QR code; the phone opens the report, to read, copy or
save it. Nothing leaves the home by itself. Passwords, keys, addresses
of playlists and servers, names of networks are taken out: the page
must be safe to paste in a public question."""
import platform
import re
import secrets
import time
import urllib.parse
from pathlib import Path

from . import device

LIFE = 900  # seconds during which the address works
RULES = [  # the order matters
    (re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s\"'<>)\]}]+"), "<address>"),
    (re.compile(r"(?i)\b([0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b"), "<mac>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<mail>"),
    (re.compile(r"(?i)((?:pass(?:word|wd)?|token|api_?key|secret|psk|pin|"
                r"authorization|cookie|sid|username|user)"
                r"[\"']?\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"),
     r"\1<hidden>"),
    (re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    (re.compile(r"(?i)\b(?:fe80:[0-9a-f:]+|"
                r"[0-9a-f]{1,4}(?::[0-9a-f]{0,4}){3,7})"), "<ip>"),
    (re.compile(r"\b(?=[\w-]*\d)(?=[\w-]*[A-Za-z])[\w-]{28,}\b"), "<key>")]


def private_words(core):
    """What only this home knows, wherever it is written."""
    found = []

    def walk(value):
        if isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, str):
            found.append(value)
    walk(core.state.secrets)
    walk([core.state.data.get(k, []) for k in (
        "playlists", "cameras", "guide", "urls")])
    # A server is also named without the rest of its address.
    found += [urllib.parse.urlsplit(f).hostname or "" for f in list(found)
              if "://" in f]
    found += [n["ssid"] for n in core.wifi_cache]
    found += [n["name"] for n in device.network_status()
              if n["type"] != "ethernet"]
    found += [p["name"] for p in core.state.profiles
              if p["name"] != "PlumeTV"]
    place = core.state.settings["weatherPlace"]
    if place:
        found.append(place["name"])
    return sorted({f for f in found if len(f) > 3}, key=len, reverse=True)


def redact(text, words=()):
    for word in words:
        text = text.replace(word, "<hidden>")
    for rule, instead in RULES:
        text = rule.sub(instead, text)
    return text


def command(*cmd, limit=6000, timeout=15):
    _, out = device.run(list(cmd), timeout)
    return out[-limit:] or "-"


def memory():
    lines = device.read_text("/proc/meminfo").splitlines()
    return ", ".join(" ".join(x.split()) for x in lines if x.startswith(
        ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")))


def heat():
    """Temperature, and the alarms of a weak power supply."""
    raw = device.read_text("/sys/class/thermal/thermal_zone0/temp").strip()
    bits = [f"{int(raw) / 1000:.0f} °C"] if raw.isdigit() else []
    ok, out = device.run(["vcgencmd", "get_throttled"], 5)
    if ok and "=" in out:
        flags = int(out.split("=")[1], 16)
        for bit, text in ((0, "power supply too weak now"),
                          (16, "power supply was too weak"),
                          (2, "slowed down now"), (18, "was slowed down"),
                          (3, "hot now"), (19, "was hot")):
            if flags >> bit & 1:
                bits.append(text)
        if not flags:
            bits.append("power supply good")
    return ", ".join(bits) or "-"


def speeds(core):
    """What was measured on this very box."""
    out = []
    for name, (last, total, worst, count) in sorted(core.marks.items()):
        out.append(f"{name}: last {last:.2f} s, average "
                   f"{total / count:.2f} s, worst {worst:.2f} s ({count})")
    return "\n".join(out) or "-"


def build(core):
    s, state = core.state.settings, core.state
    used, total = device.disk_usage(state.dir)
    shown = {k: v for k, v in s.items() if k not in (
        "weatherPlace", "wallpaperUrl", "aiEndpoint")}
    accounts = [k for k in state.secrets if not k.startswith("pin")
                and k not in ("phones", "parental")]
    parts = [
        ("box", "\n".join([
            f"PlumeTV {core.ota.current_version()} · {core.boot_model()} · "
            f"{platform.machine()} · Linux {platform.release()}",
            time.strftime("%Y-%m-%d %H:%M %z") + " · up " + device.read_text(
                "/proc/uptime").split(".")[0] + " s",
            heat(), memory(),
            f"storage {used / 1e9:.1f} / {total / 1e9:.1f} GB",
            f"system packages: {core.provision_note()}"])),
        ("speed measured here", speeds(core)),
        ("sound", "\n".join(device.sound_report() + [
            f"output: {k['name']}" for k in device.audio_sinks()])),
        ("picture", "\n".join([
            "modes: " + " ".join(device.display_modes()[:12]),
            "player: " + (core.video_engine() if state.light else "mpv"),
            "cards: " + " ".join(sorted(p.name for p in Path(
                "/sys/class/drm").glob("card*"))) if Path(
                    "/sys/class/drm").is_dir() else ""])),
        ("network", "\n".join(f"{n['type']}: connected"
                              for n in device.network_status())
         or "not connected"),
        ("apps", " ".join(sorted(core.store.registry)) + "\naccounts: "
         + (" ".join(accounts) or "-") + f"\nchannels: {len(core.channels)}"),
        ("settings", " ".join(f"{k}={v}" for k, v in shown.items())),
        ("services that failed", command(
            "systemctl", "--failed", "--no-legend", "--plain")),
        ("journal", command("journalctl", "-b", "-n", "250", "--no-pager",
                            "-o", "short-monotonic", "-u", "plumetv-*",
                            limit=24000)),
        ("errors of the system", command(
            "journalctl", "-b", "-p", "3", "-n", "40", "--no-pager", "-o",
            "cat"))]
    kodi = core.home / ".kodi/temp/kodi.log"
    if kodi.is_file():
        bad = [line for line in kodi.read_text("utf-8", "replace")
               .splitlines() if re.search(r" (error|warning) ", line)]
        parts.append(("kodi", "\n".join(bad[-60:]) or "no error"))
    text = "\n\n".join(f"== {name} ==\n{body}" for name, body in parts)
    return redact(text, private_words(core)) + "\n"


class Report:
    """The last one made, and the secret address where it is read."""

    def __init__(self, core):
        self.core = core
        self.token, self.at, self.text = "", 0, ""

    def make(self):
        self.text = build(self.core)
        self.token, self.at = secrets.token_urlsafe(9), time.time()
        return self.text

    @property
    def alive(self):
        return bool(self.token) and time.time() - self.at < LIFE

    def read(self, token):
        """The text, or None for a wrong or an old address."""
        if self.alive and secrets.compare_digest(
                token.encode(), self.token.encode()):
            return self.text
        return None

    @property
    def url(self):
        host = device.lan_address()
        return f"http://{host}:8090/report/{self.token}" \
            if host and self.alive else ""
