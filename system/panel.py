"""What appears above a film or a channel: title, time and options.

The same for both players and every remote. VLC shows the lines of a
text file that it reads again and again; mpv gets a drawing. All the
talking to the player happens in one thread, so that a key never waits.
"""
import json
import os
import re
import socket
import threading
import time

from system import vlc
from system.player import RUNTIME, SPOKEN

ENGLISH = {
    "English": "en", "French": "fr", "Spanish": "es", "German": "de",
    "Italian": "it", "Portuguese": "pt", "Dutch": "nl", "Polish": "pl",
    "Russian": "ru", "Ukrainian": "uk", "Turkish": "tr", "Arabic": "ar",
    "Chinese": "zh", "Japanese": "ja", "Korean": "ko", "Hindi": "hi",
    "Swedish": "sv", "Danish": "da", "Finnish": "fi", "Czech": "cs",
    "Greek": "el", "Hebrew": "he", "Indonesian": "id", "Vietnamese": "vi",
    "Thai": "th", "Malay": "ms", "Romanian": "ro", "Hungarian": "hu",
    "Norwegian": "no"}
STEPS = {"left": -10, "right": 30}
SHORT, LONG = 4, 12  # seconds without a key


def clock(seconds):
    s = max(0, int(seconds))
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 \
        else f"{s // 60}:{s % 60:02}"


class Vlc:
    """Orders and questions, in the words of VLC."""
    def __init__(self, path=None):
        self.path, self.sent = path or vlc.SOCKET, None
        self.paused, self.last = False, {}

    def look(self):
        text = vlc.tell("status", "get_time", "get_length", "get_title",
                        path=self.path, wait=.25).replace("\r", "")
        if "status: returned" not in text:
            return None
        self.paused = "to continue" in text
        lines = [ln.removeprefix("> ").strip() for ln in text.split("\n")]
        rest = [ln for ln in lines if ln and not ln.startswith(
            ("(", "status", "Remote", "VLC", "Command", "Type ",
                             "Press "))]
        numbers = [int(x) for x in rest if x.isdigit()][:2]
        names = [x for x in rest if not x.isdigit() and not
                 x.startswith(("get_", "+", "|"))]
        here, length = (numbers + [0, 0])[:2]
        return {"position": here, "duration": length,
                "paused": self.paused,
                "title": names[-1] if names else ""}

    def tracks(self, kind):
        text = self.awake("atrack" if kind == "Audio" else "strack",
                          wait=.25).replace("\r", "")
        found = []
        for n, name, on in re.findall(
                r"^(?:> )?\| (-?\d+) - (.*?)( \*)?$", text, re.M):
            if int(n) < 0:
                continue
            tongue = re.search(r"\[(.+)\]$", name)
            found.append({"id": int(n), "on": bool(on), "language":
                          ENGLISH.get(tongue[1]) if tongue else None,
                          "title": "" if name.startswith("Track ")
                          else name})
        return found

    def choose(self, kind, track):
        self.awake(f"{'atrack' if kind == 'Audio' else 'strack'} "
                   f"{-1 if track is None else track}")

    def awake(self, *lines, wait=0, stay=False):
        """A paused VLC only listens to "pause": wake it a moment."""
        if self.paused:
            vlc.tell("pause", path=self.path)
            time.sleep(.15)
        text = vlc.tell(*lines, path=self.path, wait=wait)
        if self.paused and not stay:
            time.sleep(.15)
            vlc.tell("pause", path=self.path)
        return text

    def pause(self):
        vlc.tell("pause", path=self.path)

    def seek(self, seconds):
        self.awake(f"seek {int(seconds)}", stay=True)

    def zap(self, step):
        vlc.tell("next" if step > 0 else "prev", path=self.path)

    def delay(self, step):
        """Subtitles later or sooner, by a quarter of a second."""
        vlc.tell(*["key key-subdelay-" + ("up" if step > 0 else "down")] * 5,
                 path=self.path)

    def show(self, view):
        text = as_text(view) if view else " "
        if text == self.sent:
            return
        self.sent = text
        # One line only, and VLC reads it as a date: %n is a new line.
        line = text.replace("%", "%%").replace("\n", "%n")
        path = str(self.path).replace("vlc.sock", "note.txt")
        try:
            with open(path + ".new", "w", encoding="utf-8") as f:
                f.write(line)
            os.replace(path + ".new", path)
        except OSError:
            pass


class Mpv:
    def __init__(self, path=None):
        self.path, self.sent = path or f"{RUNTIME}/mpv.sock", None

    def ask(self, *commands):
        """The answers, None for each one that failed."""
        out = [None] * len(commands)
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                s.connect(str(self.path))
                s.sendall(b"".join(json.dumps(
                    {"command": list(c), "request_id": n + 1}).encode()
                    + b"\n" for n, c in enumerate(commands)))
                left = len(commands)
                for line in s.makefile(encoding="utf-8"):
                    found = json.loads(line)
                    if found.get("request_id"):
                        out[found["request_id"] - 1] = found.get("data")
                        left -= 1
                        if not left:
                            break
        except (OSError, ValueError):
            pass
        return out

    def look(self):
        here, length, paused, title = self.ask(*[
            ("get_property", x) for x in (
                "time-pos", "duration", "pause", "media-title")])
        if paused is None:
            return None
        return {"position": here or 0, "duration": length or 0,
                "paused": paused, "title": title or ""}

    def tracks(self, kind):
        found = self.ask(("get_property", "track-list"))[0] or []
        want = "audio" if kind == "Audio" else "sub"
        return [{"id": x["id"], "on": bool(x.get("selected")),
                 "language": language_of(x.get("lang")),
                 "title": "" if x.get("external") else x.get("title") or ""}
                for x in found if x["type"] == want]

    def choose(self, kind, track):
        self.ask(("set_property", "aid" if kind == "Audio" else "sid",
                  "no" if track is None else track))

    def pause(self):
        self.ask(("cycle", "pause"))

    def seek(self, seconds):
        self.ask(("set_property", "time-pos", seconds))

    def zap(self, step):
        self.ask(("playlist-next" if step > 0 else "playlist-prev",))

    def delay(self, step):
        self.ask(("add", "sub-delay", .25 * step))

    def show(self, view):
        text = as_drawing(view) if view else ""
        if text != self.sent:
            self.sent = text
            self.ask(("script-message-to", "plume", "panel", text))


def language_of(code):
    code = (code or "").lower().split("-")[0]
    return code if code in SPOKEN else next(
        (k for k, v in SPOKEN.items() if code and code in v.split()), None)


# -- the two ways to draw ------------------------------------------------------
def as_text(view):
    lines = [view["title"]] if view.get("title") else []
    if view.get("bar") is not None:
        done = round(view["bar"] * 24)
        lines.append(f"{view['left']}  {'━' * done}●{'─' * (24 - done)}  "
                     f"{view['right']}")
    elif view.get("left"):
        lines.append(view["left"])
    if view.get("hint"):
        lines.append(view["hint"])
    for n, (name, value) in enumerate(view.get("rows", [])):
        text = f"{name} :  {value}" if value else name
        lines.append(f"▶ {text} ◀" if n == view["at"] else text)
    return "\n".join(lines)


def as_drawing(view):
    """In the language of subtitles (ASS), on a screen of 1280 x 720."""
    def clean(text):
        return re.sub(r"[{}\\]", "", str(text)).replace("\n", " ")

    def box(x, y, w, h, colour, alpha="00"):
        return (f"{{\\an7\\pos({x},{y})\\bord0\\shad0\\1c&H{colour}&"
                f"\\1a&H{alpha}&\\p1}}m 0 0 l {w} 0 {w} {h} 0 {h}{{\\p0}}")

    def words(x, y, text, size=26, side=7, colour="FFFFFF", bold=0):
        return (f"{{\\an{side}\\pos({x},{y})\\bord0\\shad0\\fnOutfit"
                f"\\fs{size}\\b{bold}\\1c&H{colour}&}}{clean(text)}")
    rows = view.get("rows", [])
    tall = 96 + (30 if view.get("hint") else 0) + 44 * len(rows)
    y = 720 - tall - 24
    out = [box(40, y, 1200, tall, "1A1310", "28"),
           words(70, y + 16, view.get("title", ""), 30, bold=1)]
    if view.get("bar") is not None:
        out += [box(170, y + 68, 940, 5, "FFFFFF", "A0"),
                box(170, y + 68, max(1, round(940 * view["bar"])), 5,
                    "FFA48C"),
                words(150, y + 70, view["left"], 24, 6),
                words(1130, y + 70, view["right"], 24, 4)]
    elif view.get("left"):
        out.append(words(70, y + 56, view["left"], 24, colour="FFA48C"))
    y += 92
    if view.get("hint"):
        out.append(words(640, y + 2, view["hint"], 20, 8, "C8BEB8"))
        y += 30
    for n, (name, value) in enumerate(rows):
        on = n == view["at"]
        if on:
            out.append(box(60, y, 1160, 40, "FFFFFF"))
        colour = "1A1310" if on else "FFFFFF"
        out.append(words(80, y + 20, name, 26, 4, colour))
        if value:
            out.append(words(1200, y + 20, f"‹  {value}  ›" if on
                             else value, 26, 6, colour))
        y += 44
    return "\n".join(out)


class Panel:
    """Keys of the remote while something plays."""
    def __init__(self, core):
        self.core = core
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.close(first=True)

    def close(self, first=False):
        with self.lock:
            self.view, self.until, self.at = None, 0, 0
            self.target, self.seek_at, self.note = None, 0, ""
            self.jobs, self.known, self.tracks = [], None, {}
            self.lag = 0
            if first:
                self.player, self.token = None, None

    def begin(self, info):
        """A film or a channel starts: its name, then the keys."""
        self.close()
        with self.lock:
            entry = info["entry"]
            self.info, self.token = info, info["token"]
            self.live = bool(entry.get("live"))
            self.player = (Vlc if entry.get("engine") == "vlc" else Mpv)()
            self.starting = True
            self.show("bar", SHORT + 2)
            threading.Thread(target=self.work, args=(self.token, self.player),
                             daemon=True).start()

    def show(self, view, seconds=SHORT):
        self.view, self.until = view, time.monotonic() + seconds
        self.wake.set()

    def say(self, text, seconds=6):
        """A few words above the film: a timer, the volume."""
        with self.lock:
            self.note = text
            self.show(self.view or "note", seconds)

    def do(self, *job):
        self.jobs.append(job)
        self.wake.set()

    # -- keys ----------------------------------------------------------
    def key(self, name):
        with self.lock:
            self.note = ""
            if name == "back":
                if self.view and not self.starting:
                    self.view = None
                    self.target = None
                    self.wake.set()
                else:  # through the session: the place is kept
                    self.core.session({"cmd": "stop"})
            elif self.view == "menu" and name in (
                    "up", "down", "left", "right", "ok"):
                self.menu_key(name)
            elif name in ("menu", "search") or self.live and name == "ok" \
                    or name == "down" and not self.live:
                if self.view == "menu":
                    self.view = None
                    self.wake.set()
                else:
                    self.at = 0
                    self.do("tracks")
                    self.show("menu", LONG)
            elif name in ("ok", "play"):
                self.do("pause")
                self.show("bar")
            elif name in STEPS and not self.live:
                self.move(STEPS[name])
            elif self.live and name in ("up", "down") or \
                    name in ("pageup", "pagedown"):
                self.do("zap", 1 if name in ("up", "pageup") else -1)
                self.show("bar", SHORT + 2)
            elif name == "up":
                self.show("bar")

    def move(self, step):
        """Several presses make one jump, longer and longer."""
        now, known = time.monotonic(), self.known or {}
        if self.target is None:
            self.target, self.moves = known.get("position", 0), 0
        self.moves += 1
        self.target += step * (1 if self.moves < 10 else 2)
        if known.get("duration"):
            self.target = min(self.target, known["duration"] - 5)
        self.target = max(0, self.target)
        self.seek_at = now + .45
        self.show("bar")

    def rows(self):
        """(name, value, what left/right/ok do)."""
        t, s = self.core.state.t, self.core.state.settings
        out = []
        for kind, title in (("Audio", "audio_language"),
                            ("Subtitle", "subtitles")):
            found = self.tracks.get(kind) or []
            if len(found) < (2 if kind == "Audio" else 1):
                continue
            on = next((x for x in found if x["on"]), None)
            out.append((t(title), self.label(on) if on else t("without"),
                        lambda d, k=kind: self.turn(k, d)))
            if kind == "Subtitle" and on:
                out.append((t("subtitle_delay"), f"{self.lag:+.2f} s"
                            if self.lag else "0 s", self.shift))
        out.append((t("volume"), "—" if s["muted"] else f"{s['volume']} %",
                    lambda d: self.core.action(
                        "volume", {"delta": 5 * (d or 1)})))
        out.append((t("sleep_timer"), f"{s['sleepTimerMin']} min"
                    if s["sleepTimerMin"] else t("off"), self.sleep))
        entry = self.info["entry"]
        if not self.live:
            out.append((t("from_start"), "", self.again))
        if entry.get("series"):
            out.append((t("next_episode"), "", self.follow))
        return out

    def label(self, track):
        names = {n["code"]: n["name"] for n in self.core.languages()}
        name = names.get(track["language"])
        title = track["title"].split(" - [")[0][:24]
        return " · ".join(x for x in (name, title) if x) or \
            self.core.state.t("unknown_language")

    def menu_key(self, name):
        rows = self.rows()
        self.at = min(self.at, len(rows) - 1)
        if name in ("up", "down"):
            self.at = (self.at + (1 if name == "down" else -1)) % len(rows)
        else:
            rows[self.at][2]({"left": -1, "right": 1}.get(name, 0))
        if self.view == "menu":
            self.show("menu", LONG)

    def turn(self, kind, step):
        found = self.tracks[kind]
        choices = found if kind == "Audio" else [None, *found]
        now = next((n for n, x in enumerate(choices) if x and x["on"]), 0)
        new = choices[(now + (step or 1)) % len(choices)]
        for x in found:
            x["on"] = x is new
        self.do("choose", kind, new and new["id"])
        # The same for the next episodes.
        entry = self.info["entry"]
        names = (entry.get("names") or {}).get(kind) or []
        place = found.index(new) if new else -1
        if names and place < len(names):
            self.core.do_track(entry["of"], kind,
                               names[place] if new else "none")

    def shift(self, step):
        self.lag += .25 * (step or 1)
        self.do("delay", step or 1)

    def sleep(self, step):
        from system.state import CHOICES
        steps = CHOICES["sleepTimerMin"]
        now = self.core.state.settings["sleepTimerMin"]
        self.core.action("set", {"key": "sleepTimerMin", "value": steps[
            (steps.index(now) + (step or 1)) % len(steps)]})

    def again(self, step):
        if not step:
            self.target, self.seek_at = 0, 0
            self.show("bar")

    def follow(self, step):
        if not step:
            self.view = None
            entry = self.info["entry"]
            self.core.spawn("next", self.core.play_next, entry, True)

    # -- the thread of one film --------------------------------------------
    def work(self, token, player):
        while self.token == token:
            self.wake.wait(.5 if self.view else 5)
            self.wake.clear()
            try:
                if not self.step(token, player):
                    return
            except Exception as exc:  # never a film without a remote
                print(f"panel: {exc!r}", flush=True)
                time.sleep(.5)

    def step(self, token, player):
        with self.lock:
            run = self.core.running
            if self.token != token or not run or run["token"] != token:
                return False
            now, jobs, self.jobs = time.monotonic(), self.jobs, []
            jump = None
            if self.target is not None and now >= self.seek_at:
                jump, self.target = self.target, None
        for name, *args in jobs:
            if name == "tracks":
                found = {k: player.tracks(k) for k in ("Audio", "Subtitle")}
                with self.lock:
                    self.tracks = found
            else:
                getattr(player, name)(*args)
        if jump is not None:
            player.seek(jump)
        seen = player.look() if self.view else None
        with self.lock:
            if self.token != token:
                return False
            if seen:
                if jump is not None:  # the player needs a moment
                    seen["position"] = jump
                self.known = seen
                if self.starting and seen["position"]:
                    self.starting = False
                    self.until = now + SHORT + 2
            paused = self.known and self.known["paused"]
            if self.view and now > self.until and not self.starting and \
                    not (paused and self.view == "bar"):
                self.view, self.note = None, ""
            drawing = self.drawing()
        player.show(drawing)
        return True

    def drawing(self):
        if not self.view:
            return None
        if self.view == "note":
            return {"title": self.note}
        t, seen = self.core.state.t, self.known or {}
        entry = self.info["entry"]
        title = seen.get("title") if self.live else entry.get("title")
        title = (title or entry.get("title") or "")[:48]
        out = {"title": ("❚❚  " if seen.get("paused") else "") + title}
        here = seen.get("position", 0) if self.target is None \
            else self.target
        length = seen.get("duration") or 0
        if self.live:
            out["left"] = t("live")
        elif length:
            out.update(left=clock(here), right=clock(length),
                       bar=min(1, max(0, here / length)))
        if self.note:
            out["hint"] = self.note
        elif self.view == "bar":
            out["hint"] = t("live_keys" if self.live else "film_keys")
        if self.view == "menu":
            rows = self.rows()
            self.at = min(self.at, len(rows) - 1)
            out.update(rows=[r[:2] for r in rows], at=self.at)
        return out
