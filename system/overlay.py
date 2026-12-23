#!/usr/bin/env python3
"""Keyboard and quick menu drawn above any program.

Runs in the TV session next to Debian and web apps, so that nothing
has to be plugged in to type. It never takes the keyboard focus: the
core sends it the keys of the remote (/run/plumetv/overlay.sock) and
types the chosen letters into the program below. The keyboard also
opens by itself when a program says a text field is selected.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import (Gdk, GdkPixbuf, Gio, GLib, Gtk,  # noqa: E402
                           GtkLayerShell)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from system.session import RUN, api  # noqa: E402

ICONS = Path(__file__).resolve().parent.parent / "shell/icons"
GLYPHS = {"⇧": "shift", "⌫": "backspace", "␣": "space", "✓": "check"}
PRESS = {"⌫": "backspace", "␣": "space", "✓": "enter", "Esc": "esc",
         "Tab": "tab", "←": "left", "↑": "up", "↓": "down", "→": "right",
         **{f"F{n}": f"f{n}" for n in range(1, 13)}}
SWITCH = ("⇧", "123", "abc", "Fn", "⇅", "✕")
CSS = """
window { background: transparent; }
.panel { background: rgba(23,26,43,.97); border-radius: 1.2em;
  padding: .7em; margin: 1em; color: #f4f6ff;
  font-family: Outfit, "Noto Sans"; font-size: %dpx; }
.key { background: rgba(255,255,255,.10); border-radius: .5em;
  padding: .42em .2em; margin: .14em; }
.held { background: rgba(255,255,255,.30); }
.on { background: #fff; color: #0a0c16; }
.choice { padding: .9em 1.3em; margin: .3em; font-weight: 500; }
.title { font-weight: 600; margin: .3em .6em .5em; }
"""


def rows_for(config, view):
    """Rows of keys: view is abc, 123 or Fn."""
    if view == "Fn":
        keys = [[f"F{n}" for n in range(1, 7)],
                [f"F{n}" for n in range(7, 13)]]
    elif view == "123":
        keys = [list(r) for r in config["symbols"]]
    else:
        keys = [list("1234567890"), *(list(r) for r in config["layout"])]
        if not any("a" <= c <= "z" for r in config["layout"] for c in r):
            keys[1:1] = [list("abcdefghijklm"), list("nopqrstuvwxyz")]
    return [*keys, ["⇧", "123" if view == "abc" else "abc", "Fn", "@", ".",
                    "␣", "⌫", "✓"],
            ["Esc", "Tab", "←", "↑", "↓", "→", "⇅", "✕"]]


class Overlay:
    def __init__(self):
        self.window = None
        self.config, self.view, self.kind = {}, "abc", None
        self.at, self.shift, self.high = [0, 0], False, False
        self.rows, self.cells, self.jobs = [], [], []
        self.ready = threading.Condition()
        threading.Thread(target=self.sender, daemon=True).start()

    # -- to the core, in order, without blocking the drawing ----------------
    def tell(self, **event):
        with self.ready:
            self.jobs.append(event)
            self.ready.notify()

    def sender(self):
        while True:
            with self.ready:
                while not self.jobs:
                    self.ready.wait()
                event = self.jobs.pop(0)
            try:
                api("/api/overlay", event, timeout=8)
            except (OSError, ValueError) as exc:
                print(f"overlay: {exc!r}", flush=True)

    # -- commands ----------------------------------------------------------------
    def command(self, msg):
        cmd = msg.get("cmd")
        if cmd == "show":
            self.show(msg)
        elif cmd == "hide":
            self.hide(tell=False)
        elif cmd == "key" and self.window:
            self.key(msg["name"])
        return False

    def show(self, msg):
        self.config = msg
        self.kind = msg["view"]
        self.view, self.shift = "abc", False
        self.at = [1, 0] if self.kind == "keyboard" else [0, 0]
        self.hide(tell=False)
        screen = Gdk.Screen.get_default()
        display = Gdk.Display.get_default()
        area = display.get_monitor(0).get_geometry()
        css = Gtk.CssProvider()
        css.load_from_data((CSS % max(15, area.height // 38)).encode())
        Gtk.StyleContext.add_provider_for_screen(
            screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.size = max(18, area.height // 30)
        self.window = Gtk.Window()
        GtkLayerShell.init_for_window(self.window)
        GtkLayerShell.set_namespace(self.window, "plumetv")
        GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self.window,
                                        GtkLayerShell.KeyboardMode.NONE)
        self.area = area
        self.place()
        self.draw()

    def place(self):
        edge = GtkLayerShell.Edge
        GtkLayerShell.set_anchor(self.window, edge.TOP, self.high)
        GtkLayerShell.set_anchor(self.window, edge.BOTTOM, not self.high)

    def hide(self, tell=True):
        if self.window:
            self.window.destroy()
            self.window = None
        if tell:
            self.tell(event="closed")

    def picture(self, name, dark):
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(
            str(ICONS / f"{name}.png"), self.size, self.size)
        if not pixbuf.get_has_alpha():
            return Gtk.Image.new_from_pixbuf(pixbuf)
        data = bytearray(pixbuf.get_pixels())
        ink = (10, 12, 22) if dark else (244, 246, 255)
        for channel in range(3):
            data[channel::4] = bytes([ink[channel]]) * len(data[channel::4])
        return Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8,
            pixbuf.get_width(), pixbuf.get_height(), pixbuf.get_rowstride()))

    def cell(self, inner, on, *classes):
        box = Gtk.Box()
        box.set_center_widget(inner)
        style = box.get_style_context()
        for name in (*classes, *(["on"] if on else [])):
            style.add_class(name)
        return box

    def draw(self):
        for child in self.window.get_children():
            self.window.remove(child)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        panel.get_style_context().add_class("panel")
        self.window.add(panel)
        if self.kind == "menu":
            title = Gtk.Label(label=self.config.get("title", ""), xalign=0)
            title.get_style_context().add_class("title")
            panel.add(title)
            self.rows = [self.config["choices"]]
            line = Gtk.Box(spacing=0)
            panel.add(line)
            for n, choice in enumerate(self.config["choices"]):
                on = n == self.at[1]
                inner = Gtk.Box(spacing=self.size // 2)
                inner.add(self.picture(choice["icon"], on))
                inner.add(Gtk.Label(label=choice["title"]))
                line.add(self.cell(inner, on, "key", "choice"))
        else:
            self.rows = rows_for(self.config, self.view)
            self.at[0] = min(self.at[0], len(self.rows) - 1)
            self.at[1] = min(self.at[1], len(self.rows[self.at[0]]) - 1)
            panel.set_size_request(min(self.area.width - 40,
                                       int(self.area.height * 1.25)), -1)
            for r, row in enumerate(self.rows):
                line = Gtk.Box(homogeneous=True)
                panel.add(line)
                for c, key in enumerate(row):
                    on = [r, c] == self.at
                    label = key.upper() if self.shift and len(key) == 1 \
                        else key
                    inner = self.picture(GLYPHS[key], on) \
                        if key in GLYPHS else Gtk.Label(label=label)
                    held = ["held"] if key == "⇧" and self.shift else []
                    line.pack_start(self.cell(inner, on, "key", *held),
                                    True, True, 0)
        self.window.show_all()

    # -- keys ----------------------------------------------------------------------
    def key(self, name):
        row = self.rows[self.at[0]]
        if name in ("back", "menu"):
            return self.hide()
        if name in ("left", "right"):
            self.at[1] = (self.at[1] + (1 if name == "right" else -1)) \
                % len(row)
        elif name in ("up", "down"):
            r = max(0, min(len(self.rows) - 1,
                           self.at[0] + (1 if name == "down" else -1)))
            self.at = [r, int((self.at[1] + .5) / len(row)
                              * len(self.rows[r]))]
        elif name == "ok":
            return self.choose(row[self.at[1]])
        self.draw()
        return None

    def choose(self, key):
        if self.kind == "menu":
            self.hide(tell=False)
            self.tell(event="choose", id=key["id"])
            return
        if key == "✕":
            self.hide()
            return
        if key == "⇧":
            self.shift = not self.shift
        elif key in ("123", "abc", "Fn"):
            self.view = key
        elif key == "⇅":
            self.high = not self.high
            self.place()
        elif key in PRESS:
            self.tell(event="press", keys=PRESS[key])
            if key == "✓":
                self.hide()
                return
        else:
            self.tell(event="type", text=key.upper() if self.shift else key)
            self.shift = False
        self.draw()


def type_text(text):
    """Letters that the virtual US keyboard does not have."""
    if shutil.which("wtype"):
        subprocess.run(["wtype", "--", text], timeout=10,
                       stdin=subprocess.DEVNULL)


def serve(overlay, path):
    path.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    path.chmod(0o600)
    server.listen(4)
    while True:
        conn, _ = server.accept()
        with conn:
            conn.settimeout(2)
            try:
                msg = json.loads(conn.makefile().readline())
                if msg.get("cmd") == "type":
                    type_text(str(msg["text"]))
                else:
                    GLib.idle_add(overlay.command, msg)
                conn.sendall(b'{"ok": true}\n')
            except (OSError, ValueError, KeyError,
                    subprocess.TimeoutExpired) as exc:
                print(f"overlay: {exc!r}", flush=True)


def watch_fields(overlay):
    """Accessibility events tell when a text field gets the focus."""
    try:
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        Atspi.init()
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        bus.call_sync(  # Qt and GTK 4 only talk when somebody listens
            "org.a11y.Bus", "/org/a11y/bus",
            "org.freedesktop.DBus.Properties", "Set",
            GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled",
                                   GLib.Variant("b", True))),
            None, Gio.DBusCallFlags.NONE, 3000, None)
    except (ValueError, ImportError, GLib.Error) as exc:
        print(f"overlay: no text field detection ({exc})", flush=True)
        return None
    last = [0]

    def focused(event):
        try:
            if not event.detail1 or not event.source.get_state_set(
                    ).contains(Atspi.StateType.EDITABLE):
                return
            if event.source.get_role() == Atspi.Role.TERMINAL:
                return
        except GLib.Error:
            return
        if time.monotonic() - last[0] > .5:
            last[0] = time.monotonic()
            overlay.tell(event="field")
    listener = Atspi.EventListener.new(focused)
    listener.register("object:state-changed:focused")
    return listener


def main():
    Gtk.init([])
    if not GtkLayerShell.is_supported():
        sys.exit("overlay: this compositor has no layer shell")
    overlay = Overlay()
    run = Path(os.environ.get("PLUMETV_RUN", RUN))
    threading.Thread(target=serve, args=(overlay, run / "overlay.sock"),
                     daemon=True).start()
    overlay.listener = watch_fields(overlay)
    Gtk.main()


if __name__ == "__main__":
    main()
