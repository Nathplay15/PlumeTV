"""Native interface for Pi Zero, Zero 2 and Pi 3.

No browser: SDL draws straight on the screen (KMS/DRM), Pillow shapes
the text (every script, right-to-left included) and rounds the cards.
It shows the same screens as the web interface, from the same core.
Finished cards are kept in memory; a frame is only drawn when
something changed, so an idle Pi Zero does nothing.
"""
import collections
import io
import json
import math
import os
import queue
import re
import random
import subprocess
import threading
import time
import traceback
import urllib.parse
from datetime import datetime
from pathlib import Path

import pygame
from PIL import Image, ImageDraw, ImageFont

from .device import tv_card
from .player import tv_sound
from .session import api
from .state import detect_model

ROOT = Path(__file__).resolve().parent.parent
SHELL = ROOT / "shell"
NOTO = os.environ.get("PLUMETV_NOTO", "/usr/share/fonts")
TABS = (("home", "home"), ("live", "live_tv"), ("search", "search"),
        ("store", "store"), ("settings", "settings"))
THEMES = {"midnight": ("#8ea2ff", "#080a14"), "ocean": ("#5fd3e8", "#04121c"),
          "sunset": ("#ffab7d", "#120a18"), "forest": ("#9fdc9a", "#06110d"),
          "mono": ("#d4d8e0", "#0a0b0d")}
WHITE, INK, DARK = (255, 255, 255), (244, 246, 255), (10, 12, 22)
DIM = (170, 174, 190)
# Card width, height and space for the label, in 1/120 of the width.
SIZE = {"app": (18.5, 10.4, 2.9), "appgrid": (18.5, 10.4, 2.9),
        "banner": (33, 15.6, 0),
        "video": (25, 14, 4.6), "poster": (13.6, 20.4, 4.6),
        "square": (14.5, 14.5, 4.6), "photo": (18.2, 13, 0),
        "channel": (18.5, 10.4, 4.6), "grid": (18.5, 10.4, 4.6),
        "board": (9, 9, 0), "tile": (17, 5.4, 0), "settings": (35.6, 8.6, 0),
        "wide": (0, 5.4, 0), "list": (96, 5, 0)}
FLOW = {"appgrid", "grid", "photo", "tile", "settings", "board"}
BUTTONS = {"wide", "tile", "settings", "list"}
FONTS = (  # first code point, last, Noto file
    (0x0180, 0x024F, "NotoSans"), (0x1E00, 0x1EFF, "NotoSans"),
    (0x0370, 0x052F, "NotoSans"), (0x0590, 0x05FF, "NotoSansHebrew"),
    (0x0600, 0x06FF, "NotoSansArabic"), (0xFB50, 0xFEFC, "NotoSansArabic"),
    (0x0900, 0x097F, "NotoSansDevanagari"), (0x0E00, 0x0E7F, "NotoSansThai"),
    (0x1100, 0x11FF, "CJK"), (0x2E80, 0x9FFF, "CJK"), (0xAC00, 0xD7AF, "CJK"),
    (0xF900, 0xFAFF, "CJK"), (0xFF00, 0xFFEF, "CJK"),
    (0x2190, 0x2BFF, "NotoSansSymbols2"))
KEYS = {pygame.K_UP: "up", pygame.K_DOWN: "down", pygame.K_LEFT: "left",
        pygame.K_RIGHT: "right", pygame.K_RETURN: "ok",
        pygame.K_KP_ENTER: "ok", pygame.K_ESCAPE: "back",
        pygame.K_AC_BACK: "back", pygame.K_F10: "menu",
        pygame.K_MENU: "menu", pygame.K_F3: "search",
        pygame.K_PAGEUP: "pageup", pygame.K_PAGEDOWN: "pagedown"}
# SDL_SCANCODE_AUDIOSTOP and AUDIOPLAY, which pygame does not name.
PLAY_KEYS = (1 << 30 | 260, 1 << 30 | 261)
# Position of a key: USB number (what SDL gives) -> Linux number.
SCAN = dict(zip(
    [*range(4, 40), *range(45, 50), *range(50, 57), 100, 135],
    [30, 48, 46, 32, 18, 33, 34, 35, 23, 36, 37, 38, 50, 49, 24, 25, 16, 19,
     31, 20, 22, 47, 17, 45, 21, 44, *range(2, 12), 12, 13, 26, 27, 43,
     43, 39, 40, 41, 51, 52, 53, 86, 89]))
# Letters printed on the keyboards of each country; US elsewhere.
LAYOUTS = {"GB": "gb", "IE": "gb", "AT": "de", "LU": "fr", **{
    c: c.lower() for c in ("FR", "BE", "CH", "DE", "ES", "IT", "PT", "SE",
                           "NO", "DK", "FI", "PL", "CZ", "SK", "HU", "RO",
                           "TR", "BR")}}


def rgb(text):
    return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, part):
    return tuple(round(x * (1 - part) + y * part) for x, y in zip(a, b))


class Cache(collections.OrderedDict):
    """Least recently used surfaces, bounded in pixels."""

    def __init__(self, limit):
        super().__init__()
        self.limit, self.used = limit, 0

    def fetch(self, key, make):
        if key in self:
            self.move_to_end(key)
            return self[key]
        value = self[key] = make()
        self.used += value.get_width() * value.get_height()
        while self.used > self.limit and len(self) > 1:
            _, old = self.popitem(last=False)
            self.used -= old.get_width() * old.get_height()
        return value

    def wipe(self):
        self.clear()
        self.used = 0


class Fonts:
    def __init__(self):
        self.files, self.loaded = {}, {}
        for path in sorted(Path(NOTO).rglob("Noto*")):
            name = path.stem
            if name.startswith("NotoSansCJK-Regular"):
                self.files["CJK"] = path
            elif name.endswith("-Regular"):
                self.files.setdefault(name[:-8], path)

    def name_for(self, char):
        code = ord(char)
        if 0x0100 <= code <= 0x017F or 0x0192 <= code <= 0x02BA and \
                "NotoSans" not in self.files:
            return "ext"
        for first, last, name in FONTS:
            if first <= code <= last:
                return name if name in self.files else "latin"
        return "latin"

    def get(self, name, size, weight):
        key = (name, size, weight)
        if key not in self.loaded:
            if name in ("latin", "ext"):
                font = ImageFont.truetype(
                    str(SHELL / f"fonts/Outfit-{name}.ttf"), size)
                font.set_variation_by_axes([weight])
            else:
                font = ImageFont.truetype(str(self.files[name]), size)
            self.loaded[key] = font
        return self.loaded[key]

    def runs(self, text):
        """Split mixed scripts; neutral characters stay with their run."""
        out = []
        for char in text:
            if ord(char) in (0xFE0F, 0x200D) or ord(char) > 0x1F000:
                continue
            name = self.name_for(char)
            if out and (out[-1][0] == name or (
                    not char.isalnum() and name == "latin")):
                out[-1][1] += char
            else:
                out.append([name, char])
        return out

    def width(self, text, size, weight=400):
        return sum(self.get(n, size, weight).getlength(part)
                   for n, part in self.runs(text))

    def fit(self, text, size, weight, room):
        if self.width(text, size, weight) <= room:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.width(text[:mid] + "…", size, weight) <= room:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + "…"

    def draw(self, image, xy, text, size, color, weight=400, rtl=False):
        """Baseline-aligned text; xy is the left of the baseline."""
        pen = ImageDraw.Draw(image)
        x, y = xy
        runs = self.runs(text)
        for name, part in reversed(runs) if rtl else runs:
            if rtl:  # the space between two scripts changes side
                body = part.rstrip()
                part = " " * (len(part) - len(body)) + body
            font = self.get(name, size, weight)
            pen.text((x, y), part, font=font, fill=color, anchor="ls")
            x += font.getlength(part)

    def wrap(self, text, size, weight, room):
        lines = []
        for para in text.split("\n"):
            line = ""
            words = para.split(" ") if " " in para else list(para) \
                if self.width(para, size, weight) > room else [para]
            glue = " " if " " in para else ""
            for word in words:
                trial = f"{line}{glue}{word}" if line else word
                if line and self.width(trial, size, weight) > room:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            lines.append(line)
        return lines


class Spot:
    """An item placed on the page."""
    __slots__ = ("item", "style", "row", "x", "y", "w", "h", "label",
                 "key")

    def __init__(self, item, style, row, x, y, w, h, label):
        self.item, self.style, self.row = item, style, row
        self.x, self.y, self.w, self.h, self.label = x, y, w, h, label
        self.key = None  # what its picture depends on


def small_mode(modes):
    """720p, or the closest that this screen offers: never its largest
    one, which a small board could not fill fast enough."""
    return min(modes, key=lambda m: (m[1] < 600, abs(m[0] - 1280)
                                     + abs(m[1] - 720)))


class UI:
    def __init__(self, agent=None, model=None, size=None):
        self.agent = agent
        self.model = model or detect_model()
        self.wanted_size = size
        self.fonts = Fonts()
        self.calls = queue.Queue()      # results for the drawing thread
        self.pictures = queue.LifoQueue()
        self.photos = {}                # url -> PIL image | None
        self.loading = set()
        self.cards = Cache(9_000_000 if self.model == "zero" else 22_000_000)
        self.boot = {}
        self.keymaps = json.loads((ROOT / "system/keymaps.json").read_text(
            "utf-8"))
        self.stack = [{"path": "home"}]
        self.view = None
        self.spots, self.rows = [], []
        self.focus = -1
        self.scroll = self.target = 0.0
        self.shift = {}
        self.shift_target = {}
        self.tab = None                 # index when the header has focus
        self.layers = []
        # Finished pictures of what is behind and in the open dialog.
        self.slowest = 0  # seconds, since the last report to the core
        self.behind = self.under = None
        self.toast_text = self.volume_info = None
        self.toast_end = self.volume_end = 0
        self.saver = None
        self.slide = None
        self.search = None
        self.last_input = time.time()
        self.dirty = True
        self.busy = False
        self.refresh_at = 0
        self.load_id = 0
        self.keyboards = json.loads(
            (SHELL / "keyboards.json").read_text("utf-8"))
        self.window = None
        self.shapes = {}      # rounded boxes, as PIL images
        self.known = collections.OrderedDict()  # pages already seen
        self.ahead = []       # cards to prepare when nothing happens
        self.late = float("inf")  # from then on, new cards wait
        self.moved_at = 0
        self.release, self.released = threading.Event(), threading.Event()
        self.resume = threading.Event()
        self.alarm_proc = None

    # -- display ownership ---------------------------------------------
    def before(self):
        """Another program needs the screen (called by the agent)."""
        self.resume.clear()
        self.released.clear()
        self.release.set()
        self.released.wait(5)

    def after(self):
        self.release.clear()
        self.resume.set()

    def open_display(self):
        while True:
            try:
                pygame.display.init()
                self.window = pygame.display.set_mode(
                    self.pick_size(), 0 if self.wanted_size
                    else pygame.FULLSCREEN)
                break
            except pygame.error as exc:  # no TV connected yet
                print(f"display: {exc}", flush=True)
                pygame.display.quit()
                time.sleep(3)
        pygame.mouse.set_visible(False)
        # Repeated in step(): the timer of pygame counts a press twice
        # when a picture takes longer to draw than the press itself.
        pygame.key.set_repeat()
        self.held = self.waiting = None
        self.measure()

    def reopen(self):
        """Another resolution."""
        pygame.display.quit()
        self.open_display()

    def pick_size(self):
        if self.wanted_size:
            return self.wanted_size
        want = (self.boot.get("settings") or {}).get("resolution", "auto")
        modes = pygame.display.list_modes()
        if not isinstance(modes, list) or not modes:
            return (0, 0)
        if want != "auto":
            size = tuple(int(n) for n in want.split("x"))
            if size in modes:
                return size
        # 720p keeps the small boards fluid; the TV upscales it.
        return small_mode(modes)

    def measure(self):
        s = self.boot.get("settings") or {}
        self.width, self.height = self.window.get_size()
        self.u = self.width / 120 * s.get("uiZoom", 100) / 100
        self.margin = 5 * self.u + self.width * s.get("overscan", 0) / 200
        self.over_y = self.height * s.get("overscan", 0) / 200
        self.cards.wipe()
        self.background = self.behind = self.under = None
        if self.view:
            self.layout()
        self.dirty = True

    def px(self, units):
        return round(units * self.u)

    def t(self, key):
        return self.boot.get("strings", {}).get(key, key)

    @property
    def rtl(self):
        return self.boot.get("rtl", False)

    @property
    def calm(self):
        return self.model == "zero" or self.boot["settings"]["reduceMotion"]

    # -- background work ----------------------------------------------------
    def later(self, work, done):
        def run():
            try:
                result = work()
            except Exception as exc:
                result = exc
            self.calls.put((done, result))
            self.poke()
        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def poke():
        try:
            pygame.event.post(pygame.event.Event(pygame.USEREVENT))
        except pygame.error:
            pass

    def picture_worker(self):
        while True:
            url = self.pictures.get()
            try:
                image = Image.open(io.BytesIO(api(url, raw=True, timeout=20)))
                image.load()
            except Exception:
                image = None
            self.calls.put((self.got_picture, (url, image)))
            self.poke()

    def got_picture(self, result):
        url, image = result
        self.loading.discard(url)
        if len(self.photos) > 120:
            for old in list(self.photos)[:40]:
                del self.photos[old]
        self.photos[url] = image
        self.dirty = True

    def picture(self, url, big=False):
        """PIL image, None when it does not exist, False while loading."""
        if url.startswith(("http://", "https://")):
            size = "" if big else "&w=360&h=360"
            url = f"/img?u={urllib.parse.quote(url, safe='')}{size}"
        if url in self.photos:
            return self.photos[url]
        if url not in self.loading:
            self.loading.add(url)
            self.pictures.put(url)
        return False

    def listener(self):
        since = self.boot["event"]
        while True:
            try:
                drawn = f"&draw={1000 * self.slowest:.0f}" if self.slowest \
                    else ""
                self.slowest = 0
                data = api(f"/api/events?since={since}{drawn}", timeout=40)
            except (OSError, ValueError):
                time.sleep(1.5)
                continue
            fresh = data["last"] < since
            since = data["last"]
            for event in data["events"]:
                self.calls.put((self.on_event, event))
            if fresh:
                self.calls.put((self.on_event, {"type": "refresh"}))
            if data["events"] or fresh:
                self.poke()

    def on_event(self, event):
        kind = event["type"]
        if kind == "toast":
            self.toast(event["text"], event.get("icon", "about"))
        elif kind == "volume":
            self.volume_info = event
            self.volume_end = time.time() + 1.6
        elif kind == "text":
            self.wake()
            self.type_text(event["text"], whole=True)
            if event.get("enter") and self.layers and \
                    isinstance(self.layers[-1], TypeBox):
                self.layers[-1].finish()
        elif kind == "key":
            if not self.wake():
                self.press(event["key"])
        elif kind == "alarm":
            self.alarm(event["text"])
        elif kind == "sleep":
            self.saver = {"black": True}
        elif kind == "display":
            if self.window:
                self.load_boot(self.reopen)
        elif kind == "go":  # asked from the phone
            self.wake()
            self.layers.clear()
            self.stack = [{"path": "home"}]
            self.push(event["path"])
        elif kind == "home":
            self.wake()
            self.layers.clear()
            self.load_boot()
            if not (self.view and self.view.get("wizard")):
                self.open_tab("home")
        elif kind == "refresh":
            self.load_boot()
            if not self.layers and not self.search and not self.slide:
                self.show(keep=True)
        self.dirty = True

    def load_boot(self, then=None):
        def done(result):
            if isinstance(result, dict):
                old, self.boot = self.boot, result
                if any(old.get(k) != result.get(k) for k in (
                        "settings", "profile", "onboarded")):
                    self.known.clear()
                keys = ("language", "theme", "wallpaper", "wallpaperUrl",
                        "uiZoom", "overscan", "highContrast")
                if self.window and any(old.get("settings", {}).get(k) !=
                                       result["settings"][k] for k in keys):
                    self.measure()
                self.dirty = True
            if then:
                then()
        self.later(lambda: api("/api/boot"), done)

    # -- pages ------------------------------------------------------------------
    def show(self, keep=False):
        self.load_id += 1
        ident, top = self.load_id, self.stack[-1]
        self.refresh_at = 0
        if not keep:
            self.slow_at = time.time() + .4

        path = top["path"]
        seen = None if keep else self.known.get(path)
        if seen:  # at once; corrected below when something changed
            self.set_view(seen, top.get("focus"), False)

        def done(data):
            if isinstance(data, dict):
                self.remember(path, data)
            if ident != self.load_id:
                return
            if seen is not None and data == seen and self.view is seen:
                return
            if not isinstance(data, dict):
                self.refresh_at = time.time() + 1.5
                return
            # The user may have moved while this was loading.
            again = keep or seen is not None and self.view is seen
            self.set_view(data, self.current_focus() if again
                          else top.get("focus"), again)
        self.later(lambda: api("/api/screen?path=" + urllib.parse.quote(
            top["path"], safe=""), timeout=60), done)

    def remember(self, path, data):
        """Pages that wait for something (codes...) are always asked."""
        if data.get("refresh") or data.get("wizard") or \
                data.get("layout") in ("text", "slideshow") or \
                path.startswith(("search", "welcome")):
            self.known.pop(path, None)
            return
        self.known[path] = data
        self.known.move_to_end(path)
        while len(self.known) > 24:
            self.known.popitem(last=False)

    def learn_tabs(self):
        """The other tabs, before they are opened."""
        def work():
            time.sleep(4)
            return {p: api("/api/screen?path=" + p) for p, _ in TABS
                    if p not in ("search", "home")}

        def done(pages):
            for path, data in pages.items() if isinstance(
                    pages, dict) else ():
                if path not in self.known:
                    self.remember(path, data)
        self.later(work, done)

    def current_focus(self):
        if 0 <= self.focus < len(self.spots):
            spot = self.spots[self.focus]
            return {"id": spot.item["id"], "row": spot.row}
        return None

    def set_view(self, data, old, keep):
        self.view = data
        self.slide = self.search = None
        self.slow_at = 0
        if not keep:
            self.shift, self.shift_target = {}, {}
            self.scroll = self.target = 0
        if data["layout"] == "slideshow":
            self.slide = {"at": data["start"], "playing": True,
                          "next": time.time() + 8}
        if data["layout"] == "search":
            self.search = {"text": data["query"], "active": True,
                           "kb": Keyboard(self, inline=True),
                           "due": time.time() + .7 if data.get("more")
                           else 0, "again": True}
        self.layout()
        self.focus = -1
        if old:
            same = [i for i, s in enumerate(self.spots)
                    if s.item["id"] == old["id"]]
            self.focus = next((i for i in same if self.spots[i].row ==
                               old["row"]), same[0] if same else -1)
            if self.search and self.focus >= 0:
                self.search["active"] = False
        if self.focus < 0 and data.get("focus"):
            self.focus = next((i for i, s in enumerate(self.spots) if
                               s.item["id"] == data["focus"]), -1)
        if self.focus < 0 and self.spots and not self.search:
            self.focus = next((i for i, s in enumerate(self.spots)
                               if s.item.get("open") or
                               s.item.get("control")), 0)
        if self.focus >= 0:
            self.reveal(jump=keep)
        if data.get("refresh"):
            self.refresh_at = time.time() + data["refresh"]
        self.dirty = True

    def layout(self):
        """Place every item, in page coordinates."""
        u, data = self.u, self.view
        self.spots, self.rows = [], []
        left, room = self.margin, self.width - 2 * self.margin
        y = 8.5 * u + self.over_y
        if data["layout"] == "search":
            left = self.margin + 43 * u
            room = self.width - left
        elif data.get("home"):
            y += 14.5 * u
        elif data.get("wizard") or (data["title"] and not (
                data.get("hero") or {}).get("title")):
            y += (7.2 if data.get("wizard") else 5.6) * u
            if data.get("subtitle"):
                y += 2.2 * u
        self.head_end = y
        if data.get("hero"):
            y += self.hero_height(data["hero"])
        self.left = left
        for index, row in enumerate(data["rows"]):
            style = row["style"]
            w, h, label = (v * u for v in SIZE[style])
            gap = u * (1 if style == "board" else .5 if style == "list"
                       else 1.3 if style in BUTTONS else 1.8)
            top = y
            if row["title"]:
                y += 3.1 * u
            x, columns = left, data.get("columns")
            for n, item in enumerate(row["items"]):
                width = w
                if style == "wide":
                    width = self.pill_width(item)
                elif style == "list":
                    width = min(96 * u, room)
                if style in FLOW and n and (
                        x + width > left + room + 1 or (
                            columns and style == "board"
                            and n % columns == 0)):
                    x = left
                    y += h + label + gap
                elif style == "list" and n:
                    y += h + gap
                    x = left
                self.spots.append(Spot(item, style, index, x, y, width, h,
                                       label))
                x += width + gap
            y += h + label + 2 * u
            self.rows.append({"y": top, "title": row["title"], "style": style,
                              "slides": style not in FLOW and style != "list",
                              "width": x - gap - left, "end": y})
        self.page_end = y + 2 * u
        if data["layout"] == "text":
            self.text_lines = self.fonts.wrap(data["text"], self.px(1.35),
                                              400, room)
            self.page_end = y + len(self.text_lines) * 2.1 * u + 4 * u

    def pill_width(self, item):
        size = self.px(1.5)
        text = max(self.fonts.width(item["title"], size, 500),
                   self.fonts.width(item.get("subtitle", ""), self.px(1.15)))
        extra = 4 + (3 if item.get("icon") else 0)
        if item.get("badge"):
            extra += 2.4
            text += self.fonts.width(item["badge"], self.px(1.05), 500)
        return min(text + extra * self.u, 42 * self.u)

    def hero_height(self, hero):
        if hero.get("plain"):
            return 29 * self.u
        return (31 if hero.get("poster") else 19 if hero.get("image")
                or hero.get("text") else 14) * self.u

    # -- movement ------------------------------------------------------------------
    def view_x(self, spot):
        return spot.x - self.shift_target.get(spot.row, 0) \
            if self.rows[spot.row]["slides"] else spot.x

    def neighbour(self, way):
        cur = self.spots[self.focus]
        if way in ("left", "right"):
            step = 1 if (way == "right") != self.rtl else -1
            n = self.focus + step
            if cur.style == "list" or not 0 <= n < len(self.spots):
                return None
            other = self.spots[n]
            return n if other.row == cur.row and other.y == cur.y else None
        down = way == "down"
        found = [(i, s) for i, s in enumerate(self.spots) if (
            s.y >= cur.y + cur.h - 1 if down else s.y + s.h <= cur.y + 1)]
        if not found:
            return None
        edge = min(s.y for _, s in found) if down else \
            max(s.y + s.h for _, s in found)
        line = [(i, s) for i, s in found if abs(
            (s.y if down else s.y + s.h) - edge) < s.h * .6]
        row = line[0][1].row
        last = self.rows[row].get("last")
        if row != cur.row and self.rows[row]["slides"] and last is not None:
            return last
        middle = self.view_x(cur) + cur.w / 2
        return min(line, key=lambda p: abs(
            self.view_x(p[1]) + p[1].w / 2 - middle))[0]

    def set_focus(self, index):
        self.focus = index
        self.reveal()

    def reveal(self, jump=False):
        spot = self.spots[self.focus]
        row = self.rows[spot.row]
        row["last"] = self.focus
        if row["slides"]:
            room = self.width - self.left - self.margin
            limit = max(0, row["width"] - room)
            self.shift_target[spot.row] = min(limit, max(
                0, spot.x - self.left - (room - spot.w) * .38))
        h = self.height
        low = spot.y + spot.h + spot.label
        goal = 0 if spot.row == 0 and spot.y < h * .82 or \
            self.view.get("home") and low < h else \
            max(0, row["y"] - h * .24 if row["slides"] else spot.y - h * .4)
        goal = min(goal, max(0, self.page_end - h))
        self.target = max(goal, spot.y + spot.h + spot.label + 2 * self.u - h)
        if jump or self.calm:
            self.settle()
        self.dirty = True

    def settle(self):
        self.scroll = self.target
        self.shift = dict(self.shift_target)

    def animate(self):
        """Ease towards the targets; True while something moves."""
        now = time.monotonic()
        # The same duration on every board, with more or fewer pictures.
        part = 1 - math.exp(-28 * min(.12, max(.016, now - self.moved_at))) \
            if now - self.moved_at < .5 else .38
        self.moved_at = now
        moving = abs(self.target - self.scroll) > 1
        self.scroll = self.scroll + (self.target - self.scroll) * part \
            if moving else self.target
        for row, goal in self.shift_target.items():
            at = self.shift.get(row, 0)
            if abs(goal - at) > 1:
                self.shift[row] = at + (goal - at) * part
                moving = True
            else:
                self.shift[row] = goal
        return moving

    def push(self, path, replace=False):
        if not replace:
            self.stack[-1]["focus"] = self.current_focus()
        else:
            self.stack.pop()
        for i, page in enumerate(self.stack):
            if page["path"] == path:
                del self.stack[i + 1:]
                break
        else:
            self.stack.append({"path": path})
        self.tab = None
        self.show()

    def open_tab(self, path):
        self.stack = [{"path": path}]
        self.tab = None
        self.show()

    def back(self):
        if len(self.stack) > 1:
            self.stack.pop()
            self.tab = None
            self.show()
        elif self.stack[0]["path"].startswith("welcome"):
            return
        elif self.stack[0]["path"] != "home":
            self.open_tab("home")
        elif self.target > 0 and self.spots:
            self.set_focus(0)
        elif self.tab is None:
            self.tab = 0

    # -- actions ------------------------------------------------------------------
    def activate(self, item):
        do = item.get("open")
        if item.get("control"):
            return self.adjust(item, 1, True)
        if not do:
            return None
        if do.get("menu"):
            return self.open_menu(item)
        if do.get("screen"):
            return self.push(do["screen"])

        def ask_value(yes=True):
            if not yes:
                return
            if do.get("prompt"):
                def send(value):  # a refused password can be corrected
                    self.act(do["action"], {**do["args"], "value": value},
                             lambda: self.layers.append(TypeBox(
                                 self, {**do["prompt"], "initial": value},
                                 send)))
                self.layers.append(TypeBox(self, do["prompt"], send))
            else:
                self.act(do["action"], do["args"])
        if do.get("confirm"):
            self.layers.append(ListBox(
                self, do["confirm"], [{"title": self.t("cancel")},
                                      {"title": self.t("done")}],
                lambda i: ask_value(i == 1)))
            return None
        return ask_value()

    def act(self, action, args=None, retry=None):
        if self.busy:
            return
        self.busy = True
        self.busy_at = time.time() + .9

        def done(out):
            self.busy = False
            if self.toast_text == (self.t("loading"), "clock"):
                self.toast_text = None
            if not isinstance(out, dict):
                out = {"toast": self.t("server_error"), "error": True}
            if out.get("toast"):
                self.toast(out["toast"], "warning" if out.get("error")
                           else "check")
            if out.get("retry") and retry and not self.layers:
                retry()
            if out.get("boot"):
                self.load_boot(lambda: self.follow(out))
            else:
                self.follow(out)
        self.later(lambda: api("/api/action", {
            "action": action, "args": args or {}}, timeout=90), done)

    def follow(self, out):
        if out.get("home"):
            self.open_tab("home")
        elif out.get("goto"):
            self.push(out["goto"], out.get("replace", False))
        elif out.get("reload"):
            self.show(keep=True)

    def adjust(self, item, step, pressed=False):
        c = item["control"]
        if c["type"] == "toggle":
            self.act("toggle", {"key": item["id"]})
        elif c["type"] == "range":
            value = max(c["min"], min(c["max"], c["value"] + c["step"] * step))
            if value != c["value"]:
                self.act("set", {"key": c["key"], "value": value})
        elif pressed:
            options = [{"title": o["label"], "mark": str(o["value"]) ==
                        str(c["value"])} for o in c["options"]]
            self.layers.append(ListBox(self, item["title"], options, lambda i:
                                       i is not None and self.act("set", {
                                           "key": c["key"], "value":
                                           c["options"][i]["value"]})))

    def open_menu(self, item):
        if item.get("menu"):
            self.layers.append(ListBox(
                self, item["title"], item["menu"], lambda i:
                i is not None and self.activate(item["menu"][i])))

    # -- keys -------------------------------------------------------------------------
    LONG = .7  # OK held: the options, for remotes without a Menu key

    def ok_released(self):
        item, self.waiting = self.waiting, None
        if item:
            self.activate(item[0])
            self.dirty = True

    def wake(self):
        self.last_input = time.time()
        if self.saver:
            self.saver = None
            self.dirty = True
            return True
        return False

    def press(self, name):
        self.dirty = True
        if self.layers:
            return self.layers[-1].key(name)
        if self.slide:
            return self.slide_key(name)
        wizard = self.view and self.view.get("wizard")
        if name == "search" and not wizard:
            return self.open_tab("search")
        if name == "back":
            return self.back()
        if self.tab is not None:
            return self.tab_key(name)
        if self.search and self.search["active"]:
            return None if name == "menu" else self.search["kb"].key(name)
        if self.focus < 0 or not self.spots:
            if self.view and self.view["layout"] == "text" and \
                    name in ("up", "down"):
                limit = max(0, self.page_end - self.height)
                if name == "up" and self.target == 0:
                    self.tab = self.here()
                self.target = max(0, min(limit, self.target + (
                    18 if name == "down" else -18) * self.u))
                if self.calm:
                    self.settle()
            elif name == "up" and not wizard:
                self.tab = self.here()
            return None
        item = self.spots[self.focus].item
        if name == "ok":
            if item.get("menu") and self.held:  # a long press opens it
                self.waiting = item, time.monotonic() + self.LONG
                return None
            return self.activate(item)
        if name == "menu":
            return self.open_menu(item)
        if name == "play":
            playable = (item.get("open") or {}).get("action") == "play"
            return self.activate(item) if playable else self.act("stop")
        if name in ("pageup", "pagedown"):
            for _ in range(3):
                n = self.neighbour("up" if name == "pageup" else "down")
                if n is not None:
                    self.set_focus(n)
            return None
        if name not in ("up", "down", "left", "right"):
            return None
        n = self.neighbour(name)
        if n is not None:
            return self.set_focus(n)
        control = item.get("control") or {}
        if name in ("left", "right") and control.get("type") == "range":
            return self.adjust(item, 1 if (name == "right") != self.rtl
                               else -1)
        if self.search and name == ("right" if self.rtl else "left"):
            self.search["active"] = True
        elif name == "up" and not wizard:
            self.tab = self.here()
        return None

    def here(self):
        root = self.stack[0]["path"].split("/")[0].split("?")[0]
        return next((i for i, (p, _) in enumerate(TABS) if p == root), 0)

    def tab_key(self, name):
        if name in ("left", "right"):
            step = 1 if (name == "right") != self.rtl else -1
            self.tab = max(0, min(len(TABS) - 1, self.tab + step))
        elif name == "down" or (name == "ok" and self.tab == self.here()
                                and len(self.stack) == 1):
            self.tab = None
            if self.search:
                self.search["active"] = True
        elif name == "ok":
            self.open_tab(TABS[self.tab][0])

    def type_text(self, text, whole=False):
        if self.layers:
            top = self.layers[-1]
            if isinstance(top, TypeBox):
                top.text = text if whole else top.text + text
                top.typed = not whole
        elif self.search:
            self.search_text(text if whole else self.search["text"] + text)
        elif self.view and not self.view.get("wizard") and not self.slide:
            self.stack = [{"path": "search?q=" + urllib.parse.quote(text)}]
            self.tab = None
            self.show()
        self.dirty = True

    def search_text(self, text):
        self.search["text"] = text
        self.search["again"] = False
        self.search["due"] = time.time() + (.6 if self.model == "zero"
                                            else .3)

    def run_search(self, again=False):
        """again: the slower services have answered since."""
        self.search["due"] = 0
        text, search = self.search["text"], self.search
        path = "search?q=" + urllib.parse.quote(text)

        def done(data):
            if isinstance(data, dict) and self.search is search and \
                    search["text"] == text:
                self.stack[-1]["path"] = path
                old = self.current_focus() if again else None
                self.view = data
                self.focus = -1
                self.shift, self.shift_target = {}, {}
                if not again:
                    self.scroll = self.target = 0
                self.layout()
                if old:  # the rows may have moved, not the choice
                    self.focus = next((i for i, s in enumerate(self.spots)
                                       if s.item["id"] == old["id"]), 0)
                    self.reveal(jump=True)
                search["again"] = bool(data.get("more"))
                if data.get("more"):
                    search["due"] = time.time() + .7
                self.dirty = True
        self.later(lambda: api("/api/screen?path=" + urllib.parse.quote(
            path, safe="")), done)

    def slide_key(self, name):
        s, count = self.slide, len(self.view["images"])
        if name == "back":
            return self.back()
        if name in ("ok", "play"):
            s["playing"] = not s["playing"]
            self.toast(self.t("play" if s["playing"] else "stop"),
                       "play" if s["playing"] else "pause")
        elif name in ("right", "down", "left", "up"):
            s["at"] = (s["at"] + (1 if name in ("right", "down") else -1)
                       ) % count
        s["next"] = time.time() + 8
        return None

    def alarm(self, text):
        self.wake()
        beep = ("aevalsrc='0.35*sin(2*PI*880*t)*lt(mod(t,1.3),0.5)"
                "*lt(mod(t,0.18),0.13)':d=50")
        try:
            self.alarm_proc = subprocess.Popen(
                ["mpv", "--no-config", "--no-video", "--no-terminal",
                 *tv_sound(tv_card()), f"av://lavfi:{beep}"], stdin=subprocess.DEVNULL)
        except OSError:
            self.alarm_proc = None

        def stop(_):
            if self.alarm_proc:
                self.alarm_proc.terminate()
                self.alarm_proc.wait()
        self.layers.append(ListBox(self, text, [{"title": self.t("stop")}],
                                   stop))

    def toast(self, text, icon="about"):
        self.toast_text = (text.removeprefix("✓ "), icon)
        self.toast_end = time.time() + 3.8
        self.dirty = True

    # -- drawing helpers ----------------------------------------------------------------
    def surface(self, image):
        mode = "RGBA" if image.mode == "RGBA" else "RGB"
        made = pygame.image.frombytes(image.convert(mode).tobytes(),
                                      image.size, mode)
        return self.quick(made.convert_alpha()) if mode == "RGBA" \
            else made.convert()

    @staticmethod
    def quick(surface):
        """Full and empty parts are then copied or skipped, not blended:
        ten times faster for a card."""
        surface.set_alpha(255, pygame.RLEACCEL)
        return surface

    def rounded(self, w, h, radius, color):
        """Smooth rounded box as a PIL image; the caller may draw on it."""
        key = (w, h, radius, color)
        if key not in self.shapes:
            if len(self.shapes) > 60:
                self.shapes.clear()
            self.shapes[key] = self.rounded_new(*key)
        return self.shapes[key].copy()

    @staticmethod
    def rounded_new(w, h, radius, color):
        """2x supersampling."""
        big = Image.new("L", (w * 2, h * 2))
        ImageDraw.Draw(big).rounded_rectangle(
            (0, 0, w * 2 - 1, h * 2 - 1), radius * 2, fill=255)
        mask = big.resize((w, h), Image.LANCZOS)
        out = Image.new("RGBA", (w, h), (*color[:3], 0))
        if len(color) == 4:
            mask = mask.point(lambda v: v * color[3] // 255)
        out.putalpha(mask)
        return out

    def box(self, w, h, radius, color):
        w, h = round(w), round(h)
        return self.cards.fetch(("box", w, h, radius, color), lambda:
                                self.surface(self.rounded(
                                    w, h, self.px(radius), color)))

    def icon_image(self, name, size, color):
        try:
            image = Image.open(SHELL / f"icons/{name}.png").convert("RGBA")
        except OSError:
            return Image.new("RGBA", (size, size))
        alpha = image.getchannel("A").resize((size, size), Image.LANCZOS)
        out = Image.new("RGBA", (size, size), (*color, 0))
        out.putalpha(alpha)
        return out

    def icon(self, name, units, color):
        size = self.px(units)
        return self.cards.fetch(("icon", name, size, color), lambda:
                                self.surface(self.icon_image(name, size,
                                                             color)))

    def words(self, text, units, color=INK, weight=400, room=None):
        """Cached one-line text surface; its baseline is at 1.05 size."""
        size = self.px(units)

        def make():
            line = self.fonts.fit(text, size, weight, room) if room else text
            width = max(1, round(self.fonts.width(line, size, weight)) + 4)
            image = Image.new("RGBA", (width, round(size * 1.45)),
                              (*color, 0))
            self.fonts.draw(image, (1, round(size * 1.05)), line, size,
                            color, weight, self.rtl)
            return self.surface(image)
        return self.cards.fetch(("t", text, size, color, weight,
                                 room and round(room)), make)

    def put(self, surface, x, y, width=None):
        """Blit; mirrors x for right-to-left languages."""
        width = surface.get_width() if width is None else width
        if self.rtl:
            x = self.width - x - width
        self.window.blit(surface, (round(x), round(y)))

    # -- cards --------------------------------------------------------------------------------
    def pill(self, spot, on):
        item, w, h = spot.item, round(spot.w), round(spot.h)
        accent = rgb(THEMES[self.boot["settings"]["theme"]][0])
        ink, dim = (DARK, (70, 74, 90)) if on else (INK, DIM)
        if not spot.key:
            spot.key = dump(item)

        def make():
            image = self.rounded(w, h, self.px(1.2), (*WHITE, 255) if on
                                 else (*WHITE, 22))
            big = spot.style == "settings"
            size = self.px(1.75 if big else 1.5)
            x = self.px(2.2 if big else 1.7)
            if item.get("icon"):
                side = self.px(3 if big else 2)
                glyph = self.icon_image(item["icon"], side,
                                        DARK if on else accent)
                image.alpha_composite(glyph, (
                    w - x - side if self.rtl else x, (h - side) // 2))
                x += side + self.px(1.6 if big else 1)
            end = w - self.px(1.6)
            side_text = item.get("value") if spot.style == "list" else \
                item.get("badge")
            control = item.get("control") or {}
            if spot.style == "list":
                end = self.draw_control(image, control, end, h, on, accent)
            if side_text == "✓":  # not a letter of our font
                mark = self.px(1.8)
                end -= mark
                image.alpha_composite(self.icon_image(
                    "check", mark, DARK if on else accent),
                    (round(w - end - mark if self.rtl else end),
                     (h - mark) // 2))
                end -= self.px(1)
            elif side_text and control.get("type") != "toggle":
                small = self.px(1.4)
                text = self.fonts.fit(str(side_text), small, 400, w * .5)
                wide = self.fonts.width(text, small)
                end -= wide
                self.fonts.draw(image, (w - end - wide if self.rtl else end,
                                        h // 2 + small * .36), text, small,
                                dim, 400, self.rtl)
                end -= self.px(1)
            sub = item.get("subtitle")
            title = self.fonts.fit(item["title"], size, 500, end - x + 2)
            base = h / 2 + size * .36
            if sub:
                low = self.px(1.15)
                sub = self.fonts.fit(sub, low, 400, end - x + 2)
                at = w - x - self.fonts.width(sub, low) if self.rtl else x
                self.fonts.draw(image, (at, base + low * .95), sub, low, dim,
                                400, self.rtl)
                base -= low * .72
            at = w - x - self.fonts.width(title, size, 500) \
                if self.rtl else x
            self.fonts.draw(image, (at, base), title, size, ink, 500,
                            self.rtl)
            return self.surface(image)
        key = ("pill", spot.key, w, h, on)
        if key not in self.cards and time.monotonic() > self.late:
            self.dirty = True  # the page first, this one next time
            return self.box(w, h, 1.2, (*WHITE, 255 if on else 22))
        return self.cards.fetch(key, make)

    def draw_control(self, image, control, end, h, on, accent):
        kind = control.get("type")
        pen = ImageDraw.Draw(image)

        def span(wide):
            at = end - wide
            return image.width - end if self.rtl else at
        if kind == "toggle":
            w, tall = self.px(4.4), self.px(2.5)
            x, y = span(w), (h - tall) // 2
            track = self.rounded(w, tall, tall // 2, (63, 191, 127)
                                 if control["on"] else (120, 124, 140))
            image.alpha_composite(track, (round(x), y))
            knob = tall - self.px(.6)
            dot = self.rounded(knob, knob, knob // 2, WHITE)
            gap = (tall - knob) // 2
            image.alpha_composite(dot, (round(
                x + (w - knob - gap if control["on"] != self.rtl else gap)),
                y + gap))
            return end - w - self.px(1)
        if kind == "range":
            w, tall = self.px(15), max(3, self.px(.55))
            x, y = span(w), (h - tall) // 2
            pen.rounded_rectangle((x, y, x + w, y + tall), tall // 2,
                                  fill=(190, 192, 200) if on
                                  else (90, 94, 110))
            part = (control["value"] - control["min"]) / (
                control["max"] - control["min"])
            if part > 0:
                a = x + w * (1 - part) if self.rtl else x
                pen.rounded_rectangle((a, y, a + max(tall, w * part),
                                       y + tall), tall // 2,
                                      fill=DARK if on else accent)
            return end - w - self.px(1)
        if kind == "choice":
            side = self.px(1.7)
            glyph = self.icon_image("back" if self.rtl else "next", side,
                                    DARK if on else accent)
            image.alpha_composite(glyph, (round(span(side)), (h - side) // 2))
            return end - side - self.px(.8)
        return end

    def card(self, spot, on):
        """Picture card, with its ring when focused (margin `edge`)."""
        if on:
            return self.lifted(spot)
        item = spot.item
        w, h = round(spot.w), round(spot.h)
        app = item.get("kind") == "app"
        art = self.picture(item["image"]) if item.get("image") else None
        state = art is not None and art is not False

        def make():
            base = mix(rgb(THEMES[self.boot["settings"]["theme"]][1]),
                       WHITE, .11)
            color = rgb(item["color"]) if item.get("color") else base
            face = Image.new("RGB", (w, h), color)
            if app:
                shine = Image.linear_gradient("L").resize((w, h)).point(
                    lambda v: max(0, 24 - v // 5))
                face.paste(WHITE, (0, 0), shine)
            logo = app or spot.style in ("channel", "grid")
            if state and logo:
                pic = art.convert("RGBA")
                room = (w * (.66 if app else .62), h * (.5 if app else .58))
                ratio = min(room[0] / pic.width, room[1] / pic.height)
                pic = pic.resize((max(1, round(pic.width * ratio)),
                                  max(1, round(pic.height * ratio))),
                                 Image.LANCZOS)
                face.paste(pic, ((w - pic.width) // 2, (h - pic.height) // 2),
                           pic)
            elif state:
                pic = art.convert("RGB")
                ratio = max(w / pic.width, h / pic.height)
                pic = pic.resize((round(pic.width * ratio) + 1,
                                  round(pic.height * ratio) + 1))
                face.paste(pic, ((w - pic.width) // 2,
                                 (h - pic.height) // 2))
            elif art is not False:
                self.wordmark(face, item, spot.style, logo, color)
            if spot.style == "banner":
                self.draw_banner(face, item)
            if item.get("progress") is not None:
                self.draw_progress(face, item["progress"])
            if item.get("badge"):
                self.draw_badge(face, item["badge"])
            face.putalpha(self.rounded(w, h, self.px(1.1), WHITE)
                          .getchannel("A"))
            return self.surface(face)
        if not spot.key:
            spot.key = dump({k: item.get(k) for k in (
                "title", "image", "icon", "color", "badge", "progress",
                "kind", *(["subtitle"] if spot.style == "banner" else []))})
        key = ("card", spot.key, w, h, state if art is not False else "wait")
        if key not in self.cards and time.monotonic() > self.late:
            self.dirty = True  # the page first, this one next time
            return self.box(w, h, 1.1, (*WHITE, 26)), 0, 0, 0
        return self.cards.fetch(key, make), 0, 0, 0

    def lifted(self, spot):
        """The focused card: the same picture, larger, in a ring."""
        flat, *_ = self.card(spot, False)
        w, h = round(spot.w * 1.07), round(spot.h * 1.07)
        edge = self.px(.6)
        line, radius = max(2, edge // 3), self.px(1.1)

        def ring():
            out = self.rounded(w + 2 * edge, h + 2 * edge, radius + edge,
                               WHITE)
            out.alpha_composite(self.rounded(
                w + 2 * line, h + 2 * line, radius + line, DARK),
                (edge - line, edge - line))
            return self.surface(out)

        def make():
            out = self.cards.fetch(("ring", w, h), ring).copy()
            out.blit(pygame.transform.smoothscale(flat, (w, h)),
                     (edge, edge))
            return self.quick(out)
        return self.cards.fetch(("on", flat, w, h), make), \
            edge, (w - spot.w) / 2, (h - spot.h) / 2

    def wordmark(self, face, item, style, logo, color):
        w, h = face.size
        light = sum(color) > 480
        if item.get("icon") and not (logo and item["icon"] == "live"):
            side = min(round(h * .42), self.px(4.2))
            glyph = self.icon_image(item["icon"], side, INK)
            face.paste(glyph, ((w - side) // 2, (h - side) // 2), glyph)
            return
        size = self.px(4 if style == "board" else 1.6)
        lines = self.fonts.wrap(item["title"], size, 600, w * .84)[:2]
        lines = [self.fonts.fit(ln, size, 600, w * .9) for ln in lines]
        top = h / 2 - len(lines) * size * .6
        for n, line in enumerate(lines):
            wide = self.fonts.width(line, size, 600)
            self.fonts.draw(face, ((w - wide) / 2, top + size * (
                .95 + 1.2 * n)), line, size, DARK if light else INK, 600,
                self.rtl)

    def draw_banner(self, face, item):
        """A large picture with its name on it."""
        w, h = face.size
        shade = Image.linear_gradient("L").resize((w, h)).point(
            lambda v: max(0, int((v - 90) * 1.35)))
        face.paste(DARK, (0, 0), shade)
        pad, size = self.px(1.5), self.px(1.9)
        y = h - pad - self.px(.2)
        if item.get("progress") is not None:
            y -= self.px(.8)
        for text, big, weight, color in (
                (item.get("subtitle"), self.px(1.25), 400, (214, 218, 232)),
                (item["title"], size, 600, WHITE)):
            if not text:
                continue
            text = self.fonts.fit(text, big, weight, w - 2 * pad)
            x = w - pad - self.fonts.width(text, big, weight) \
                if self.rtl else pad
            self.fonts.draw(face, (x, y), text, big, color, weight, self.rtl)
            y -= big * 1.45

    def draw_progress(self, face, part):
        w, h = face.size
        pad, tall = self.px(.8), max(3, self.px(.4))
        pen = ImageDraw.Draw(face)
        y = h - pad - tall
        pen.rounded_rectangle((pad, y, w - pad, y + tall), tall // 2,
                              fill=(120, 122, 134))
        fill = max(tall, (w - 2 * pad) * min(100, part) / 100)
        start = w - pad - fill if self.rtl else pad
        accent = rgb(THEMES[self.boot["settings"]["theme"]][0])
        pen.rounded_rectangle((start, y, start + fill, y + tall), tall // 2,
                              fill=accent)

    def draw_badge(self, face, text):
        size = self.px(1.05)
        done = text == "✓"
        wide = self.px(1.8) if done else \
            round(self.fonts.width(text, size, 500)) + self.px(1.3)
        tall = self.px(1.8)
        x = self.px(.6) if self.rtl else face.width - wide - self.px(.6)
        tag = self.rounded(wide, tall, self.px(.5), (0, 0, 0, 190))
        face.paste(tag, (x, self.px(.6)), tag)
        if done:
            mark = self.icon_image("check", self.px(1.3), WHITE)
            face.paste(mark, (x + (wide - mark.width) // 2, self.px(.6)
                              + (tall - mark.height) // 2), mark)
            return
        self.fonts.draw(face, (x + self.px(.65), self.px(.6) + tall * .72),
                        text, size, WHITE, 500, self.rtl)

    PATIENCE = .06  # seconds of new cards in one picture

    def look_ahead(self):
        """Nothing to do: prepare a card that the next key may show.
        True while some are left."""
        while self.ahead and self.cards.used < self.cards.limit * .7:
            spot, on = self.ahead.pop()
            before = len(self.cards)
            self.late = float("inf")
            if spot.style in BUTTONS:
                self.pill(spot, on)
            elif not on:
                self.card(spot, False)
            if spot.label:
                self.words(spot.item["title"], 1.3, INK, 500, spot.w)
            if len(self.cards) != before:
                return True
        self.ahead = []
        return False

    def plan_ahead(self):
        """The cards around the focus, the nearest last."""
        if not self.spots:
            return
        here = self.spots[max(0, self.focus)]
        near = sorted((s for s in self.spots if abs(s.y - here.y)
                       < self.height * 1.2 and abs(self.view_x(s) - here.x)
                       < self.width * 1.5),
                      key=lambda s: -abs(s.y - here.y) - abs(s.x - here.x))
        self.ahead = [(s, on) for s in near[-40:] for on in (False, True)]

    # -- frames -------------------------------------------------------------------------------------
    def paint_background(self):
        s = self.boot["settings"]
        plain = not (self.view and (self.view.get("home")
                                    or self.view.get("wizard")))
        key = (s["wallpaper"], s["wallpaperUrl"], plain)
        if self.background and self.background[0] == key:
            return self.window.blit(self.background[1], (0, 0))
        base = rgb(THEMES[s["theme"]][1])
        ready = True
        if s["highContrast"]:
            image = Image.new("RGB", (self.width, self.height))
        else:
            image = None
            if s["wallpaperUrl"]:
                image = self.picture(s["wallpaperUrl"], big=True)
                ready = image is not False
            if not image:
                image = Image.open(SHELL / f"wallpaper/{s['wallpaper']}.jpg")
                image.draft("RGB", (self.width, self.height))
            image = image.convert("RGB").resize((self.width, self.height))
            shade = Image.linear_gradient("L").resize(image.size).point(
                (lambda v: 200) if plain else
                (lambda v: min(245, 40 + int(v * 1.05))))
            image.paste(base, (0, 0), shade)
        surface = self.surface(image)
        if ready:
            self.background = (key, surface)
        self.window.blit(surface, (0, 0))
        return None

    def draw(self):
        if self.saver:
            return self.draw_saver()
        if self.layers:
            self.draw_layer(self.layers[-1])
        else:
            self.draw_screen()
        self.draw_osd()
        return None

    def draw_screen(self, whole=False):
        self.late = float("inf") if whole else time.monotonic() + self.PATIENCE
        if self.slide:
            self.draw_slide()
        else:
            self.paint_background()
            if self.view:
                self.draw_page()
            if self.scroll < 3 * self.u or self.search or \
                    self.tab is not None:
                self.draw_header()
            if self.view:
                self.draw_tip()
            if getattr(self, "slow_at", 0) and time.time() > self.slow_at:
                text = self.words(self.t("loading"), 1.8, DIM)
                self.window.blit(text, ((self.width - text.get_width()) // 2,
                                        self.height * .9))

    def draw_layer(self, layer):
        """A dialog. What is behind it, and all of it that a key press
        does not change, is painted once: a Pi 3 or Zero cannot blend
        the whole screen again for each key."""
        state = (layer, layer.state(), self.width, self.height, self.u,
                 self.boot["settings"]["theme"])
        if self.under is None or self.under[0] != state:
            if self.behind is None or self.behind[0] != state[2:]:
                self.draw_screen(whole=True)
                veil = pygame.Surface((self.width, self.height))
                veil.fill((4, 5, 11))
                veil.set_alpha(190)
                self.window.blit(veil, (0, 0))
                self.behind = (state[2:], self.window.copy())
            else:
                self.window.blit(self.behind[1], (0, 0))
            layer.draw()
            self.under = (state, self.window.copy())
        else:
            self.window.blit(self.under[1], (0, 0))
        layer.draw_focus()

    def draw_header(self):
        u, y = self.u, self.over_y
        accent = rgb(THEMES[self.boot["settings"]["theme"]][0])
        x = self.margin
        self.put(self.icon("feather", 2.4, accent), x, y + 2.6 * u)
        brand = self.words("PlumeTV", 1.75, INK, 600)
        self.put(brand, x + 2.9 * u, y + 2.55 * u)
        x += brand.get_width() + 5 * u
        wizard = self.view and self.view.get("wizard")
        if not wizard:
            for n, (path, key) in enumerate(TABS):
                on, here = self.tab == n, self.here() == n
                text = self.words(self.t(key), 1.4, DARK if on else INK
                                  if here else DIM, 500)
                wide = text.get_width() + 5.4 * u
                if on or here:
                    self.put(self.box(wide, 3.3 * u, 1.6, (*WHITE, 255) if on
                                      else (*WHITE, 28)), x, y + 2.1 * u)
                self.put(self.icon(path, 1.7, DARK if on else INK if here
                                   else DIM), x + 1.4 * u, y + 2.9 * u)
                self.put(text, x + 3.8 * u, y + 2.75 * u)
                x += wide + .5 * u
        x = self.width - self.margin
        s = self.boot["settings"]
        if not wizard:
            name = self.boot["profile"]["name"][:1].upper()
            x -= 3.1 * u
            self.put(self.box(3.1 * u, 3.1 * u, 1.55, accent), x, y + 2.2 * u)
            letter = self.words(name, 1.4, DARK, 600)
            self.put(letter, x + (3.1 * u - letter.get_width()) / 2,
                     y + 2.75 * u)
            x -= 1.6 * u
        if s["showClock"]:
            text = self.words(self.clock(), 1.9, INK, 500)
            x -= text.get_width()
            self.put(text, x, y + 2.4 * u)
            x -= 1.6 * u
        weather = self.boot.get("weather")
        if weather:
            text = self.words(weather["text"], 1.4)
            x -= text.get_width()
            self.put(text, x, y + 2.8 * u)
            x -= 2.3 * u
            self.put(self.icon(weather["icon"], 1.9, INK), x, y + 2.8 * u)
            x -= 1.4 * u
        if self.boot.get("nowPlaying"):
            self.put(self.icon("music", 1.8, accent), x - 1.8 * u,
                     y + 2.8 * u)

    def clock(self):
        now = datetime.now()
        if self.boot["settings"]["timeFormat"] == "12h":
            return now.strftime("%I:%M %p").lstrip("0")
        return now.strftime("%H:%M")

    def date(self):
        days = self.t("weekdays").split(",")
        now = datetime.now()
        return f"{days[now.weekday() % len(days)]} {now.day:02d}/" \
               f"{now.month:02d}"

    def draw_page(self):
        u, data = self.u, self.view
        top = -self.scroll
        y = 8.5 * u + self.over_y + top
        if data["layout"] == "search":
            self.draw_search()
        elif data.get("home"):
            spot = self.spots[self.focus] if self.focus >= 0 else None
            rich = spot and not spot.item.get("kind")
            title = spot.item["title"] if rich else self.t("greeting")
            under = spot.item.get("subtitle", "") if rich else self.date()
            if self.boot["settings"]["language"] and not rich and \
                    not (datetime.now().hour >= 18
                         or datetime.now().hour < 5):
                title, under = self.date().capitalize(), ""
            self.put(self.words(title, 4.4, INK, 600, 75 * u), self.margin,
                     y + 4 * u)
            note = spot.item.get("note") if rich else ""
            if note:  # two lines on what it is
                under = ""
                for n, line in enumerate(self.fonts.wrap(
                        note[:400], self.px(1.5), 400, 74 * u)[:2]):
                    self.put(self.words(line, 1.5, DIM), self.margin,
                             y + (9.6 + 2.2 * n) * u)
            if under:
                self.put(self.words(under, 1.7, DIM), self.margin,
                         y + 10 * u)
        elif not data["title"] or (data.get("hero") or {}).get("title"):
            pass
        else:
            if data.get("wizard"):
                accent = rgb(THEMES[self.boot["settings"]["theme"]][0])
                for n in range(data["steps"]):
                    self.put(self.box(3.2 * u, .5 * u, .25, accent if
                                      n <= data["step"] else (*WHITE, 60)),
                             self.margin + n * 3.9 * u, y)
                y += 1.6 * u
            self.put(self.words(data["title"], 3.3, INK, 600,
                                self.width - 2 * self.margin), self.margin, y)
            if data.get("subtitle"):
                self.put(self.words(data["subtitle"], 1.5, DIM), self.margin,
                         y + 4.6 * u)
        if data.get("hero"):
            self.draw_hero(data["hero"], self.head_end + top)
        if data["layout"] == "text":
            line = 2.1 * u
            for n, text in enumerate(self.text_lines):
                at = self.head_end + n * line + top
                if text and -line < at < self.height:
                    self.put(self.words(text, 1.35, DIM), self.margin, at)
        elif not self.spots and (data.get("empty") or (
                self.search and self.search["text"])):
            text = self.words(data.get("empty") or self.t("no_results"), 1.9,
                              DIM, 400, self.width - 2 * self.margin)
            mid = self.left + (self.width - self.margin - self.left) / 2
            self.put(self.icon("feather", 5, DIM), mid - 2.5 * u,
                     self.height * .42)
            self.put(text, mid - text.get_width() / 2, self.height * .55)
        self.draw_rows(top)

    def draw_rows(self, top):
        focus = self.focus if self.tab is None and not (
            self.search and self.search["active"]) else -1
        if self.search:
            clip = pygame.Rect(0 if self.rtl else self.left - self.u * 1.5, 0,
                               self.width - self.left + self.u * 1.5,
                               self.height)
            self.window.set_clip(clip)
        for index, row in enumerate(self.rows):
            if row["title"] and -4 * self.u < row["y"] + top < self.height:
                on = focus >= 0 and self.spots[focus].row == index
                self.put(self.words(row["title"], 1.6, INK if on else DIM,
                                    500), self.left, row["y"] + top)
        front = None
        for n, spot in enumerate(self.spots):
            y = spot.y + top
            if y > self.height or y + spot.h + spot.label < 0:
                continue
            x = spot.x - (self.shift.get(spot.row, 0)
                          if self.rows[spot.row]["slides"] else 0)
            if x > self.width or x + spot.w < 0:
                continue
            if n == focus:
                front = (spot, x, y)
            else:
                self.draw_spot(spot, x, y, False)
        if front:  # the focused card overlaps its neighbours
            self.draw_spot(*front, True)
        self.window.set_clip(None)

    def draw_tip(self):
        """Many people never learn that a card has options."""
        if self.tab is not None or not 0 <= self.focus < len(self.spots) or \
                not self.spots[self.focus].item.get("menu") or \
                (self.search and self.search["active"]):
            return
        text = self.words(self.t("hold_ok"), 1.2, INK, 500)
        w, h = text.get_width() + 2.4 * self.u, 2.9 * self.u
        x = self.margin if self.rtl else self.width - self.margin - w
        y = self.height - h - 1.2 * self.u - self.over_y
        self.put(self.box(w, h, 1.4, (*DARK, 215)), x, y)
        self.put(text, x + 1.2 * self.u, y + .62 * self.u)

    def draw_spot(self, spot, x, y, on):
        if spot.style in BUTTONS:
            return self.put(self.pill(spot, on), x, y)
        surface, edge, dx, dy = self.card(spot, on)
        self.put(surface, x - dx - edge, y - dy - edge)
        if not spot.label:
            return None
        room = spot.w
        title = self.words(spot.item["title"], 1.3, DIM if spot.style == "app"
                           and not on else INK, 500, room)
        centre = spot.style in ("app", "appgrid", "square")
        at = y + spot.h + self.u * (1.1 if on else .8)
        self.put(title, x + (room - title.get_width()) / 2 if centre else x,
                 at)
        if spot.item.get("subtitle") and spot.label > 3 * self.u:
            sub = self.words(spot.item["subtitle"], 1.15, DIM, 400, room)
            self.put(sub, x + (room - sub.get_width()) / 2 if centre else x,
                     at + 1.75 * self.u)
        return None

    def draw_hero(self, hero, y):
        u, x = self.u, self.margin
        poster, plain = hero.get("poster"), hero.get("plain")
        w, h = ((26, 26) if plain else (19, 28.5) if poster else
                (27, 15.2) if hero.get("image") else (11, 11))
        if hero.get("image") or hero.get("icon"):
            item = {"title": hero["title"], "image": hero.get("image"),
                    "color": "#ffffff" if plain else hero.get("color"),
                    "icon": hero.get("icon") or (None if hero.get("image")
                                                 and not poster else "video"),
                    "kind": None if poster else "app"}
            surface, *_ = self.card(Spot(
                {k: v for k, v in item.items() if v}, "hero", 0, 0, 0,
                w * u, h * u, 0), False)
            self.put(surface, x, y)
            x += (w + 4) * u
        room = self.width - x - self.margin
        size = 2.4 if plain else 1.5
        lines = self.fonts.wrap(hero.get("text", ""), self.px(size), 400,
                                min(room, 62 * u))[:9] \
            if hero.get("text") else []
        total = 4.8 + (2.6 if hero.get("subtitle") else 0) + \
            len(lines) * size * 1.5
        at = y + max(0, (h - total) / 2) * u
        self.put(self.words(hero["title"], 3.9, INK, 600, room), x, at)
        at += 5.4 * u
        if hero.get("subtitle"):
            accent = rgb(THEMES[self.boot["settings"]["theme"]][0])
            self.put(self.words(hero["subtitle"], 1.5, accent, 500, room), x,
                     at)
            at += 2.7 * u
        for line in lines:
            if line:
                self.put(self.words(line, size, INK if plain else DIM), x, at)
            at += size * 1.5 * u

    def draw_search(self):
        u, x, y = self.u, self.margin, 8.5 * self.u + self.over_y
        self.put(self.box(40 * u, 5 * u, 1.3, (*WHITE, 30)), x, y)
        self.put(self.icon("search", 2.2, DIM), x + 1.5 * u, y + 1.4 * u)
        text = self.search["text"]
        self.put(self.words((text + "|") if text else self.t("search_hint"),
                            1.8, INK if text else DIM, 400, 34 * u),
                 x + 4.6 * u, y + 1.2 * u)
        self.search["kb"].draw(x, y + 6.6 * u, 40 * u, 4 * u,
                               self.search["active"] and self.tab is None)

    def draw_slide(self):
        self.window.fill((0, 0, 0))
        images = self.view["images"]
        if not images:
            return
        at = self.slide["at"]
        art = self.picture(images[at])
        if art:
            ratio = min(self.width / art.width, self.height / art.height)
            size = (round(art.width * ratio), round(art.height * ratio))
            made = self.cards.fetch(("slide", images[at]), lambda:
                                    self.surface(art.convert("RGB")
                                                 .resize(size)))
            self.window.blit(made, ((self.width - size[0]) // 2,
                                    (self.height - size[1]) // 2))
        self.picture(images[(at + 1) % len(images)])  # get the next ready

    def draw_saver(self):
        self.window.fill((0, 0, 0))
        if self.saver.get("black"):
            return
        if "image" not in self.saver:
            names = [p for p in sorted((SHELL / "wallpaper").glob("*.jpg"))]
            image = Image.open(random.choice(names))
            image.draft("RGB", (self.width, self.height))
            image = image.convert("RGB").resize((self.width, self.height))
            self.saver["image"] = self.surface(image.point(
                lambda v: v * 55 // 100))
        self.window.blit(self.saver["image"], (0, 0))
        clock = self.words(self.clock(), 9.5, INK, 300)
        x = self.saver["x"] * (self.width - clock.get_width() - 12 * self.u)
        y = self.saver["y"] * (self.height - 24 * self.u)
        self.window.blit(clock, (x + 6 * self.u, y + 4 * self.u))
        self.window.blit(self.words(self.date(), 2.2, INK),
                         (x + 6.4 * self.u, y + 17 * self.u))

    def draw_osd(self):
        u, now = self.u, time.time()
        if self.busy and now > self.busy_at and not self.toast_text:
            self.toast(self.t("loading"), "clock")
        if self.toast_text and now < self.toast_end:
            text, icon = self.toast_text
            words = self.words(text, 1.5, DARK, 500, self.width * .8)
            wide = words.get_width() + 7.4 * u
            x, y = (self.width - wide) / 2, self.height - 8.5 * u
            self.put(self.box(wide, 4.4 * u, 2.2, (244, 246, 255)), x, y)
            self.put(self.icon(icon, 2, DARK), x + 1.9 * u, y + 1.2 * u)
            self.put(words, x + 5 * u, y + 1.1 * u)
        elif self.toast_text:
            self.toast_text = None
        if self.volume_info and now < self.volume_end:
            x, y = self.width - 9.4 * u, self.height / 2 - 13 * u
            level = 0 if self.volume_info["muted"] else \
                self.volume_info["volume"]
            self.window.blit(self.box(5.4 * u, 26 * u, 2.6, (23, 26, 43)),
                             (x, y))
            pygame.draw.rect(self.window, (80, 84, 104), (
                x + 2.3 * u, y + 2 * u, .8 * u, 18 * u))
            pygame.draw.rect(self.window, WHITE, (
                x + 2.3 * u, y + (2 + 18 * (1 - level / 100)) * u, .8 * u,
                18 * u * level / 100))
            self.window.blit(self.icon("mute" if self.volume_info["muted"]
                                       else "sound", 2, INK),
                             (x + 1.7 * u, y + 21.8 * u))
        elif self.volume_info:
            self.volume_info = None
        if self.night_now():
            warm = self.cards.fetch(("night",), self.warm)
            self.window.blit(warm, (0, 0), special_flags=pygame.BLEND_MULT)

    def night_now(self):
        mode, hour = self.boot["settings"]["nightMode"], datetime.now().hour
        return mode == "on" or (mode == "auto" and (hour >= 21 or hour < 7))

    def warm(self):
        out = pygame.Surface((self.width, self.height))
        out.fill((255, 216, 170))
        return out

    # -- main loop -------------------------------------------------------------------------------------
    def typed(self, event):
        """The character of a key: SDL only knows US keyboards here."""
        keys = self.keymaps.get(LAYOUTS.get(
            self.boot["settings"].get("country"), "us"), {})
        row = keys.get(str(SCAN.get(getattr(event, "scancode", 0))))
        if not row:
            return event.unicode
        shift = bool(event.mod & pygame.KMOD_SHIFT)
        if event.mod & pygame.KMOD_CAPS and row[0].isalpha():
            shift = not shift
        graph = event.mod & pygame.KMOD_RALT
        return row.ljust(4)[(2 if graph else 0) + shift].strip()

    def handle(self, event):
        if event.type == pygame.KEYDOWN:
            if self.wake():
                return
            name = KEYS.get(event.key)
            top = self.layers[-1] if self.layers else None
            if event.key == pygame.K_BACKSPACE:
                if isinstance(top, TypeBox):
                    top.text = top.text[:-1]
                elif self.search and self.search["text"]:
                    self.search_text(self.search["text"][:-1])
                else:
                    self.press("back")
                self.dirty = True
            elif name == "ok" and isinstance(top, TypeBox) and top.typed:
                top.finish()
                self.dirty = True
            elif name:
                if isinstance(top, TypeBox):
                    top.typed = False
                self.press(name)
            elif event.key in PLAY_KEYS or (
                    event.key == pygame.K_SPACE and not self.search
                    and not isinstance(top, TypeBox)):
                self.press("play")
            elif not event.mod & (pygame.KMOD_CTRL | pygame.KMOD_META):
                char = self.typed(event)
                if char and char.isprintable():
                    self.type_text(char)
        elif event.type == pygame.MOUSEMOTION:
            pygame.mouse.set_visible(True)
            self.mouse_end = time.time() + 3
            self.wake()
        elif event.type == pygame.MOUSEBUTTONDOWN:
            self.wake()
            self.click(event.pos, event.button)
        elif event.type == pygame.MOUSEWHEEL:
            self.press("up" if event.y > 0 else "down")
        elif event.type in (pygame.WINDOWEXPOSED, pygame.WINDOWSHOWN):
            self.dirty = True

    def click(self, pos, button):
        if button == 3:
            return self.press("back")
        if button != 1 or self.layers or self.slide:
            return self.press("ok") if button == 1 else None
        x = self.width - pos[0] if self.rtl else pos[0]
        if self.search and x < self.left:
            return self.search["kb"].click(x, pos[1])
        for n, spot in enumerate(self.spots):
            at = spot.x - (self.shift.get(spot.row, 0)
                           if self.rows[spot.row]["slides"] else 0)
            if at <= x <= at + spot.w and \
                    0 <= pos[1] + self.scroll - spot.y <= spot.h:
                self.tab = None
                self.set_focus(n)
                return self.activate(spot.item)
        return None

    def timers(self):
        """Time-driven changes; returns seconds until the next one."""
        now = time.time()
        minute = datetime.now().minute
        if minute != getattr(self, "minute", None):
            self.minute = minute
            self.dirty = True
            if self.saver and not self.saver.get("black"):
                self.saver.update(x=random.random(), y=random.random())
            if minute % 10 == 0:
                self.load_boot()
        due = [60 - datetime.now().second]
        limit = self.boot["settings"]["screensaverMin"] * 60
        if limit and not self.saver and not self.slide and \
                now - self.last_input > limit:
            self.saver = {"x": .1, "y": .7}
            self.dirty = True
        if self.refresh_at and not self.layers:
            if now >= self.refresh_at:
                self.show(keep=True)
            else:
                due.append(self.refresh_at - now)
        if self.search and self.search["due"]:
            if now >= self.search["due"]:
                self.run_search(self.search.get("again", False))
            else:
                due.append(self.search["due"] - now)
        if self.slide and self.slide["playing"] and self.view["images"]:
            if now >= self.slide["next"]:
                self.slide.update(next=now + 8, at=(self.slide["at"] + 1)
                                  % len(self.view["images"]))
                self.dirty = True
            else:
                due.append(self.slide["next"] - now)
        for info, end in ((self.toast_text, self.toast_end),
                          (self.volume_info, self.volume_end)):
            if info:
                due.append(end - now)
                self.dirty |= now >= end
        if getattr(self, "slow_at", 0):
            due.append(max(.05, self.slow_at - now))
            self.dirty |= now >= self.slow_at
        if self.busy:
            due.append(max(.1, self.busy_at - now))
            self.dirty |= now > self.busy_at and not self.toast_text
        if getattr(self, "mouse_end", 0) and now > self.mouse_end:
            pygame.mouse.set_visible(False)
            self.mouse_end = 0
        return max(.02, min(due))

    def drain(self):
        while True:
            try:
                done, result = self.calls.get_nowait()
            except queue.Empty:
                return
            done(result)

    def give_screen(self):
        """Let a player or an app have the display, then take it back."""
        pygame.display.quit()
        self.window = None
        self.released.set()
        self.resume.wait()
        self.last_input = time.time()
        self.saver = None
        self.open_display()

    def frame(self):
        if not self.layers:
            self.behind = self.under = None
        began = time.monotonic()
        self.draw()
        pygame.display.flip()
        # For the report: how fast this very board draws.
        self.slowest = max(self.slowest, time.monotonic() - began)

    def start(self):
        self.boot = api("/api/boot")
        self.open_display()
        if not self.boot["onboarded"]:
            self.stack = [{"path": self.boot.get("start", "welcome")}]
        threading.Thread(target=self.picture_worker, daemon=True).start()
        self.show()
        if self.boot["onboarded"]:
            self.learn_tabs()

    def turn(self):
        """step(), but a mistake in one page or key must never take the
        whole interface, and what the viewer was typing, with it."""
        try:
            going = self.step()
            self.failures = 0
            return going
        except Exception:
            self.failures = getattr(self, "failures", 0) + 1
            if self.failures > 5:  # not passing: start again cleanly
                raise
            traceback.print_exc()
            self.held = self.waiting = None
            time.sleep(.1)
            return True

    def step(self):
        """One turn of the loop."""
        if self.release.is_set():
            self.give_screen()
        if not pygame.display.get_init():
            self.open_display()
        moving = self.animate()
        wait = self.timers()
        idle = not (self.dirty or moving or self.layers or self.saver
                    or self.slide)
        if self.dirty or moving:
            self.dirty = False
            self.frame()
            if moving or self.dirty:
                wait = .001
            if not moving and not self.layers:
                self.plan_ahead()
                wait = min(wait, .05)
        elif idle and self.ahead and self.calls.empty() and \
                self.look_ahead():
            wait = .001
        if self.held:
            wait = min(wait, self.held[1] - time.monotonic())
        event = pygame.event.wait(max(1, int(min(wait, 1) * 1000)))
        while event.type != pygame.NOEVENT:
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN:
                self.held = (event, time.monotonic() + .38)
            elif event.type == pygame.KEYUP and self.held and \
                    event.key == self.held[0].key:
                self.held = None
                self.ok_released()
            self.handle(event)
            event = pygame.event.poll()
        # Every release was read: what is left is really held down.
        if self.held and time.monotonic() >= self.held[1]:
            self.held = (self.held[0], time.monotonic() + .095)
            if KEYS.get(self.held[0].key) != "ok":
                self.handle(self.held[0])
            elif self.waiting and time.monotonic() >= self.waiting[1]:
                item, self.waiting = self.waiting, None
                self.open_menu(item[0])
                self.dirty = True
        self.drain()
        return True


class Keyboard:
    """On-screen keyboard for the search page and the dialogs."""
    GLYPHS = {"⇧": "shift", "⌫": "backspace", "␣": "space", "✓": "check"}
    WIDE = {"⇧": 1.5, "⌫": 1.5, "␣": 4, "✓": 2.2}
    ADDRESS = [".com", ".fr", "/", ":", "-", "http://"]

    def __init__(self, ui, inline=False, digits=False, box=None):
        self.ui, self.inline, self.digits, self.box = ui, inline, digits, box
        self.shift, self.page = False, "abc"
        self.at = [0, 1] if digits else [2, 4]  # the middle: close to all
        self.build()

    @property
    def secret(self):
        return bool(self.box and self.box.prompt.get("secret"))

    @property
    def address(self):
        """The answer is an address: http://... or 192.168..."""
        return bool(self.box and re.match(
            r"https?:|\d+\.", self.box.prompt.get("initial") or ""))

    def build(self):
        ui = self.ui
        if self.digits:
            self.rows = [list("123"), list("456"), list("789"),
                         ["⌫", "0", "✓"]]
            return
        layouts = ui.keyboards["layouts"]
        letters = layouts.get(ui.boot["settings"]["language"], layouts["en"])
        latin = "a" <= min(letters[0]) <= "z"
        accents = "".join(letters[3:]) if latin else ""
        if self.page == "123":
            rows = ui.keyboards["symbols"][1:]
        elif self.page == "éà":
            wide = min(10, max(5, -(-len(accents) // 3)))
            rows = [accents[n:n + wide] for n in range(0, len(accents), wide)]
        elif latin:
            rows = letters[:3]
        else:  # names and passwords also need these
            rows = ["qwertyuiop", "asdfghjkl", "zxcvbnm",
                    *([] if self.secret else letters)]
        rows = [list(r) for r in ["1234567890", *rows]]
        rows[-1] = ["⇧", *rows[-1], "⌫"]
        if self.address:
            rows.append(self.ADDRESS)
        rows.append([*(["123", "éà"] if self.page == "abc" and accents and
                       not self.secret else
                       ["123"] if self.page == "abc" else ["abc"]),
                     "@", "␣", ".", *([] if self.inline else ["✓"])])
        self.rows = rows
        self.at[0] = min(self.at[0], len(self.rows) - 1)
        self.at[1] = min(self.at[1], len(self.rows[self.at[0]]) - 1)

    def text(self, value=None):
        if self.box:
            if value is not None:
                self.box.text = value
            return self.box.text
        if value is not None:
            self.ui.search_text(value)
        return self.ui.search["text"]

    def push(self, key):
        if key == "⇧":  # once: one letter; twice: until pressed again
            self.shift = {False: True, True: "lock"}.get(self.shift, False)
        elif key in ("123", "abc", "éà"):
            self.page = key
            self.build()
        elif key == "⌫":
            self.text(self.text()[:-1])
        elif key == "✓":
            self.box.finish()
        else:
            self.text(self.text() + (" " if key == "␣" else key.upper()
                                     if self.shift and len(key) == 1
                                     else key))
            if self.shift != "lock":
                self.shift = False

    def key(self, name):
        row = self.rows[self.at[0]]
        if name == "ok":
            self.push(row[self.at[1]])
        elif name in ("left", "right"):
            n = self.at[1] + (1 if (name == "right") != self.ui.rtl else -1)
            if 0 <= n < len(row):
                self.at[1] = n
            elif not self.inline:
                self.at[1] = n % len(row)
            elif n > 0 and self.ui.spots:
                self.ui.search["active"] = False
                self.ui.set_focus(0)
        elif name in ("up", "down"):
            n = self.at[0] + (1 if name == "down" else -1)
            if n < 0 and self.inline:
                self.ui.tab = self.ui.here()
            elif n < len(self.rows) or not self.inline:
                n %= len(self.rows)
                self.at = [n, self.under(row, self.at[1], self.rows[n])]
        elif name == "play" and self.box:
            self.box.finish()

    def widths(self, row):
        return [1 if self.digits else self.WIDE.get(k, 1) for k in row]

    def under(self, row, at, other):
        """The key of the other row in front of this one."""
        def middles(keys):
            sizes, left = self.widths(keys), 0
            for size in sizes:
                yield (left + size / 2) / sum(sizes)
                left += size
        here = list(middles(row))[at]
        return min(enumerate(middles(other)),
                   key=lambda m: abs(m[1] - here))[0]

    def click(self, x, y):
        for (left, top, wide, tall), key in getattr(self, "areas", ()):
            if left <= x <= left + wide and top <= y <= top + tall:
                self.push(key)
                self.ui.dirty = True

    def draw(self, x, y, width, tall, active):
        gap = self.ui.u * .5
        self.areas = []
        for r, row in enumerate(self.rows):
            parts = self.widths(row)
            unit = (width - gap * (len(row) - 1)) / sum(parts)
            left = x
            for c, key in enumerate(row):
                wide = unit * parts[c]
                self.draw_key((left, y, wide, tall), key,
                              active and [r, c] == self.at)
                self.areas.append(((left, y, wide, tall), key))
                left += wide + gap
            y += tall + gap

    def draw_key(self, area, key, on):
        ui, (x, y, wide, tall) = self.ui, area
        held = key == "⇧" and self.shift
        ui.put(ui.box(wide, tall, .8, (*WHITE, 255) if on else (
            *WHITE, (150 if held == "lock" else 70) if held else 26)), x, y)
        color = DARK if on else INK
        face = ui.icon(self.GLYPHS[key], 1.8, color) if key in \
            self.GLYPHS else ui.words(key.upper() if self.shift
                                      and len(key) == 1 else key,
                                      1.5, color, 500)
        ui.put(face, x + (wide - face.get_width()) / 2,
               y + (tall - face.get_height()) / 2)

    def draw_focus(self):
        n = sum(len(r) for r in self.rows[:self.at[0]]) + self.at[1]
        self.draw_key(*self.areas[n], True)


class TypeBox:
    def __init__(self, ui, prompt, done):
        self.ui, self.prompt, self.done = ui, prompt, done
        self.text, self.typed = prompt.get("initial", ""), False
        self.kb = Keyboard(ui, digits=prompt.get("digits"), box=self)
        self.phone = {}  # how to type with a phone instead
        self.tell({k: bool(prompt.get(k)) for k in ("secret", "digits")}
                  | {"title": prompt["title"]}, self.got_phone)

    def tell(self, args, done):
        self.ui.later(lambda: api("/api/action", {
            "action": "typing", "args": args}), done)

    def got_phone(self, out):
        if isinstance(out, dict) and out.get("phone"):
            self.phone, self.ui.dirty = out, True

    def close(self):
        self.ui.layers.remove(self)
        self.tell({}, lambda out: None)

    def finish(self):
        self.close()
        self.done(self.text)

    def key(self, name):
        if name == "back":
            self.close()
        elif name != "menu":
            self.kb.key(name)

    def state(self):
        phone = self.phone
        return self.kb.shift, self.kb.page, bool(phone), \
            bool(phone and self.ui.picture(phone["qr"]))

    def draw_phone(self, x, y):
        ui, u = self.ui, self.ui.u
        lines = ui.fonts.wrap(ui.t("type_phone"), ui.px(1.4), 600, 18 * u)[:3]
        ui.put(ui.box(22 * u, (25 + 2 * len(lines)) * u, 1.8,
                      (23, 26, 43)), x, y)
        image = ui.picture(self.phone["qr"])
        if image:
            side = int(18 * u)
            ui.put(ui.cards.fetch(("qr", self.phone["qr"], side), lambda:
                   ui.surface(image.convert("RGB").resize(
                       (side, side), Image.NEAREST))), x + 2 * u, y + 2 * u)
        for n, line in enumerate(lines):
            ui.put(ui.words(line, 1.4, INK, 600), x + 2 * u,
                   y + (21 + 2 * n) * u)
        ui.put(ui.words(self.phone["phone"].split("://")[-1].strip("/"),
                        1.4, DIM, 500, 18 * u), x + 2 * u,
               y + (21.4 + 2 * len(lines)) * u)

    def draw(self):
        ui, u = self.ui, self.ui.u
        wide = (34 if self.prompt.get("digits") else 74) * u
        tall = 4.6 * u
        high = (14.5 + len(self.kb.rows) * 5.1) * u
        x, y = (ui.width - wide) / 2, (ui.height - high) / 2
        if self.phone:
            x -= 12 * u
            self.draw_phone(x + wide + 1.6 * u, y)
        ui.put(ui.box(wide, high, 1.8, (23, 26, 43)), x, y)
        x += 3 * u
        room = wide - 6 * u
        ui.put(ui.words(self.prompt["title"], 2, INK, 600, room), x,
               y + 2 * u)
        ui.put(ui.box(room, 4.8 * u, 1.2, (*WHITE, 30)), x, y + 5.6 * u)
        self.field = x, y + 6.7 * u, room
        self.kb.draw(x, y + 11.6 * u, room, tall, False)

    def draw_focus(self):
        ui, u, (x, y, room) = self.ui, self.ui.u, self.field
        shown = self.text
        if self.prompt.get("secret") and not self.prompt.get("show"):
            shown = "●" * len(shown)
        while shown and ui.fonts.width(shown + "|", ui.px(1.8)) > \
                room - 3 * u:
            shown = shown[1:]
        ui.put(ui.words(shown + "|", 1.8), x + 1.5 * u, y)
        self.kb.draw_focus()


class ListBox:
    """Menu, choice or confirmation."""

    def __init__(self, ui, title, options, done):
        self.ui, self.title, self.options, self.done = ui, title, options, \
            done
        self.at = next((i for i, o in enumerate(options) if o.get("mark")), 0)

    def key(self, name):
        if name in ("up", "left"):
            self.at = max(0, self.at - 1)
        elif name in ("down", "right"):
            self.at = min(len(self.options) - 1, self.at + 1)
        elif name in ("ok", "back", "menu"):
            self.ui.layers.remove(self)
            self.done(self.at if name == "ok" else None)

    def state(self):
        return self.at

    def draw_focus(self):
        """All of it is in draw(): it is small."""

    def draw(self):
        ui, u = self.ui, self.ui.u
        fit = max(1, int((ui.height / u - 16) // 4.8))
        first = max(0, min(self.at - fit // 2, len(self.options) - fit))
        shown = self.options[first:first + fit]
        wide, high = 48 * u, (9.4 + 4.8 * len(shown)) * u
        x, y = (ui.width - wide) / 2, (ui.height - high) / 2
        ui.put(ui.box(wide, high, 1.8, (23, 26, 43)), x, y)
        ui.put(ui.words(self.title, 2, INK, 600, wide - 6 * u), x + 3 * u,
               y + 2.2 * u)
        y += 6.4 * u
        accent = rgb(THEMES[ui.boot["settings"]["theme"]][0])
        for n, option in enumerate(shown, first):
            on = n == self.at
            if on:
                ui.put(ui.box(wide - 4 * u, 4.4 * u, 1.1, WHITE), x + 2 * u,
                       y)
            left = x + 3.6 * u
            if option.get("icon"):
                ui.put(ui.icon(option["icon"], 1.9, DARK if on else accent),
                       left, y + 1.25 * u)
                left += 3.2 * u
            ui.put(ui.words(option["title"], 1.55, DARK if on else INK, 500,
                            36 * u), left, y + 1.1 * u)
            if option.get("mark"):
                ui.put(ui.icon("check", 1.8, DARK if on else accent),
                       x + wide - 5.6 * u, y + 1.3 * u)
            y += 4.8 * u


def dump(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def run(agent):
    from .session import wait_core
    os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")
    wait_core()
    ui = UI(agent)
    agent.before, agent.after = ui.before, ui.after
    threading.Thread(target=agent.serve, daemon=True).start()
    ui.start()
    ui.frame()
    # Only now tell the core the interface works (update watchdog).
    threading.Thread(target=ui.listener, daemon=True).start()
    while ui.turn():
        pass


