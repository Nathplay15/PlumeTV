"""One input model for every remote.

TV remote (HDMI-CEC), Bluetooth/USB remotes, gamepads and the phone
all end up as plain keyboard keys on a virtual device, so the
interface, mpv and web pages need no special case. In web pages made
for a mouse, the arrows of a remote move a pointer instead.
"""
import collections
import json
import select
import socket
import threading
import time
import unicodedata

import evdev
from evdev import ecodes as e

from system import vlc

NAME = "PlumeTV remote"
KEYS = {"up": e.KEY_UP, "down": e.KEY_DOWN, "left": e.KEY_LEFT,
        "right": e.KEY_RIGHT, "ok": e.KEY_ENTER, "back": e.KEY_ESC,
        "menu": e.KEY_F10, "search": e.KEY_F3, "play": e.KEY_PLAYPAUSE,
        "pageup": e.KEY_PAGEUP, "pagedown": e.KEY_PAGEDOWN}
MODIFIERS = {"ctrl": e.KEY_LEFTCTRL, "alt": e.KEY_LEFTALT,
             "shift": e.KEY_LEFTSHIFT}
# Names mpv understands, used on the light profile where mpv draws
# straight on the screen and has no keyboard of its own.
MPV = {"up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT",
       "ok": "ENTER", "back": "ESC", "play": "PLAYPAUSE", "menu": "MENU",
       "pageup": "PGUP", "pagedown": "PGDWN"}
# Remote-control keys that desktops ignore.
SPECIAL = {
    e.KEY_BACK: "back", e.KEY_EXIT: "back", e.KEY_OK: "ok",
    e.KEY_SELECT: "ok", e.KEY_HOMEPAGE: "home", e.KEY_HOME: "home",
    e.KEY_ROOT_MENU: "home", e.KEY_SETUP: "menu", e.KEY_MENU: "menu",
    e.KEY_CONTEXT_MENU: "menu", e.KEY_COMPOSE: "menu",
    e.KEY_SEARCH: "search", e.KEY_INFO: "menu", e.KEY_EPG: "menu",
    e.KEY_PLAY: "play", e.KEY_PAUSE: "play", e.KEY_PLAYCD: "play",
    e.KEY_PAUSECD: "play", e.KEY_STOP: "back",
    e.KEY_CHANNELUP: "pageup", e.KEY_CHANNELDOWN: "pagedown",
    e.KEY_VOLUMEUP: "volup", e.KEY_VOLUMEDOWN: "voldown",
    e.KEY_MUTE: "mute"}
PLAIN = {e.KEY_UP: "up", e.KEY_DOWN: "down", e.KEY_LEFT: "left",
         e.KEY_RIGHT: "right", e.KEY_ENTER: "ok", e.KEY_KPENTER: "ok",
         e.KEY_ESC: "back", e.KEY_PLAYPAUSE: "play", e.KEY_SPACE: "play",
         e.KEY_PAGEUP: "pageup", e.KEY_PAGEDOWN: "pagedown"}
PAD = {e.BTN_SOUTH: "ok", e.BTN_EAST: "back", e.BTN_NORTH: "menu",
       e.BTN_WEST: "search", e.BTN_START: "play", e.BTN_MODE: "home",
       e.BTN_TL: "pageup", e.BTN_TR: "pagedown", e.BTN_SELECT: "menu",
       e.BTN_DPAD_UP: "up", e.BTN_DPAD_DOWN: "down",
       e.BTN_DPAD_LEFT: "left", e.BTN_DPAD_RIGHT: "right"}
ARROWS = ("up", "down", "left", "right")
CHARS = {" ": e.KEY_SPACE, "\n": e.KEY_ENTER, "-": e.KEY_MINUS,
         ".": e.KEY_DOT, "/": e.KEY_SLASH, ",": e.KEY_COMMA,
         "'": e.KEY_APOSTROPHE, ";": e.KEY_SEMICOLON, "=": e.KEY_EQUAL}
SHIFTED = {"@": e.KEY_2, "!": e.KEY_1, "#": e.KEY_3, "$": e.KEY_4,
           "%": e.KEY_5, "&": e.KEY_7, "*": e.KEY_8, "(": e.KEY_9,
           ")": e.KEY_0, "_": e.KEY_MINUS, "+": e.KEY_EQUAL,
           ":": e.KEY_SEMICOLON, "?": e.KEY_SLASH, '"': e.KEY_APOSTROPHE}


def char_key(char):
    """(key code, shift) on a US layout, or None."""
    if char in SHIFTED:
        return SHIFTED[char], True
    if char in CHARS:
        return CHARS[char], False
    if char.isascii() and char.isalnum():
        return getattr(e, f"KEY_{char.upper()}"), char.isupper()
    return None


def combo(text):
    """"ctrl+q" -> [KEY_LEFTCTRL, KEY_Q]; ValueError when unknown."""
    codes = []
    for part in text.split("+"):
        code = MODIFIERS.get(part) or getattr(
            e, f"KEY_{part.upper()}", None)
        if code is None:
            raise ValueError(f"unknown key {part!r}")
        codes.append(code)
    return codes


def classify(caps):
    """pad | remote | keyboard | None from evdev capabilities."""
    keys = set(caps.get(e.EV_KEY, []))
    if e.BTN_SOUTH in keys and (e.EV_ABS in caps or e.BTN_DPAD_UP in keys):
        return "pad"
    if e.KEY_A in keys and e.KEY_Z in keys:
        return "keyboard"
    if keys & (set(SPECIAL) | set(PLAIN)):
        return "remote"
    return None


class Inputs:
    def __init__(self, core):
        self.core = core
        # keys: arrows reach the program; pointer: they move the mouse.
        self.mode = "keys"
        self.game = False       # pads belong to the program
        self.web = False        # our extension runs in the page
        self.remap = {}         # name -> keys this program expects
        self.open = {}          # path -> (device, kind)
        self.ok_down = False    # held in the interface
        self.held = {}          # name -> (since, next repeat)
        self.axes = {}
        self.lock = threading.RLock()
        self.pending = False    # a device to take once released
        self.seen = False      # somebody can drive the box
        self.last_remote = -99  # when a remote or a pad was last used
        self.reload()
        codes = set(KEYS.values()) | set(CHARS.values()) | set(
            SHIFTED.values()) | set(MODIFIERS.values()) | {
            e.KEY_BACK, e.KEY_BACKSPACE, e.KEY_TAB, e.KEY_F13, e.KEY_F14}
        codes |= {getattr(e, f"KEY_F{n}") for n in range(1, 13)}
        codes |= {getattr(e, f"KEY_{c}") for c in
                  "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"}
        self.keys = evdev.UInput({e.EV_KEY: sorted(codes)}, name=NAME)
        self.mouse = evdev.UInput({
            e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT],
            e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL]}, name=NAME)

    def reload(self):
        s = self.core.state.settings
        self.enabled = s["gamepad"]
        self.swap = s["buttonLayout"] == "swap-ab"
        self.dead = s["stickDeadzone"] / 100
        with self.lock:
            self.let_go()
        self.regrab()

    def devices(self):
        return [d.name for d, kind in list(self.open.values())]

    def start(self):
        threading.Thread(target=self.loop, daemon=True).start()

    # -- modes -----------------------------------------------------------
    def set_mode(self, mode, game=False, web=False, remap=None):
        """What the program now on screen expects."""
        self.game, self.web = game, web
        self.remap = {k: combo(v) for k, v in (remap or {}).items()}
        self.switch(mode, quiet=True)

    def switch(self, mode, quiet=False):
        self.mode = mode
        with self.lock:
            self.let_go()
            # Hide the pointer in the corner, or bring it to the middle.
            far = (-900, -500) if mode == "pointer" else (9000, 9000)
            if self.core.running and not self.core.state.light \
                    or not quiet:
                for axis, step in zip((e.REL_X, e.REL_Y), far):
                    self.mouse.write(e.EV_REL, axis, step)
                self.mouse.syn()
        self.regrab()
        if self.web and not quiet:  # tell the extension
            self.press(e.KEY_F13 if mode == "pointer" else e.KEY_F14)

    def toggle_pointer(self):
        self.switch("keys" if self.mode == "pointer" else "pointer")

    def regrab(self):
        """Pads are ours except in games; remotes only while they
        drive the pointer, otherwise their arrows reach the page."""
        self.pending = False
        for device, kind in list(self.open.values()):
            want = (kind == "pad" and self.enabled and not self.pad_free) \
                or self.drives(kind)
            try:
                if want and not getattr(device, "ours", False):
                    if device.active_keys():
                        # Taken now, the program would never see the key
                        # released and would repeat it for ever.
                        self.pending = True
                        continue
                    device.grab()
                elif not want and getattr(device, "ours", False):
                    device.ungrab()
                device.ours = want
            except OSError:
                pass

    # -- output ------------------------------------------------------------
    def emit(self, code, value):
        with self.lock:
            self.keys.write(e.EV_KEY, code, value)
            self.keys.syn()

    def press(self, code):
        self.emit(code, 1)
        self.emit(code, 0)

    def press_codes(self, codes):
        with self.lock:
            for code in codes:
                self.emit(code, 1)
            for code in reversed(codes):
                self.emit(code, 0)

    def press_combo(self, text):
        self.press_codes(combo(text))

    def mpv(self, name):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                s.connect("/run/plumetv/mpv.sock")
                s.sendall(json.dumps({"command": [
                    "keypress", MPV[name]]}).encode() + b"\n")
        except OSError:
            pass

    def vlc(self, name):
        live = self.core.running["entry"].get("live")
        if name == "back":  # through the session: the place is kept
            self.core.session({"cmd": "stop"})
        elif name in ("up", "down"):
            if live:
                vlc.tell("next" if name == "up" else "prev")
            else:
                self.core.action("volume", {"delta": 5 if name == "up"
                                            else -5})
        elif name in vlc.KEYS:
            vlc.tell(vlc.KEYS[name])

    @property
    def translated(self):
        """The plain keys of a remote must not reach the program."""
        return self.mode == "pointer" or bool(self.remap) \
            or bool(self.core.overlay)

    def drives(self, kind):
        """The arrows of this device are for us. Many remotes have a
        whole keyboard on their back, or say so: what we do not use is
        passed on to the program."""
        return kind == "remote" and self.translated or \
            kind == "keyboard" and (self.mode == "pointer"
                                    or bool(self.core.overlay))

    @property
    def pointing(self):
        return self.mode == "pointer" and not self.core.overlay

    @property
    def pad_free(self):
        """The game reads the pad itself."""
        return self.game and not self.core.overlay

    def overlay_changed(self):
        with self.lock:
            self.let_go()
        self.regrab()

    @property
    def direct_player(self):
        run = self.core.running
        return self.core.state.light and run and run["kind"] == "player"

    def system_key(self, name):
        """Keys the core always handles. True when consumed."""
        if name == "home":
            busy = bool(self.core.running)
            self.core.stop_running()
            self.core.emit("refresh" if busy else "home")
        elif name == "volup":
            self.core.action("volume", {"delta": 5})
        elif name == "voldown":
            self.core.action("volume", {"delta": -5})
        elif name == "mute":
            self.core.action("volume", {"mute": True})
        else:
            return False
        return True

    def tap(self, name):
        """One press, from a pad, a remote or the phone."""
        self.last_remote = time.monotonic()
        self.core.active_at = time.time()
        self.seen = True
        if self.core.overlay and name in KEYS:
            self.core.overlay_key(name)
            return
        if self.system_key(name):
            return
        if self.direct_player:
            if (self.core.running["entry"] or {}).get("engine") == "vlc":
                self.vlc(name)
            elif name in MPV:
                self.mpv(name)
        elif self.mode == "pointer" and name in (*ARROWS, "ok"):
            self.tap_pointer(name)
        elif name in self.remap:
            self.press_codes(self.remap[name])
        elif name == "menu" and self.core.running and \
                self.core.running["kind"] != "player":
            self.core.show_overlay("menu") or self.toggle_pointer()
        elif name == "search" and self.core.running and \
                self.core.running["kind"] == "gui" and \
                self.core.show_overlay("keyboard"):
            return
        elif self.mode == "pointer" and name in ("pageup", "pagedown"):
            with self.lock:
                self.mouse.write(e.EV_REL, e.REL_WHEEL,
                                 3 if name == "pageup" else -3)
                self.mouse.syn()
        elif name in KEYS:
            self.press(KEYS[name])

    def tap_pointer(self, name):
        if name != "ok":
            return self.move(name, 40)
        with self.lock:
            for value in (1, 0):
                self.mouse.write(e.EV_KEY, e.BTN_LEFT, value)
                self.mouse.syn()

    def move(self, name, step):
        axis = e.REL_X if name in ("left", "right") else e.REL_Y
        with self.lock:
            self.mouse.write(e.EV_REL, axis,
                             step if name in ("right", "down") else -step)
            self.mouse.syn()

    def type_text(self, text):
        chars = collections.deque(unicodedata.normalize("NFC", text))
        while chars:
            char = chars.popleft()
            found = char_key(char)
            if not found:
                # Accents and other scripts go through the TV session;
                # without it, the letter alone is better than nothing.
                simple = unicodedata.normalize("NFKD", char)
                if not self.core.session(
                        {"cmd": "type", "text": char}, 4,
                        "overlay.sock").get("ok") and simple[0] != char:
                    chars.appendleft(simple[0])
                continue
            code, shift = found
            if shift:
                self.emit(e.KEY_LEFTSHIFT, 1)
            self.press(code)
            if shift:
                self.emit(e.KEY_LEFTSHIFT, 0)
            time.sleep(.012)

    # -- input ---------------------------------------------------------------
    def hold(self, name, down):
        """Press with auto-repeat; Back held one second goes home."""
        now = time.monotonic()
        with self.lock:
            if not down:
                self.held.pop(name, None)
                if name == "ok":
                    self.ok_up()
                return
            if name in self.held:
                return
            self.held[name] = [now, now + (.016 if self.pointing
                                           and name in ARROWS else .42)]
        if name == "ok" and self.mode == "keys" and not (
                self.core.running or self.core.overlay
                or self.direct_player):
            # The interface tells a short press from a long one.
            self.last_remote, self.seen = now, True
            self.core.active_at = time.time()
            if not self.system_key(name):
                self.ok_down = True
                self.emit(KEYS["ok"], 1)
        elif self.pointing and name in ARROWS:
            self.move(name, 6)
        else:
            self.tap(name)

    def ok_up(self):
        if self.ok_down:
            self.ok_down = False
            self.emit(KEYS["ok"], 0)

    def let_go(self):
        self.held.clear()
        self.ok_up()

    def repeat(self):
        now = time.monotonic()
        for name, times in list(self.held.items()):
            if now < times[1]:
                continue
            age = now - times[0]
            if name == "back":
                if age > 1:
                    self.held.pop(name, None)
                    self.system_key("home")
            elif self.pointing and name in ARROWS:
                times[1] = now + .016
                self.move(name, int(min(26, 5 + age * 22)))
            elif name in (*ARROWS, "volup", "voldown"):
                times[1] = now + .09
                self.tap(name)
            else:
                times[1] = now + 3600

    def on_pad(self, device, event):
        if not self.enabled:
            return
        if event.type == e.EV_KEY and event.value != 2:
            name = PAD.get(event.code)
            if self.swap and name in ("ok", "back"):
                name = "back" if name == "ok" else "ok"
            if self.pad_free and name == "home" and event.value and \
                    self.core.show_overlay("menu"):
                return
            if name and (not self.pad_free or name == "home"):
                self.hold(name, bool(event.value))
        elif event.type == e.EV_ABS and not self.pad_free:
            pair = {e.ABS_X: ("left", "right"), e.ABS_HAT0X: ("left", "right"),
                    e.ABS_Y: ("up", "down"), e.ABS_HAT0Y: ("up", "down")
                    }.get(event.code)
            if not pair:
                return
            info = device.absinfo(event.code)
            mid = (info.max + info.min) / 2
            value = (event.value - mid) / max(1, (info.max - info.min) / 2)
            limit = .5 if event.code in (e.ABS_HAT0X, e.ABS_HAT0Y) else \
                max(.2, self.dead)
            now = -1 if value < -limit else 1 if value > limit else 0
            key = (device.path, event.code)
            if self.axes.get(key, 0) == now:
                return
            self.axes[key] = now
            self.hold(pair[0], now < 0)
            self.hold(pair[1], now > 0)

    def on_key(self, event, kind, ours=True):
        if event.type != e.EV_KEY or event.value == 2:
            return
        self.seen = True
        driven = ours and self.drives(kind)
        special = SPECIAL.get(event.code)
        run = self.core.running
        if event.code == e.KEY_F10 and run and run["kind"] != "player":
            special = "menu"
        # Home on a real keyboard is a text key.
        if kind == "keyboard" and event.code == e.KEY_HOME:
            special = None
        plain = PLAIN.get(event.code)
        if kind == "keyboard" and driven and event.code == e.KEY_SPACE:
            plain = None
        if special:
            if driven or \
                    special not in ("play",) or self.direct_player:
                self.hold(special, bool(event.value))
        elif plain and (self.direct_player or driven):
            self.hold(plain, bool(event.value))
        elif plain == "back" and event.value:  # let it act, watch a hold
            with self.lock:
                now = time.monotonic()
                self.held["back"] = [now, now + 1.05]
        elif plain == "back":
            self.hold("back", False)
        elif kind == "keyboard" and driven and not plain:
            self.emit(event.code, event.value)

    def scan(self):
        for path in evdev.list_devices():
            if path in self.open:
                continue
            try:
                device = evdev.InputDevice(path)
            except OSError:
                continue
            kind = classify(device.capabilities(absinfo=False))
            if device.name == NAME or not kind:
                device.close()
                continue
            self.open[path] = (device, kind)
        self.regrab()

    def loop(self):
        last = 0
        while True:
            if time.monotonic() - last > 2:
                last = time.monotonic()
                try:
                    self.scan()
                except OSError:
                    pass
            fds = {d.fd: (path, d, kind)
                   for path, (d, kind) in self.open.items()}
            wait = .008 if self.held else 1
            ready, _, _ = select.select(list(fds), [], [], wait)
            for fd in ready:
                path, device, kind = fds[fd]
                try:
                    for event in device.read():
                        if kind == "pad":
                            self.on_pad(device, event)
                        else:
                            self.on_key(event, kind,
                                        getattr(device, "ours", False))
                except OSError:  # unplugged
                    self.open.pop(path, None)
                    self.let_go()
                    device.close()
            if self.pending:
                self.regrab()
            try:
                self.repeat()
            except Exception as exc:
                print(f"input: {exc!r}", flush=True)
