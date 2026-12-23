"""Keyboard above a Debian app: real labwc, real GTK, invisible screen.
A stand-in for the core receives what the overlay reports."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from system.session import labwc  # noqa: E402

# Debian's own Python has the GTK bindings.
PYTHON = next((p for p in (sys.executable, "/usr/bin/python3",
                           "/usr/bin/python3.12") if shutil.which(p)
               and subprocess.run([p, "-c", (
                   "import gi; gi.require_version('GtkLayerShell', '0.1');"
                   "gi.require_version('Atspi', '2.0');"
                   "from gi.repository import GtkLayerShell, Atspi")],
                   capture_output=True).returncode == 0), None)
APP = """
import gi, subprocess, sys
# On the box the core provides a virtual keyboard; without any keyboard
# at all a program is never told that it has the focus.
subprocess.Popen(["wtype", "-s", "15000"])
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
win, box = Gtk.Window(title="App"), Gtk.Box()
button, entry = Gtk.Button(label="x"), Gtk.Entry()
box.add(button); box.add(entry); win.add(box)
entry.connect("changed", lambda e: open(sys.argv[1], "w").write(e.get_text()))
from gi.repository import GLib
import os
def swap():
    done = os.path.exists(sys.argv[1] + ".stop")
    (entry if done or button.has_focus() else button).grab_focus()
    return not done
GLib.timeout_add(700, swap)
win.show_all(); Gtk.main()
"""


@unittest.skipUnless(PYTHON and all(map(shutil.which, (
    "labwc", "wtype", "dbus-run-session"))), "labwc or GTK not installed")
class OverlayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir, self.events = Path(tmp.name), []
        test = self

        class Core(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers["Content-Length"])
                test.events.append(json.loads(self.rfile.read(size)))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *_):
                pass
        srv = HTTPServer(("127.0.0.1", 0), Core)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        (self.dir / "app.py").write_text(APP)
        self.dir.chmod(0o700)
        env = {**os.environ, "XDG_RUNTIME_DIR": tmp.name,
               "WLR_BACKENDS": "headless", "WLR_RENDERER": "pixman",
               "WLR_LIBINPUT_NO_DEVICES": "1", "PLUMETV_RUN": tmp.name,
               "PLUMETV_API": f"http://127.0.0.1:{srv.server_port}"}
        env.pop("WAYLAND_DISPLAY", None)
        cmd = labwc("--app", PYTHON, str(self.dir / "app.py"),
                    str(self.dir / "text"))
        cmd[-1] = cmd[-1].replace(sys.executable, PYTHON)
        self.log = open(self.dir / "log", "w+")
        self.proc = subprocess.Popen(
            ["dbus-run-session", "--", *cmd], env=env, stdout=self.log,
            stderr=self.log, start_new_session=True)
        self.env = env
        self.addCleanup(self.stop)

    def stop(self):
        try:
            os.killpg(self.proc.pid, 15)
        except OSError:
            pass
        self.proc.wait(10)
        self.log.close()

    def send(self, **msg):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(str(self.dir / "overlay.sock"))
            s.sendall(json.dumps(msg).encode() + b"\n")
            return json.loads(s.makefile().readline())

    def until(self, test, what, timeout=25):
        end = time.time() + timeout
        while time.time() < end:
            if test():
                return
            time.sleep(.05)
        self.log.seek(0)
        self.fail(f"{what}: {self.events} {self.log.read()[-1500:]}")

    def shot(self, name):
        if os.environ.get("SHOTS") and shutil.which("grim"):
            time.sleep(.4)
            sock = next(p.name for p in self.dir.glob("wayland-*")
                        if not p.name.endswith(".lock"))
            subprocess.run(["grim", f"{os.environ['SHOTS']}/{name}.png"],
                           env={**self.env, "WAYLAND_DISPLAY": sock})

    def test_typing_without_a_keyboard(self):
        self.until((self.dir / "overlay.sock").exists, "overlay start")
        self.until(lambda: {"event": "field"} in self.events,
                   "text field noticed")
        (self.dir / "text.stop").touch()
        time.sleep(1)
        boards = json.loads((ROOT / "shell/keyboards.json").read_text())
        self.send(cmd="show", view="keyboard", symbols=boards["symbols"],
                  layout=boards["layouts"]["fr"])
        self.shot("keyboard")
        for name in ("ok", "right", "ok"):
            self.send(cmd="key", name=name)
        self.until(lambda: self.events[-2:] == [
            {"event": "type", "text": "a"}, {"event": "type", "text": "z"}],
            "keys chosen")
        # The program below kept the focus and receives accents.
        self.send(cmd="type", text="é日")
        self.until(lambda: (self.dir / "text").exists() and (
            self.dir / "text").read_text() == "é日", "text received")
        self.send(cmd="key", name="back")
        self.until(lambda: self.events[-1] == {"event": "closed"}, "closed")
        self.send(cmd="show", view="menu", title="App", choices=[
            {"id": "keyboard", "title": "Clavier", "icon": "edit"},
            {"id": "mode", "title": "Pointeur", "icon": "link"},
            {"id": "home", "title": "Accueil", "icon": "home"}])
        self.shot("menu")
        self.send(cmd="key", name="right")
        self.send(cmd="key", name="ok")
        self.until(lambda: self.events[-1] == {
            "event": "choose", "id": "mode"}, "menu choice")


if __name__ == "__main__":
    unittest.main()
