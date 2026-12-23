"""Playback commands and media-server clients (Jellyfin, Plex)."""
import json
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNTIME = "/run/plumetv"

# Zero-copy decoders first, software last. Pi Zero/3 have an H.264
# block (V4L2 M2M); Pi 4 adds HEVC; Pi 5 only decodes HEVC in hardware.
HWDEC = {"zero": "v4l2m2m,v4l2m2m-copy", "zero2": "v4l2m2m,v4l2m2m-copy",
         "pi3": "v4l2m2m,v4l2m2m-copy", "pi4": "drm,v4l2m2m,v4l2m2m-copy",
         "pi5": "drm,drm-copy"}
EQ_BANDS = (60, 230, 910, 3600, 14000)
EQ_PRESETS = {"flat": (0, 0, 0, 0, 0), "movie": (4, 2, -1, 1, 3),
              "music": (3, 1, 0, 2, 4), "voice": (-2, 0, 4, 3, 0),
              "night": (-4, -2, 2, 1, -2), "bass": (6, 4, 0, -1, -2)}
SUB_SIZE = {"small": 38, "medium": 50, "large": 64, "xlarge": 80}
SUB_COLOR = {"white": "#FFFFFF", "yellow": "#FFE34D", "cyan": "#5EEBFF",
             "green": "#7DF59A"}


def eq_filter(preset):
    gains = EQ_PRESETS.get(preset, EQ_PRESETS["flat"])
    if not any(gains):
        return ""
    return "lavfi=[" + ",".join(
        f"equalizer=f={f}:t=o:w=1.5:g={g}"
        for f, g in zip(EQ_BANDS, gains)) + "]"


def valid_url(url, roots=()):
    """Streams, or files below an allowed media root."""
    if url.split("://", 1)[0].lower() in (
            "http", "https", "rtsp", "rtsps", "rtmp", "rtmps", "udp",
            "rtp", "srt", "mms") and "://" in url:
        return True
    path = Path(url).resolve()
    return path.is_absolute() and any(
        path.is_relative_to(Path(r).resolve()) for r in roots)


def mpv_command(url, model, settings, title="", start=0, audio=False,
                live=False, playlist_start=None, ytdl=None):
    """ytdl: path of the YouTube helper, for a YouTube address."""
    cmd = ["mpv", f"--config-dir={HERE / 'mpv'}",
           f"--input-ipc-server={RUNTIME}/mpv.sock", "--ao=pipewire,alsa",
           f"--audio-delay={settings['audioDelayMs'] / 1000:.3f}"]
    if audio:
        cmd += ["--no-video", "--no-terminal", "--force-window=no"]
    else:
        light = model in ("zero", "zero2", "pi3")
        cmd += ["--fullscreen", f"--hwdec={HWDEC.get(model, 'auto-safe')}",
                "--vo=gpu,drm" if light else "--vo=gpu,dmabuf-wayland",
                f"--gpu-context={'drm' if light else 'wayland'}",
                "--demuxer-max-bytes=" + ("24MiB" if light else "96MiB"),
                "--demuxer-max-back-bytes=" + ("8MiB" if light else "48MiB"),
                f"--sub-visibility={'yes' if settings['subtitles'] else 'no'}",
                f"--sub-font-size={SUB_SIZE[settings['subtitleSize']]}",
                f"--sub-color={SUB_COLOR[settings['subtitleColor']]}"]
        if light:
            # Fast scaling: a Pi Zero GPU cannot afford the defaults.
            cmd += ["--profile=fast"]
    if settings["passthrough"]:
        cmd.append("--audio-spdif=ac3,eac3,dts")
    eq = eq_filter(settings["eqPreset"])
    if eq and not settings["passthrough"]:
        cmd.append(f"--af={eq}")
    if title:
        cmd.append(f"--force-media-title={title}")
    if start:
        cmd.append(f"--start={int(start)}")
    if live:
        cmd += ["--cache-secs=8", "--loop-playlist=inf"]
    if playlist_start is not None:
        cmd.append(f"--playlist-start={int(playlist_start)}")
    if ytdl:
        height = 720 if model in ("zero", "zero2", "pi3") else 1080
        cmd += ["--ytdl=yes", f"--script-opts=ytdl_hook-ytdl_path={ytdl}",
                "--ytdl-format=bestvideo[height<=%d][vcodec^=avc]+bestaudio/"
                "best[height<=%d]/best" % (height, height)]
        if ytdl.startswith("/"):  # the current one; YouTube needs a JS engine
            cmd.append("--ytdl-raw-options=js-runtimes=quickjs")
    else:
        cmd.append("--ytdl=no")
    return [*cmd, "--", url]


class Http:
    """JSON over HTTP with an injectable opener for the tests."""

    def __init__(self, opener=None):
        self.opener = opener or urllib.request.urlopen

    def json(self, url, headers=None, body=None, timeout=15):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, headers={
            "Accept": "application/json", "User-Agent": "PlumeTV",
            **({"Content-Type": "application/json"} if data else {}),
            **(headers or {})})
        with self.opener(req, timeout=timeout) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else {}


class Jellyfin:
    def __init__(self, base, token="", user="", opener=None):
        base = base.strip().rstrip("/")
        self.base = base if "://" in base else f"http://{base}"
        if urllib.parse.urlsplit(self.base).port is None and \
                self.base.startswith("http://"):
            self.base += ":8096"
        self.token, self.user, self.http = token, user, Http(opener)

    def _auth(self):
        head = ('MediaBrowser Client="PlumeTV", Device="PlumeTV", '
                'DeviceId="plumetv", Version="1.0"')
        if self.token:
            head += f', Token="{self.token}"'
        return {"Authorization": head}

    def login(self, name, password):
        data = self.http.json(f"{self.base}/Users/AuthenticateByName",
                              self._auth(), {"Username": name,
                                             "Pw": password})
        self.token = data["AccessToken"]
        self.user = data["User"]["Id"]
        return {"base": self.base, "token": self.token, "user": self.user}

    def _get(self, path, **params):
        query = urllib.parse.urlencode(params)
        return self.http.json(f"{self.base}{path}?{query}", self._auth())

    def views(self):
        return self._get(f"/Users/{self.user}/Views").get("Items", [])

    def items(self, parent="", **params):
        if parent:
            params["ParentId"] = parent
        params.setdefault("SortBy", "SortName")
        params.setdefault("Limit", 200)
        return self._get(f"/Users/{self.user}/Items", Fields="Overview",
                         **params).get("Items", [])

    def resume(self):
        return self._get(f"/Users/{self.user}/Items/Resume", Limit=20,
                         MediaTypes="Video").get("Items", [])

    def latest(self):
        data = self._get(f"/Users/{self.user}/Items/Latest", Limit=20)
        return data if isinstance(data, list) else data.get("Items", [])

    def search(self, text):
        return self._get(f"/Users/{self.user}/Items", searchTerm=text,
                         Recursive="true", Limit=20,
                         IncludeItemTypes="Movie,Series").get("Items", [])

    def poster(self, item):
        if not (item.get("ImageTags") or {}).get("Primary"):
            return ""
        return (f"{self.base}/Items/{item['Id']}/Images/Primary"
                "?maxHeight=420&quality=80")

    def stream(self, item_id, model):
        """Direct play on Pi 4/5; H.264 1080p from the server on the
        light models, which cannot decode HEVC."""
        params = {"api_key": self.token, "DeviceId": "plumetv",
                  "MediaSourceId": item_id}
        if model in ("pi4", "pi5"):
            return (f"{self.base}/Videos/{item_id}/stream?static=true&"
                    + urllib.parse.urlencode(params))
        params.update(VideoCodec="h264", AudioCodec="aac,mp3,ac3",
                      MaxWidth=1920, VideoBitrate=8_000_000,
                      AudioBitrate=192_000, TranscodingMaxAudioChannels=2,
                      SegmentContainer="ts")
        return (f"{self.base}/Videos/{item_id}/master.m3u8?"
                + urllib.parse.urlencode(params))


class Plex:
    def __init__(self, base, token, opener=None):
        base = base.strip().rstrip("/")
        self.base = base if "://" in base else f"http://{base}"
        if urllib.parse.urlsplit(self.base).port is None:
            self.base += ":32400"
        self.token, self.http = token, Http(opener)

    def url(self, path):
        return (f"{self.base}{path}{'&' if '?' in path else '?'}"
                f"X-Plex-Token={self.token}")

    def get(self, path):
        return self.http.json(self.url(path)).get("MediaContainer") or {}

    def sections(self):
        return self.get("/library/sections").get("Directory", [])

    def deck(self):
        return self.get("/library/onDeck").get("Metadata", [])

    def children(self, path):
        return self.get(path).get("Metadata", [])

    def poster(self, item):
        thumb = item.get("grandparentThumb") or item.get("thumb")
        if not thumb:
            return ""
        return self.url("/photo/:/transcode?width=280&height=420&url="
                        + urllib.parse.quote(thumb, safe=""))

    def stream(self, item):
        try:
            return self.url(item["Media"][0]["Part"][0]["key"])
        except (KeyError, IndexError):
            return ""
