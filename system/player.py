"""Playback commands and media-server clients (Jellyfin, Plex)."""
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from system import tube

HERE = Path(__file__).resolve().parent
RUNTIME = "/run/plumetv"

# Pi 4 decodes H.264 and HEVC in hardware, Pi 5 only HEVC. The small
# boards normally use VLC (system/vlc.py). Without it, pictures are
# copied: on their direct path mpv puts the video on a layer of its own
# that may never appear, below subtitles that do.
HWDEC = {"zero": "v4l2m2m-copy", "zero2": "v4l2m2m-copy",
         "pi3": "v4l2m2m-copy", "pi4": "drm,v4l2m2m,v4l2m2m-copy",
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


def tv_sound(card):
    """card: ALSA name of the TV. The small boards talk to it directly,
    as Raspberry Pi advises without a desktop; the sound server, which
    may have started before the TV was found, is only the second try."""
    if not card:
        return ["--ao=pipewire,alsa"]
    return ["--ao=alsa,pipewire",
            f"--audio-device=alsa/sysdefault:CARD={card}"]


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
                live=False, playlist_start=None, ytdl=None,
                sound="", agent="", subs=(), card=None,
                sound_track=None, text_track=None):
    """ytdl: path of yt-dlp, when the list has pages of channels;
    sound: address of a separate sound track; card: see tv_sound."""
    cmd = ["mpv", f"--config-dir={HERE / 'mpv'}",
           f"--input-ipc-server={RUNTIME}/mpv.sock", *tv_sound(card),
           f"--audio-delay={settings['audioDelayMs'] / 1000:.3f}"]
    # Warnings only, in the journal: they are in the report of the box.
    cmd += ["--msg-level=all=warn", "--term-status-msg=",
            "--input-terminal=no"]
    if sound:
        cmd.append(f"--audio-file={sound}")
    cmd += [f"--sub-file={s}" for s in subs]
    if sound_track is not None:
        cmd.append(f"--aid={sound_track + 1}")
    if text_track is not None:
        cmd.append(f"--sid={text_track + 1 if text_track >= 0 else 'no'}")
    if agent:
        cmd.append(f"--user-agent={agent}")
    if audio:
        cmd += ["--no-video", "--force-window=no"]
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
                f"--ytdl-format={tube.wanted(height)}"]
        if ytdl.startswith("/"):  # the current one; YouTube needs a JS engine
            cmd.append("--ytdl-raw-options=js-runtimes=quickjs")
    else:
        cmd.append("--ytdl=no")
    return [*cmd, "--", url]


# Three letters of each language, as films write them.
SPOKEN = {
    "en": "eng", "fr": "fre fra", "es": "spa", "de": "ger deu",
    "it": "ita", "pt": "por", "nl": "dut nld", "pl": "pol", "ru": "rus",
    "uk": "ukr", "tr": "tur", "ar": "ara", "zh": "chi zho", "ja": "jpn",
    "ko": "kor", "hi": "hin", "sv": "swe", "da": "dan", "fi": "fin",
    "cs": "cze ces", "el": "gre ell", "he": "heb", "id": "ind",
    "vi": "vie", "th": "tha", "ms": "may msa", "ro": "rum ron",
    "hu": "hun", "no": "nor nob"}


def speaks(stream, language):
    code = (stream.get("Language") or "").lower()
    return bool(code) and (code[:2] == language and len(code) != 3
                           or code in SPOKEN.get(language, "").split())


def pick_tracks(streams, language, wanted=None, subtitles=True):
    """(sound, subtitles) to use, None for none. wanted: the names that
    were chosen for this film or series. Otherwise our language when it
    is there, and subtitles only for a film in another language."""
    wanted = wanted or {}
    kind = lambda k: [s for s in streams if s.get("Type") == k]  # noqa: E731

    def named(found, name):
        return next((s for s in found if track_id(s) == name), None)
    sounds, texts = kind("Audio"), kind("Subtitle")
    sound = named(sounds, wanted.get("Audio")) or next(
        (s for s in sounds if speaks(s, language)), None) or next(
        (s for s in sounds if s.get("IsDefault")), None) or next(
        iter(sounds), None)
    if wanted.get("Subtitle") == "none":
        return sound, None
    text = named(texts, wanted.get("Subtitle"))
    if not text and subtitles:
        known = sound and speaks(sound, language)
        mine = [s for s in texts if speaks(s, language)
                and bool(s.get("IsForced")) == bool(known)]
        text = next((s for s in mine if s.get("IsTextSubtitleStream")),
                    None) or next(iter(mine), None)
    return sound, text


def track_id(stream):
    """The same in every episode, unlike its number."""
    return "|".join(str(stream.get(k) or "") for k in (
        "Language", "Title", "Codec", "Channels", "IsForced"))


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
    app = "jellyfin"

    def __init__(self, base, token="", user="", opener=None):
        base = base.strip().rstrip("/")
        self.base = base if "://" in base else f"http://{base}"
        if urllib.parse.urlsplit(self.base).port is None and \
                self.base.startswith("http://"):
            self.base += ":8096"
        self.token, self.user, self.http = token, user, Http(opener)

    @staticmethod
    def discover(timeout=2):
        """Servers of the home network answer this broadcast."""
        found = {}
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.settimeout(timeout)
            try:
                s.sendto(b"Who is JellyfinServer?",
                         ("255.255.255.255", 7359))
                end = time.monotonic() + timeout
                while time.monotonic() < end:
                    data = json.loads(s.recv(4096))
                    if str(data["Address"]).startswith("http"):
                        found[data["Id"]] = {"name": str(data["Name"]),
                                             "base": data["Address"]}
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return list(found.values())

    @staticmethod
    def look(address, port=8096):
        """Servers on the usual port of this home network."""
        net, _, me = address.rpartition(".")
        if not net:
            return []

        def ask(host):
            try:
                socket.create_connection((host, port), .5).close()
                data = Http().json(f"http://{host}:{port}/System/Info/Public",
                                   timeout=3)
                return {"name": str(data["ServerName"]),
                        "base": f"http://{host}:{port}"}
            except (OSError, ValueError, KeyError, TypeError):
                return None
        with ThreadPoolExecutor(48) as pool:
            return [s for s in pool.map(ask, (
                f"{net}.{n}" for n in range(1, 255) if str(n) != me)) if s]

    def quick_start(self):
        """Quick Connect: a code to accept in a signed-in Jellyfin."""
        url = f"{self.base}/QuickConnect/Initiate"
        try:
            data = self.http.json(url, self._auth(), {})
        except urllib.error.HTTPError as exc:
            if exc.code != 405:
                raise
            data = self.http.json(url, self._auth())  # before 10.9
        return {"code": data["Code"], "secret": data["Secret"]}

    def quick_poll(self, secret):
        """The login once the code was accepted, else None."""
        if not self._get("/QuickConnect/Connect", secret=secret).get(
                "Authenticated"):
            return None
        return self._signed_in(self.http.json(
            f"{self.base}/Users/AuthenticateWithQuickConnect",
            self._auth(), {"Secret": secret}))

    def _signed_in(self, data):
        self.token = data["AccessToken"]
        self.user = data["User"]["Id"]
        return {"base": self.base, "token": self.token, "user": self.user}

    def _auth(self):
        head = ('MediaBrowser Client="PlumeTV", Device="PlumeTV", '
                'DeviceId="plumetv", Version="1.0"')
        if self.token:
            head += f', Token="{self.token}"'
        return {"Authorization": head}

    def login(self, name, password):
        return self._signed_in(self.http.json(
            f"{self.base}/Users/AuthenticateByName", self._auth(),
            {"Username": name, "Pw": password}))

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

    def backdrop(self, item):
        """A wide picture of the film, "" when there is none."""
        for key, tags in (("Id", "BackdropImageTags"),
                          ("ParentBackdropItemId",
                           "ParentBackdropImageTags")):
            if item.get(key) and item.get(tags):
                return (f"{self.base}/Items/{item[key]}/Images/Backdrop/0"
                        "?maxWidth=900&quality=80")
        return ""

    def file(self, item_id, source=""):
        """The film as it is on the server."""
        return f"{self.base}/Videos/{item_id}/stream?" + \
            urllib.parse.urlencode({
                "static": "true", "MediaSourceId": source or item_id,
                "DeviceId": "plumetv", "ApiKey": self.token})

    def address(self, item):
        return self.file(item["Id"])

    @staticmethod
    def profile(model):
        """What this board can play by itself."""
        light = model in ("zero", "zero2", "pi3")
        codecs = "h264,mpeg4,mpeg2video,vp8" + (
            "" if light else ",hevc,vp9,av1,vc1")

        def most(name, value):
            return {"Condition": "LessThanEqual", "Property": name,
                    "Value": str(value), "IsRequired": False}
        limits = [most("Width", 1920), most("Height", 1088)] if light else []
        return {
            "Name": "PlumeTV", "MaxStreamingBitrate":
            40_000_000 if light else 140_000_000,
            "DirectPlayProfiles": [{"Type": "Video", "VideoCodec": codecs}],
            "TranscodingProfiles": [{
                "Type": "Video", "Context": "Streaming", "Protocol": "hls",
                "Container": "ts", "VideoCodec": "h264",
                "AudioCodec": "aac,mp3,ac3", "MaxAudioChannels": "2"}],
            "CodecProfiles": [
                {"Type": "Video", "Codec": "h264", "Conditions": [
                    *limits, most("VideoBitDepth", 8)]},
                *([{"Type": "Video", "Conditions": limits}] if light
                  else [])],
            "SubtitleProfiles": [
                {"Format": f, "Method": way} for f in (
                    "srt", "subrip", "ass", "ssa", "vtt", "pgssub", "dvdsub",
                    "dvbsub") for way in (("Embed", "External") if len(f) < 4
                                          or f == "subrip" else ("Embed",))]}

    def item(self, item_id):
        return self._get(f"/Users/{self.user}/Items/{item_id}")

    def after(self, series, item_id):
        """The next episode, None after the last one."""
        found = self._get(f"/Shows/{series}/Episodes", UserId=self.user,
                          StartItemId=item_id, Limit=2).get("Items", [])
        return found[1] if len(found) > 1 else None

    def next_up(self):
        return self._get("/Shows/NextUp", UserId=self.user,
                         Limit=20).get("Items", [])

    def play(self, it, model, sound=None, text=None, convert=False):
        """Ask the server: the file itself when this board can play it,
        converted only when it cannot. sound, text: from pick_tracks."""
        item_id = it["Id"]
        data = self.http.json(
            f"{self.base}/Items/{item_id}/PlaybackInfo?UserId={self.user}",
            self._auth(), {
                "UserId": self.user, "DeviceProfile": self.profile(model),
                "MediaSourceId": item_id,
                **({"AudioStreamIndex": sound["Index"]} if sound else {}),
                "SubtitleStreamIndex": text["Index"] if text else -1,
                "AutoOpenLiveStream": True, "EnableDirectPlay": not convert,
                "EnableDirectStream": not convert}, timeout=40)
        source = next(iter(data.get("MediaSources") or []), None)
        if not source:
            raise OSError(data.get("ErrorCode") or "no source")
        url, ready = source.get("TranscodingUrl"), \
            source.get("SupportsDirectPlay") and not convert
        if url and not ready:
            url = self.base + url
            if model in ("zero", "zero2", "pi3") and "MaxWidth=" not in url:
                # 720p: a server without a video chip can follow.
                url = re.sub(r"VideoBitrate=\d+", lambda m: "VideoBitrate="
                             + str(min(5_000_000, int(m[0][13:]))), url) \
                    + "&MaxWidth=1280"
            streams = None
        else:  # also when this account may not convert
            url = self.file(item_id, source.get("Id"))
            streams = source.get("MediaStreams") or []
        # Numbers of the tracks in the file; a converted one has only
        # those that were asked for.
        numbers, subs = {"sound_track": None, "text_track": -1}, []
        inside = [s for s in streams or [] if not s.get("IsExternal")]
        if sound and streams:
            numbers["sound_track"] = next((n for n, s in enumerate(
                s for s in inside if s["Type"] == "Audio")
                if s["Index"] == sound["Index"]), None)
        if text:
            texts = [s["Index"] for s in inside if s["Type"] == "Subtitle"]
            now = next((s for s in source.get("MediaStreams") or []
                        if s.get("Index") == text["Index"]), {})
            if text["Index"] in texts:
                numbers["text_track"] = texts.index(text["Index"])
            elif now.get("DeliveryUrl", "").startswith("/"):
                # VLC goes by the end of the name.
                subs = [self.base + now["DeliveryUrl"].replace(
                    ".subrip", ".srt")]
                numbers["text_track"] = len(texts)  # added at the end
        # In the order of the file, for the options during the film.
        names = {k: [track_id(s) for s in inside if s["Type"] == k]
                 for k in ("Audio", "Subtitle")} if streams else {}
        if subs and names:
            names["Subtitle"].append(track_id(text))
        return {"url": url, "subs": subs, **numbers, "names": names,
                "session": data.get("PlaySessionId") or ""}

    def stopped(self, item_id, session, seconds, over=True, length=0):
        """Resume on any screen; the server also ends its conversion.
        over: False while it still plays."""
        req = urllib.request.Request(
            f"{self.base}/Sessions/Playing/"
            + ("Stopped" if over else "Progress"), method="POST",
            data=json.dumps({
                "ItemId": item_id, "MediaSourceId": item_id,
                "PlaySessionId": session,
                "PositionTicks": int(seconds * 10_000_000)}).encode(),
            headers={**self._auth(), "Content-Type": "application/json"})
        self.http.opener(req, timeout=10).close()


class Plex:
    """Speaks of films in the words of Jellyfin (Name, MediaStreams...),
    so that the screens and the choice of languages are the same."""
    app = "plex"
    # Our side of the bargain: without it the server refuses to convert.
    PROFILE = ("add-transcode-target(type=videoProfile&context=streaming&"
               "protocol=hls&container=mpegts&videoCodec=h264&"
               "audioCodec=aac,ac3)")

    def __init__(self, base, token, opener=None, device="plumetv"):
        base = base.strip().rstrip("/")
        self.base = base if "://" in base else f"http://{base}"
        if urllib.parse.urlsplit(self.base).port is None and \
                self.base.startswith("http://"):
            self.base += ":32400"
        self.token, self.http, self.device = token, Http(opener), device

    def url(self, path, /, **params):
        query = urllib.parse.urlencode({**params, "X-Plex-Token": self.token})
        return f"{self.base}{path}{'&' if '?' in path else '?'}{query}"

    def get(self, path, /, **params):
        return self.http.json(self.url(path, **params)).get(
            "MediaContainer") or {}

    def _items(self, path, /, **params):
        return [self.translate(m) for m in
                self.get(path, **params).get("Metadata", [])]

    @staticmethod
    def translate(m):
        kinds = {2: "Audio", 3: "Subtitle"}
        parts = [p for media in m.get("Media") or [] for p in
                 media.get("Part") or []][:1]
        kind = m.get("type")
        return {
            "Id": str(m.get("ratingKey")), "Name": m.get("title", ""),
            "Type": {"movie": "Movie", "episode": "Episode", "show": "Series",
                     "season": "Season"}.get(kind, kind),
            "IsFolder": kind in ("show", "season", "artist", "album",
                                 "collection"),
            "SeriesId": str(m.get("grandparentRatingKey") or "")
            if kind == "episode" else "",
            "Parent": m.get("parentTitle", ""),
            "SeriesName": m.get("grandparentTitle", ""),
            "IndexNumber": m.get("index", 0),
            "ParentIndexNumber": m.get("parentIndex", 0),
            "ProductionYear": m.get("year"),
            "OfficialRating": m.get("contentRating"),
            "Overview": m.get("summary", ""),
            "RunTimeTicks": (m.get("duration") or 0) * 10_000,
            "UserData": {
                "PlaybackPositionTicks": (m.get("viewOffset") or 0) * 10_000,
                "Played": bool(m.get("viewCount"))},
            "Key": m.get("key", ""), "Media": m.get("Media") or [],
            "Thumb": m.get("grandparentThumb") or m.get("thumb") or "",
            "Art": m.get("art") or "",
            "MediaStreams": [{
                "Type": kinds[s["streamType"]], "Index": s["id"],
                "Language": s.get("languageCode"), "Title": s.get("title"),
                "Codec": s.get("codec"), "Channels": s.get("channels"),
                "IsForced": bool(s.get("forced")),
                "IsDefault": bool(s.get("default")),
                "IsExternal": bool(s.get("key")), "Key": s.get("key", ""),
                "IsTextSubtitleStream": s.get("codec") in (
                    "srt", "ass", "ssa", "mov_text", "vtt", "webvtt")}
                for p in parts for s in p.get("Stream") or []
                if s.get("streamType") in kinds]}

    def sections(self):
        return [s for s in self.get("/library/sections").get("Directory", [])
                if s.get("type") != "photo"]

    def deck(self):
        """Films begun and next episodes, in the order of the server."""
        return self._items("/library/onDeck")

    def latest(self):
        found = self._items("/library/recentlyAdded")
        for i in found:
            if i["Type"] == "Season" and i["Parent"]:
                i["Name"] = f"{i['Parent']} · {i['Name']}"
        return found

    def search(self, text):
        return [i for i in self._items("/search", query=text) if i["Type"] in (
            "Movie", "Series", "Episode", "artist", "album")][:20]

    def children(self, path):
        return self._items(path)

    def item(self, item_id):
        found = self._items(f"/library/metadata/{int(item_id)}")
        if not found:
            raise OSError("this film is no longer on the server")
        return found[0]

    def after(self, series, item_id):
        """The next episode, None after the last one."""
        every = self._items(f"/library/metadata/{int(series)}/allLeaves")
        place = next((n for n, i in enumerate(every)
                      if i["Id"] == str(item_id)), None)
        if place is None or place + 1 >= len(every):
            return None
        here, follow = every[place], every[place + 1]
        # Season 0 holds the extras: none of them leads to season 1.
        return None if not here["ParentIndexNumber"] and \
            follow["ParentIndexNumber"] else follow

    def picture(self, path, width, height):
        return self.url("/photo/:/transcode", width=width, height=height,
                        minSize=1, upscale=1, url=path) if path else ""

    def poster(self, item):
        return self.picture(item.get("Thumb"), 280, 420)

    def backdrop(self, item):
        return self.picture(item.get("Art"), 900, 506)

    def address(self, item):
        """The file itself, "" when the server has none."""
        try:
            return self.url(item["Media"][0]["Part"][0]["key"])
        except (KeyError, IndexError):
            return ""

    @staticmethod
    def readable(media, model):
        """Can this board play it by itself? As for Jellyfin."""
        light = model in ("zero", "zero2", "pi3")
        codec = media.get("videoCodec") or ""
        if light and ((media.get("height") or 0) > 1088 or
                      (media.get("width") or 0) > 1920):
            return False
        deep = any(s.get("streamType") == 1 and (s.get("bitDepth") or 8) > 8
                   for p in media.get("Part") or []
                   for s in p.get("Stream") or [])
        if codec == "h264":
            return not deep
        return codec in ("mpeg4", "mpeg2video", "vp8") or not light and \
            codec in ("hevc", "vp9", "av1", "vc1")

    def play(self, it, model, sound=None, text=None, convert=False):
        """The file itself when this board can play it, converted by the
        server when it cannot. sound, text: from pick_tracks."""
        media = next(iter(it["Media"]), None)
        if not media or not media.get("Part"):
            raise OSError("no file")
        streams, part = it["MediaStreams"], media["Part"][0]
        if it["Type"] == "track":
            return {"url": self.address(it)}
        if convert or not self.readable(media, model):
            return self.converted(it, part, model, sound, text, convert)
        inside = [s for s in streams if not s["IsExternal"]]
        names = {k: [track_id(s) for s in inside if s["Type"] == k]
                 for k in ("Audio", "Subtitle")}

        def number(track):
            return next((n for n, s in enumerate(
                s for s in inside if s["Type"] == track["Type"])
                if s["Index"] == track["Index"]), None)
        subs, text_track = [], -1
        if text and text["IsExternal"]:
            # VLC goes by the end of the name.
            subs = [self.url(f"{text['Key']}.{text['Codec']}")]
            text_track = len(names["Subtitle"])  # added at the end
            names["Subtitle"].append(track_id(text))
        elif text:
            text_track = number(text)
        return {"url": self.address(it), "subs": subs, "names": names,
                "sound_track": number(sound) if sound else None,
                "text_track": text_track, "session": ""}

    def converted(self, it, part, model, sound, text, convert):
        """The server only listens to the tracks chosen on the file. It
        draws the subtitles in the picture. A session that was stopped
        is refused later: each film has a new one."""
        try:
            self._tell(self.url(f"/library/parts/{part['id']}", **{
                **({"audioStreamID": sound["Index"]} if sound else {}),
                "subtitleStreamID": text["Index"] if text else 0}), "PUT")
        except OSError as exc:  # a guest may not choose
            print(f"plex: tracks: {exc}", flush=True)
        light = model in ("zero", "zero2", "pi3")
        session = f"{self.device}-{os.urandom(6).hex()}"
        wish = {
            "path": it["Key"], "protocol": "hls", "mediaIndex": 0,
            "partIndex": 0, "directPlay": 0,
            "directStream": 0 if convert else 1, "fastSeek": 1,
            "subtitles": "burn", "videoQuality": 90,
            # 720p: a server without a video chip can follow.
            "videoResolution": "1280x720" if light else "1920x1080",
            "maxVideoBitrate": 5000 if light else 20000,
            "session": session, "X-Plex-Client-Identifier": self.device,
            "X-Plex-Product": "PlumeTV", "X-Plex-Platform": "Linux",
            "X-Plex-Client-Profile-Name": "Generic",
            "X-Plex-Client-Profile-Extra": self.PROFILE}
        where = "/video/:/transcode/universal/"
        # It refuses a film that it has not thought about before.
        said = self.get(where + "decision", **wish)
        if (said.get("transcodeDecisionCode") or 1000) >= 2000:
            raise OSError(said.get("transcodeDecisionText") or "refused")
        return {"session": session, "subs": [], "names": {},
                "sound_track": None, "text_track": -1,
                "url": self.url(where + "start.m3u8", **wish)}

    def _tell(self, url, method="POST"):
        self.http.opener(urllib.request.Request(url, method=method, headers={
            "Accept": "application/json",
            "X-Plex-Client-Identifier": self.device,
            "X-Plex-Product": "PlumeTV",
            "X-Plex-Device-Name": "PlumeTV"}), timeout=10).close()

    def stopped(self, item_id, session, seconds, over=True, length=0):
        """Resume on any screen; the server also ends its conversion.
        over: False while it still plays."""
        self._tell(self.url("/:/timeline", **{
            "ratingKey": item_id, "key": f"/library/metadata/{item_id}",
            "identifier": "com.plexapp.plugins.library",
            "state": "stopped" if over else "playing",
            "time": int(seconds * 1000), "duration": int(length * 1000),
            **({"X-Plex-Session-Identifier": session} if session else {})}))
        if session:  # a pause must not end the conversion, the end must
            self._tell(self.url("/video/:/transcode/universal/"
                                + ("stop" if over else "ping"),
                                session=session), "GET")


class PlexAccount:
    """Sign-in with a short code typed on plex.tv/link."""

    def __init__(self, device, opener=None):
        self.http = Http(opener)
        self.head = {"X-Plex-Client-Identifier": device,
                     "X-Plex-Product": "PlumeTV",
                     "X-Plex-Device-Name": "PlumeTV"}

    def start(self):
        data = self.http.json("https://plex.tv/api/v2/pins", self.head, {})
        return {"code": data["code"], "id": data["id"]}

    def poll(self, pin):
        """The login once the code was typed, else None."""
        token = self.http.json(f"https://plex.tv/api/v2/pins/{int(pin)}",
                               self.head).get("authToken")
        return self.server(token) if token else None

    def server(self, token):
        """First server that answers, at home before the internet."""
        devices = self.http.json(
            "https://plex.tv/api/v2/resources?includeHttps=1&includeRelay=1",
            {**self.head, "X-Plex-Token": token})
        ways = []
        for dev in devices:
            if "server" not in (dev.get("provides") or "").split(","):
                continue
            for c in dev.get("connections") or []:
                rank = (not dev.get("owned"), not c.get("local"),
                        bool(c.get("relay")))
                key = dev.get("accessToken") or token
                if c.get("local"):
                    ways.append((rank, f"http://{c['address']}:{c['port']}",
                                 key))
                ways.append((rank, c["uri"], key))
        for _, base, key in sorted(ways, key=lambda w: w[0]):
            client = Plex(base, key, self.http.opener)
            try:
                self.http.json(client.url("/library/sections"), timeout=4)
            except (OSError, ValueError):
                continue
            return {"base": client.base, "token": key}
        raise OSError("no Plex server answers")
