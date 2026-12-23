"""YouTube and channel pages, through yt-dlp kept in memory.

Starting yt-dlp takes a Pi 3 half a minute, for each search and each
video. This helper starts it once and answers one JSON line per request.
It runs as the unprivileged TV user, and ends when left alone.
"""
import json
import os
import pwd
import subprocess
import sys
import threading
import time
from pathlib import Path

HOSTS = ("youtube.com", "dailymotion.com", "france.tv")


def is_page(url):
    """A page with a player inside, not a stream."""
    host = url.split("://", 1)[-1].split("/", 1)[0].lower()
    return any(host == h or host.endswith("." + h) for h in HOSTS)


def wanted(height):
    """HLS first: it starts at once and is never slowed down. H.264, which
    every Pi can play; 30 pictures a second on the small ones."""
    size = f"[height<={height}]" + ("[fps<=?30]" if height <= 720 else "")
    video = f"[vcodec^=avc1]{size}"
    return "/".join((f"bv{video}[protocol^=m3u8]+ba[protocol^=m3u8]",
                     f"b{video}[protocol^=m3u8]",
                     f"bv{video}+ba[acodec^=mp4a]", f"b{video}",
                     f"b[height<={height}]", "b", "bv+ba"))


# ---- the helper process ------------------------------------------------
class Library:
    def __init__(self, height, quick=True):
        import yt_dlp
        from yt_dlp.extractor.youtube import YoutubeIE
        self.lib, self.height = yt_dlp, height
        # These answer without running the scripts of the page.
        self.quick = list(getattr(
            YoutubeIE, "_DEFAULT_JSLESS_CLIENTS", ())) if quick else []
        self.made = {}
        self.open("full")

    def open(self, kind):
        if kind not in self.made:
            options = {
                "quiet": True, "no_warnings": True, "noplaylist": True,
                "socket_timeout": 12, "format": wanted(self.height),
                "logtostderr": True, "js_runtimes": {"quickjs": {}}}
            if kind == "quick":
                options["extractor_args"] = {
                    "youtube": {"player_client": self.quick}}
            if kind == "search":
                options["extract_flat"] = True
            self.made[kind] = self.lib.YoutubeDL(options)
        return self.made[kind]

    def search(self, text):
        found = self.open("search").extract_info(
            f"ytsearch24:{text}", download=False)
        return [{k: e.get(k) for k in ("id", "title", "channel", "duration")}
                for e in found.get("entries") or [] if e]

    def resolve(self, url):
        error = None
        for kind in ("quick", "full") if "youtube.com" in url and \
                self.quick else ("full",):
            try:
                info = self.open(kind).extract_info(url, download=False)
                return streams(info)
            except (self.lib.utils.YoutubeDLError, KeyError) as exc:
                error = exc
        raise error


def streams(info):
    parts = info.get("requested_formats") or [info]
    video = parts[0]
    alone = len(parts) == 1 and video.get("acodec") == "none"
    return {"url": video.get("manifest_url") if alone and
            video.get("manifest_url") else video["url"],
            "audio": parts[1]["url"] if len(parts) > 1 else "",
            "agent": (video.get("http_headers") or {}).get("User-Agent", ""),
            "live": bool(info.get("is_live"))}


def main():
    path, height = sys.argv[1], int(sys.argv[2])
    if path:
        sys.path.insert(0, path)
    os.environ["HOME"] = pwd.getpwuid(os.getuid()).pw_dir  # its cache
    out, sys.stdout = sys.stdout, sys.stderr
    library = None
    for line in sys.stdin:
        try:
            ask = json.loads(line)
            library = library or Library(height, sys.argv[3:] != ["1"])
            answer = {"ok": True if ask["do"] == "ready" else {
                "search": library.search, "resolve": library.resolve
                }[ask["do"]](ask["value"])}
        except Exception as exc:  # one bad video must not end the helper
            answer = {"error": str(exc).split(";")[0][:200]}
        out.write(json.dumps(answer) + "\n")
        out.flush()


# ---- its owner, in the core ----------------------------------------------
class Tube:
    def __init__(self, folder, height, user="plumetv", idle=900):
        self.folder, self.height, self.user = Path(folder), height, user
        self.idle, self.doubts = idle, 0
        self.proc, self.used = None, 0
        self.lock = threading.Lock()

    def ready(self):
        """The current yt-dlp, unpacked by update_youtube_tool()."""
        return next((str(p.parent) for p in self.folder.glob(
            "yt-*/yt_dlp")), "")

    def command(self):
        packed = self.folder / "yt-dlp"
        lib = self.ready() or (str(packed) if packed.exists() else "")
        cmd = [sys.executable, str(Path(__file__).resolve()), lib,
               str(self.height), str(self.doubts % 2)]
        return ["runuser", "-u", self.user, "--", *cmd] if self.user else cmd

    def ask(self, do, value="", timeout=75):
        with self.lock:
            self.used = time.monotonic()
            if self.proc and self.proc.poll() is not None:
                self.close()
            if not self.proc:
                self.proc = subprocess.Popen(
                    self.command(), stdin=subprocess.PIPE, text=True,
                    stdout=subprocess.PIPE)
            proc = self.proc
            guard = threading.Timer(timeout, proc.kill)
            guard.start()
            try:
                proc.stdin.write(json.dumps({"do": do, "value": value})
                                 + "\n")
                proc.stdin.flush()
                answer = json.loads(proc.stdout.readline() or "{}")
            except (OSError, ValueError):
                answer = {}
            finally:
                guard.cancel()
            if "ok" not in answer:
                raise OSError(answer.get("error") or "no answer")
            return answer["ok"]

    def warm(self):
        """Loads the library while the user picks a video."""
        if self.proc or self.lock.locked():
            return

        def work():
            try:
                self.ask("ready")
            except OSError as exc:
                print(f"youtube: {exc}", file=sys.stderr)
        threading.Thread(target=work, daemon=True).start()

    def doubt(self):
        """A video did not start: choose the other way from now on."""
        self.doubts += 1
        with self.lock:
            self.close()

    def tidy(self):
        """Called now and then: gives the memory back."""
        if self.proc and time.monotonic() - self.used > self.idle and \
                self.lock.acquire(blocking=False):
            try:
                self.close()
            finally:
                self.lock.release()

    def close(self):
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc.stdin.close()
            self.proc.stdout.close()
            self.proc = None


if __name__ == "__main__":
    main()
