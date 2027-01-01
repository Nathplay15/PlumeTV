"""Live TV: M3U playlists, XMLTV guide (SQLite, streamed so a 100 MB
guide fits a Pi Zero), catch-up URLs and scheduled recordings."""
import contextlib
import gzip
import json
import re
import sqlite3
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from .widgets import fold

ATTR = re.compile(r'([\w-]+)="([^"]*)"')


def parse_m3u(text):
    """Return (channels, guide_url)."""
    channels, guide, info = [], "", None
    for raw in text.lstrip("\ufeff").splitlines():
        line = raw.strip()
        if line.startswith("#EXTM3U"):
            attrs = dict(ATTR.findall(line))
            guide = attrs.get("x-tvg-url") or attrs.get("url-tvg") or ""
        elif line.startswith("#EXTINF"):
            attrs = dict(ATTR.findall(line))
            # The name follows the first comma outside quotes.
            name = re.sub(r'"[^"]*"', '""', line)
            name = name.split(",", 1)[1].strip() if "," in name else ""
            info = {"name": name or attrs.get("tvg-name") or "TV",
                    "tvg": attrs.get("tvg-id", ""),
                    "logo": attrs.get("tvg-logo", ""),
                    "group": attrs.get("group-title", ""),
                    "catchup": attrs.get("catchup")
                    or attrs.get("catchup-type") or "",
                    "days": attrs.get("catchup-days", ""),
                    "source": attrs.get("catchup-source", "")}
        elif line.startswith("#EXTGRP:") and info:
            info["group"] = info["group"] or line[8:].strip()
        elif line and not line.startswith("#"):
            info = info or {"name": line.rsplit("/", 1)[-1], "tvg": "",
                            "logo": "", "group": "", "catchup": "",
                            "days": "", "source": ""}
            channels.append({**info, "url": line,
                             "id": info["tvg"] or info["name"]})
            info = None
    return channels, guide.split(",")[0].strip()


def free_channels(path, country, language, group):
    """Channels that their broadcaster streams freely: no list to find,
    no address to type."""
    data = json.loads(path.read_text("utf-8"))
    out = {}
    for c in data["countries"].get(country, []) + \
            data["languages"].get(language, []):
        out.setdefault(c["name"], {
            "name": c["name"], "url": c["url"], "logo": c.get("logo", ""),
            "id": f"free:{c['name']}", "group": group, "tvg": "",
            "catchup": "", "days": "", "source": ""})
    return list(out.values())


def parse_time(text):
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", text or "")
    if not m:
        return 0
    stamp = datetime.strptime(m.group(1), "%Y%m%d%H%M%S").replace(
        tzinfo=timezone.utc)
    if m.group(2):
        sign = 1 if m.group(2)[0] == "+" else -1
        stamp -= sign * timedelta(hours=int(m.group(2)[1:3]),
                                  minutes=int(m.group(2)[3:5]))
    return int(stamp.timestamp())


def catchup_url(channel, start, stop):
    """Replay URL of a past programme, or "" when unsupported."""
    if not channel.get("catchup"):
        return ""
    source = channel.get("source") or ""
    if not source or channel["catchup"] == "append":
        source = channel["url"] + (source or
                                   ("&" if "?" in channel["url"] else "?")
                                   + "utc={utc}&lutc={lutc}")
    begin = datetime.fromtimestamp(start, timezone.utc)
    values = {"utc": start, "start": start, "lutc": int(time.time()),
              "utcend": stop, "end": stop, "duration": stop - start,
              "timestamp": int(time.time()), "offset": int(time.time()) - start,
              "Y": begin.strftime("%Y"), "m": begin.strftime("%m"),
              "d": begin.strftime("%d"), "H": begin.strftime("%H"),
              "M": begin.strftime("%M"), "S": begin.strftime("%S")}
    return re.sub(r"\$?\{(\w+)\}", lambda m: str(
        values.get(m.group(1), m.group(0))), source)


class Guide:
    def __init__(self, path):
        self.path = str(path)
        with self._db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS prog (channel TEXT, "
                       "start INT, stop INT, title TEXT, descr TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS prog_i ON prog"
                       "(channel, start)")

    @contextlib.contextmanager
    def _db(self):
        with contextlib.closing(sqlite3.connect(self.path, timeout=20)) as db:
            with db:  # commit, or undo everything on an error
                yield db

    def load(self, stream, wanted, now=None):
        """Import an XMLTV stream for the wanted channel ids."""
        now = now or time.time()
        head = stream.read(2)
        stream = _Prefixed(head, stream)
        if head == b"\x1f\x8b":
            stream = gzip.GzipFile(fileobj=stream)
        rows, count = [], 0
        with self._db() as db:
            db.execute("DELETE FROM prog")
            root = None
            for event, node in ET.iterparse(stream, ("start", "end")):
                if root is None:
                    root = node
                if event != "end" or node.tag != "programme":
                    continue
                start = parse_time(node.get("start"))
                stop = parse_time(node.get("stop")) or start + 3600
                if node.get("channel") in wanted and \
                        now - 7 * 86400 < stop and start < now + 3 * 86400:
                    rows.append((node.get("channel"), start, stop,
                                 node.findtext("title") or "",
                                 (node.findtext("desc") or "")[:400]))
                root.clear()  # keep memory flat
                if len(rows) >= 500:
                    db.executemany("INSERT INTO prog VALUES (?,?,?,?,?)", rows)
                    count += len(rows)
                    rows = []
            db.executemany("INSERT INTO prog VALUES (?,?,?,?,?)", rows)
        return count + len(rows)

    def now_next(self, now=None):
        """{channel: [current, next]} in one query."""
        now = int(now or time.time())
        out = {}
        with self._db() as db:
            for ch, start, stop, title in db.execute(
                    "SELECT channel,start,stop,title FROM prog WHERE stop>? "
                    "AND start<? ORDER BY start", (now, now + 6 * 3600)):
                slot = out.setdefault(ch, [])
                if len(slot) < 2:
                    slot.append({"start": start, "stop": stop,
                                 "title": title})
        return out

    def find(self, text, now=None, limit=20):
        """Programmes of the next days with this text in their name."""
        needle = fold(text)
        now = int(now or time.time())
        with self._db() as db:
            db.create_function("same", 1, lambda s: needle in fold(s))
            return [dict(zip(("channel", "start", "stop", "title"), r))
                    for r in db.execute(
                        "SELECT channel,start,stop,title FROM prog WHERE "
                        "stop>? AND same(title) ORDER BY start LIMIT ?",
                        (now, limit))]

    def day(self, channel, since, until):
        with self._db() as db:
            return [dict(zip(("start", "stop", "title", "desc"), r))
                    for r in db.execute(
                        "SELECT start,stop,title,descr FROM prog WHERE "
                        "channel=? AND stop>? AND start<? ORDER BY start",
                        (channel, since, until))]


class _Prefixed:
    """Give back the bytes read to sniff gzip."""

    def __init__(self, head, stream):
        self.head, self.stream = head, stream

    def read(self, size=-1):
        if self.head:
            head, self.head = self.head, b""
            if 0 <= size < len(head):
                self.head = head[size:]
                return head[:size]
            return head + self.stream.read(size - len(head)
                                           if size > 0 else size)
        return self.stream.read(size)


def safe_name(text):
    return re.sub(r"[^\w.-]+", "-", text or "TV").strip("-.")[:80] or "TV"


def record_command(url, dest, seconds):
    """Stream copy: no re-encoding, light enough for a Pi Zero."""
    return ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", url,
            "-map", "0:v?", "-map", "0:a?", "-c", "copy", "-t",
            str(int(seconds)), "-f", "mpegts", str(dest)]


def host_of(url):
    return urllib.parse.urlsplit(url).netloc or url
