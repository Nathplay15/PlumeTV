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
        self.token = 0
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
            self.mpv("show-text", str(message.get("text", "")), 6000)
            return {"ok": True}
        return {"ok": False, "error": "unknown command"}

    def launch(self, argv, kind):
        with self.lock:
            self.stop()
            visible = kind != "audio"
            if visible and self.before:
                self.before()
            (self.run / "mpv.sock").unlink(missing_ok=True)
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
                self.proc, self.token, visible,
                argv[0] == "mpv")).start()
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

    def watch(self, proc, token, visible, is_mpv):
        position = (0, 0)
        while proc.poll() is None:
            if is_mpv:
                now = self.mpv("get_property", "time-pos")
                if now:
                    position = (now, self.mpv("get_property", "duration")
                                or position[1])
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
            self.report({"token": token, "code": proc.returncode,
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
