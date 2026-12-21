"""Native playback backends: IPTV (mpv), recording (ffmpeg),
lightweight Jellyfin/Plex clients.

Command builders are pure and tested; actually decoding video with
hardware acceleration, zapping latency and recording to USB/NAS
need real-hardware validation (Pi Zero first).
"""
import json
import re
import urllib.parse
import urllib.request

# Hardware decode per model: Pi Zero/3 use the legacy V4L2 M2M path
# via mpv's drm/kms output; Pi 4/5 use V4L2 request API (HEVC).
HWDEC = {
    "zero": "v4l2m2m-copy", "zero2": "v4l2m2m-copy", "pi3": "v4l2m2m-copy",
    "pi4": "v4l2request", "pi5": "v4l2request",
}


def mpv_command(url, model="zero", start_seconds=0, subtitles=True,
                audio_delay_ms=0, eq_af="", extra=()):
    """Fullscreen mpv for a stream/file, remote-friendly IPC socket."""
    cmd = ["mpv", "--fullscreen", "--no-terminal",
           f"--hwdec={HWDEC.get(model, 'auto-safe')}",
           "--vo=gpu", "--gpu-context=drm",
           "--input-ipc-server=/run/plumetv/mpv.sock",
           "--cache=yes", "--demuxer-max-bytes=32MiB",
           "--ytdl=no"]
    if start_seconds:
        cmd.append(f"--start={int(start_seconds)}")
    if not subtitles:
        cmd.append("--no-sub")
    if audio_delay_ms:
        cmd.append(f"--audio-delay={audio_delay_ms / 1000:.3f}")
    if eq_af:
        cmd.append(f"--af={eq_af}")
    cmd.extend(extra)
    cmd.append(url)
    return cmd


def zap_command(channel, model="zero", **kw):
    """Zapping = new mpv loadfile over IPC when running, else spawn.
    Returns (ipc_payload, spawn_command) so the shell can try IPC
    first for instant channel change."""
    url = channel["url"]
    return ({"command": ["loadfile", url, "replace"]},
            mpv_command(url, model=model, **kw))


def record_command(url, dest, duration_seconds=None):
    """ffmpeg stream copy (no re-encode: Pi Zero friendly)."""
    cmd = ["ffmpeg", "-nostdin", "-y", "-i", url,
           "-map", "0", "-c", "copy"]
    if duration_seconds:
        cmd += ["-t", str(int(duration_seconds))]
    cmd += ["-f", "mpegts", dest]
    return cmd


def recording_filename(channel_name, start_iso):
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", channel_name or "channel")
    stamp = re.sub(r"[^0-9]", "", start_iso or "")[:14]
    return f"{safe}-{stamp}.ts"


class _Http:
    def __init__(self, opener=None):
        self.opener = opener or urllib.request.urlopen

    def get_json(self, url, headers=None):
        req = urllib.request.Request(url, headers=headers or {})
        with self.opener(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))


class JellyfinClient:
    """Minimal Jellyfin client: auth, library, resume, direct play.

    Direct-play H.264 keeps Pi Zero viable; anything else asks the
    server to transcode (the server does the heavy work)."""

    def __init__(self, base_url, token="", user_id="", opener=None):
        self.base = base_url.rstrip("/")
        self.token = token
        self.user_id = user_id
        self.http = _Http(opener)

    def _headers(self):
        h = {"Content-Type": "application/json"}
        if self.token:
            h["Authorization"] = f'MediaBrowser Token="{self.token}"'
        return h

    def authenticate(self, username, password):
        body = json.dumps({"Username": username, "Pw": password}).encode()
        req = urllib.request.Request(
            f"{self.base}/Users/AuthenticateByName", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": 'MediaBrowser Client="PlumeTV", '
                     'Device="Raspberry Pi", DeviceId="plumetv", '
                     'Version="0.2.0"'})
        with self.http.opener(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.token = data.get("AccessToken", "")
        self.user_id = (data.get("User") or {}).get("Id", "")
        return {"token": self.token, "user_id": self.user_id}

    def resume_items(self, limit=20):
        data = self.http.get_json(
            f"{self.base}/Users/{self.user_id}/Items/Resume"
            f"?Limit={limit}&MediaTypes=Video", self._headers())
        return [self._item(i) for i in data.get("Items", [])]

    def latest(self, limit=20):
        data = self.http.get_json(
            f"{self.base}/Users/{self.user_id}/Items/Latest"
            f"?Limit={limit}", self._headers())
        items = data if isinstance(data, list) else data.get("Items", [])
        return [self._item(i) for i in items]

    def _item(self, raw):
        ticks = (raw.get("UserData") or {}).get("PlaybackPositionTicks", 0)
        return {"id": raw.get("Id"), "name": raw.get("Name"),
                "type": raw.get("Type"),
                "resume_seconds": ticks // 10_000_000,
                "poster": f"{self.base}/Items/{raw.get('Id')}"
                          "/Images/Primary"}

    def playback_url(self, item_id, model="zero"):
        """Direct stream URL; transcode profile only when the model
        cannot direct-play the likely codecs (Pi Zero/3: H.264)."""
        params = {"Static": "true", "api_key": self.token}
        if model in ("zero", "zero2", "pi3"):
            params = {"api_key": self.token, "VideoCodec": "h264",
                      "AudioCodec": "aac", "MaxHeight": "1080",
                      "TranscodingContainer": "ts",
                      "TranscodingProtocol": "hls"}
        return (f"{self.base}/Videos/{item_id}/stream?"
                + urllib.parse.urlencode(params))


class PlexClient:
    """Minimal Plex client: sections, on-deck (resume), direct play."""

    def __init__(self, base_url, token="", opener=None):
        self.base = base_url.rstrip("/")
        self.token = token
        self.http = _Http(opener)

    def _url(self, path):
        sep = "&" if "?" in path else "?"
        return f"{self.base}{path}{sep}X-Plex-Token={self.token}"

    def on_deck(self):
        data = self.http.get_json(self._url("/library/onDeck"),
                                  {"Accept": "application/json"})
        items = (data.get("MediaContainer") or {}).get("Metadata", [])
        return [{"id": i.get("ratingKey"), "name": i.get("title"),
                 "type": i.get("type"),
                 "resume_seconds": (i.get("viewOffset") or 0) // 1000}
                for i in items]

    def playback_url(self, part_key):
        return self._url(part_key)
