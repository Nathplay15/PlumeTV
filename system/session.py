#!/usr/bin/env python3
"""TV session, running as the unprivileged "plumetv" user on tty1.

Full profile (Pi 4/5): started by the labwc window manager. Shows the web
interface in Chromium and opens apps above it.
Light profile (Pi Zero, Zero 2, 3): draws the native interface and
gives the screen away while a player or an app runs.

The core asks for programs through /run/plumetv/session.sock.
"""
import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from system import vlc  # noqa: E402
from system.state import LIGHT, detect_model  # noqa: E402

HERE = Path(__file__).resolve().parent
RUN = Path("/run/plumetv")
API = os.environ.get("PLUMETV_API", "http://127.0.0.1:8080")


def api(path, body=None, timeout=30, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, headers={
        "X-PlumeTV": "1", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        out = resp.read()
    return out if raw else json.loads(out)


class Agent:
    """Runs one program at a time and reports how it ended."""

    def __init__(self, run=RUN, before=None, after=None, report=None):
        self.run, self.before, self.after = Path(run), before, after
        self.report = report or (lambda event: api("/api/session", event))
        self.proc = None
        self.token, self.engine = 0, ""
        self.stopping = False
        self.position = (0, 0)
        self.lock = threading.RLock()

    def handle(self, message):
        cmd = message.get("cmd")
        if cmd == "launch":
            return self.launch(message["argv"], message.get("kind", "gui"))
        if cmd == "stop":
            self.stop()
            return {"ok": True}
        if cmd == "osd":
            text = str(message.get("text", ""))
            if self.engine == "vlc":
                threading.Thread(target=self.note, args=(text,),
                                 daemon=True).start()
            else:
                self.mpv("show-text", text, 6000)
            return {"ok": True}
        return {"ok": False, "error": "unknown command"}

    def launch(self, argv, kind):
        with self.lock:
            self.stop()
            visible = kind != "audio"
            if visible and self.before:
                self.before()
            for name in ("mpv.sock", "vlc.sock", "note.txt"):
                (self.run / name).unlink(missing_ok=True)
            self.engine = argv[0]
            if argv[0] == "vlc":
                (self.run / "note.txt").write_text(" ")
            try:
                self.proc = subprocess.Popen(
                    argv, stdin=subprocess.DEVNULL, start_new_session=True)
            except OSError as exc:
                if visible and self.after:
                    self.after()
                return {"ok": False, "error": exc.strerror or str(exc)}
            self.token += 1
            self.stopping, self.position = False, (0, 0)
            threading.Thread(target=self.watch, daemon=True, args=(
                self.proc, self.token, visible, argv[0],
                kind == "player")).start()
            return {"ok": True, "token": self.token}

    def mpv(self, *command):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                s.connect(str(self.run / "mpv.sock"))
                s.sendall(json.dumps({"command": command,
                                      "request_id": 7}).encode() + b"\n")
                for line in s.makefile():
                    reply = json.loads(line)
                    if reply.get("request_id") == 7:
                        return reply.get("data")
        except (OSError, ValueError):
            return None

    def note(self, text):
        """A few words above the film, with VLC."""
        path = self.run / "note.txt"
        path.write_text(text)
        time.sleep(8)
        path.write_text(" ")

    def look(self, engine):
        """What the player does: seconds played, length, anything on
        the screen. None while it does not answer."""
        if engine == "vlc":
            now = vlc.health(self.run / "vlc.sock")
            return now and {**now, "seen": now["shown"] > 0}
        here = self.mpv("get_property", "time-pos")
        if here is None:
            return None
        return {"position": here, "duration": self.mpv(
            "get_property", "duration") or 0, "seen": here > 0}

    PATIENCE = 25  # seconds for the first picture, slow servers included

    BEAT = 60  # seconds between two notes of the place

    def watch(self, proc, token, visible, engine, film=False):
        beat = time.monotonic()
        position, since, seen, blank = (0, 0), time.monotonic(), False, False
        while proc.poll() is None:
            if engine in ("mpv", "vlc"):
                now = self.look(engine)
                if now and now["position"]:
                    position = (now["position"],
                                now["duration"] or position[1])
                if now and now["seen"] and not seen:
                    seen = True
                    print(f"player: {engine} works, {now}", flush=True)
                if film and seen and time.monotonic() - beat > self.BEAT:
                    beat = time.monotonic()
                    try:
                        self.report({"token": token, "alive": True,
                                     "position": position[0],
                                     "duration": position[1]})
                    except OSError:
                        pass
                if film and not seen and not self.stopping and \
                        time.monotonic() - since > self.PATIENCE:
                    print(f"player: {engine} shows nothing, {now}",
                          flush=True)
                    blank = True
                    self.kill_group(proc, signal.SIGTERM)
                    try:
                        proc.wait(4)
                    except subprocess.TimeoutExpired:
                        self.kill_group(proc, signal.SIGKILL)
            for _ in range(20):
                if proc.poll() is not None:
                    break
                time.sleep(.1)
        stopped = self.stopping
        # Children of the app (browser helpers) must not linger.
        self.kill_group(proc, signal.SIGKILL)
        with self.lock:  # a newer program may already own the screen
            if self.proc is proc:
                self.proc = None
                if visible and self.after:
                    self.after()
        try:
            # VLC says that all is well even when it could not open.
            code = proc.returncode or int(blank or (
                engine == "vlc" and film and not seen and not stopped))
            self.report({"token": token, "code": code, "blank": blank,
                         "shown": seen,
                         "stopped": stopped, "position": position[0],
                         "duration": position[1]})
        except OSError:
            pass

    @staticmethod
    def kill_group(proc, sig):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            pass

    def stop(self):
        with self.lock:
            proc = self.proc
            if not proc:
                return
            self.stopping = True
            self.kill_group(proc, signal.SIGTERM)
            try:
                proc.wait(4)
            except subprocess.TimeoutExpired:
                self.kill_group(proc, signal.SIGKILL)
                proc.wait(4)

    def serve(self):
        path = self.run / "session.sock"
        path.unlink(missing_ok=True)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(path))
        path.chmod(0o600)
        server.listen(4)
        while True:
            conn, _ = server.accept()
            threading.Thread(target=self.client, args=(conn,),
                             daemon=True).start()

    def client(self, conn):
        with conn:
            try:
                reply = self.handle(json.loads(conn.makefile().readline()))
                conn.sendall(json.dumps(reply).encode() + b"\n")
            except (OSError, ValueError, KeyError) as exc:
                print(f"session: {exc!r}", file=sys.stderr)


def wait_core():
    while True:
        try:
            return api("/api/boot", timeout=5)
        except OSError:
            time.sleep(.5)


def interface_command():
    from system.store import chromium_command
    cmd = chromium_command(API + "/", str(Path.home() / ".plumetv-ui"))
    # Pads already arrive as keys through the core.
    return [*cmd[:-1], "--disable-blink-features=GamepadButtonAxisEvents",
            cmd[-1]]


def labwc(*args):
    """Command of a window manager running this file inside, and ending
    with it whatever happens."""
    inside = shlex.join([sys.executable, str(HERE / "session.py"), *args])
    return ["labwc", "-C", str(HERE / "labwc"), "-s",
            "sh -c " + shlex.quote(f"{inside}; labwc --exit")]


def start_overlay():
    """Keyboard and quick menu; apps still work without it."""
    try:
        return subprocess.Popen([sys.executable, str(HERE / "overlay.py")],
                                stdin=subprocess.DEVNULL)
    except OSError:
        return None


def inside(argv):
    """Light profile: one app, its window manager and the overlay."""
    overlay = start_overlay()
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL).returncode
    except OSError as exc:
        print(f"session: {exc}", file=sys.stderr)
        return 1
    finally:
        if overlay:
            overlay.terminate()


def main():
    if sys.argv[1:2] == ["--app"]:
        return inside(sys.argv[2:])
    if detect_model() in LIGHT:
        from system.native_ui import run
        return run(Agent())
    if "WAYLAND_DISPLAY" not in os.environ:  # come back inside
        cmd = labwc()
        os.execvp(cmd[0], cmd)
    agent = Agent()
    threading.Thread(target=agent.serve, daemon=True).start()
    wait_core()
    start_overlay()
    while True:  # the interface is always there
        started = time.monotonic()
        subprocess.run(interface_command(), stdin=subprocess.DEVNULL)
        if time.monotonic() - started < 5:
            time.sleep(3)


if __name__ == "__main__":
    sys.exit(main())
