"""Films, music and radios sent by a phone or a PC of the home (DLNA).

The box is a "media renderer": VLC, BubbleUPnP, a Freebox or Windows
find it and give it an address, and our own player plays it, with the
remote, the panel and the sound of the TV. Nobody outside of the home
network gets an answer.
"""
import html
import re
import socket
import struct
import threading
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address

from system import device
from system.panel import Mpv

PORT = 49595
GROUP = ("239.255.255.250", 1900)
DEVICE = "urn:schemas-upnp-org:device:MediaRenderer:1"
TYPES = {n: f"urn:schemas-upnp-org:service:{n}:1" for n in (
    "AVTransport", "RenderingControl", "ConnectionManager")}
SERVER = "Linux UPnP/1.0 PlumeTV/1.0"
LAST = 1800                    # seconds that others remember us
FORMATS = (
    "video/mp4 video/x-matroska video/x-msvideo video/avi video/mpeg "
    "video/mp2t video/vnd.dlna.mpeg-tts video/webm video/quicktime "
    "video/x-ms-wmv video/3gpp video/x-flv video/ogg "
    "application/vnd.apple.mpegurl application/x-mpegURL "
    "audio/mpeg audio/mp4 audio/x-m4a audio/aac audio/flac audio/x-flac "
    "audio/ogg audio/opus audio/wav audio/x-wav audio/x-ms-wma "
    "audio/vnd.dlna.adts audio/L16").split()
MUSIC = (".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wav", ".wma")
# What the standard asks for: name -> arguments, "<" for an answer.
ACTIONS = {
    "AVTransport": {
        "SetAVTransportURI": "CurrentURI CurrentURIMetaData",
        "GetMediaInfo": "<NrTracks <MediaDuration <CurrentURI "
                        "<CurrentURIMetaData <NextURI <NextURIMetaData "
                        "<PlayMedium <RecordMedium <WriteStatus",
        "GetTransportInfo": "<CurrentTransportState "
                            "<CurrentTransportStatus <CurrentSpeed",
        "GetPositionInfo": "<Track <TrackDuration <TrackMetaData <TrackURI "
                           "<RelTime <AbsTime <RelCount <AbsCount",
        "GetDeviceCapabilities": "<PlayMedia <RecMedia <RecQualityModes",
        "GetTransportSettings": "<PlayMode <RecQualityMode",
        "GetCurrentTransportActions": "<Actions",
        "Play": "Speed", "Pause": "", "Stop": "", "Seek": "Unit Target",
        "Next": "", "Previous": ""},
    "RenderingControl": {
        "ListPresets": "<CurrentPresetNameList",
        "SelectPreset": "PresetName",
        "GetVolume": "Channel <CurrentVolume",
        "SetVolume": "Channel DesiredVolume",
        "GetMute": "Channel <CurrentMute",
        "SetMute": "Channel DesiredMute"},
    "ConnectionManager": {
        "GetProtocolInfo": "<Source <Sink",
        "GetCurrentConnectionIDs": "<ConnectionIDs",
        "GetCurrentConnectionInfo":
            "ConnectionID <RcsID <AVTransportID <ProtocolInfo "
            "<PeerConnectionManager <PeerConnectionID <Direction <Status"}}
STATES = ("STOPPED", "PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING",
          "NO_MEDIA_PRESENT")


class Refused(Exception):
    """An error of the standard: (number, words)."""


def is_home(address):
    try:
        ip = ip_address(address.split("%")[0])
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return (ip.is_private or ip.is_link_local) and not ip.is_unspecified


def hms(seconds):
    s = max(0, int(seconds))
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"


def seconds_of(text):
    found = re.fullmatch(r"(\d+):(\d\d?):(\d\d?)(\.\d+)?", text.strip())
    if not found:
        raise Refused(711, "Illegal seek target")
    return int(found[1]) * 3600 + int(found[2]) * 60 + int(found[3])


def parse(text):
    """XML of somebody else: no document type, so no entities."""
    if b"<!" in text.replace(b"<![CDATA[", b""):
        raise ValueError("document type")
    return ET.fromstring(text)


def describe(meta, url):
    """Title, picture and whether it is music."""
    title = image = kind = ""
    try:
        for node in parse(meta.encode()).iter() if meta else ():
            name = node.tag.rpartition("}")[2]
            words = (node.text or "").strip()
            if name == "title":
                title = title or words
            elif name == "albumArtURI" and words.startswith("http"):
                image = image or words
            elif name == "class":
                kind = kind or words
            elif name == "res" and not kind:
                kind = node.get("protocolInfo", "").split(":")[2:3]
                kind = kind[0] if kind else ""
    except (ET.ParseError, ValueError):
        pass
    path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
    if "imageItem" in kind or kind.startswith("image/") or \
            path.lower().endswith((".jpg", ".jpeg", ".png", ".gif")):
        raise Refused(714, "Illegal MIME-type")
    name = path.rstrip("/").rpartition("/")[2]
    music = "audioItem" in kind or kind.startswith("audio/") or (
        not kind and path.lower().endswith(MUSIC))
    return {"title": (title or name or "DLNA")[:200], "image": image,
            "audio": music}


class Receiver:
    def __init__(self, core, port=PORT, group=GROUP):
        self.core, self.port, self.group = core, port, group
        self.web = self.ear = None
        self.lock = threading.RLock()
        self.link, self.meta, self.asked = "", "", 0
        self.seen = (0, None, None)     # time, token, what the player says
        self.guests = {}                # id -> who wants to know changes
        self.told = None

    @property
    def udn(self):
        return "uuid:" + str(uuid.uuid5(uuid.NAMESPACE_DNS,
                                        self.core.state.device_id))

    # -- on and off ------------------------------------------------------
    def start(self):
        with self.lock:
            if self.web:
                return
            handler = type("Bound", (Handler,), {"box": self})
            self.web = Web(("0.0.0.0", self.port), handler)
            self.port = self.web.server_address[1]
            self.stop_it = threading.Event()
        for job in (self.web.serve_forever, self.listen, self.watch):
            threading.Thread(target=job, daemon=True, name="dlna").start()

    def stop(self):
        with self.lock:
            web, self.web = self.web, None
            if not web:
                return
            self.stop_it.set()
            self.announce("byebye")
            self.guests.clear()
        web.shutdown()
        web.server_close()

    # -- to be found -------------------------------------------------------
    def names(self):
        return ["upnp:rootdevice", self.udn, DEVICE, *TYPES.values()]

    def usn(self, name):
        return self.udn if name == self.udn else f"{self.udn}::{name}"

    def announce(self, what="alive"):
        here = device.lan_address()
        if not here:
            return
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                             socket.inet_aton(here))
                for name in self.names():
                    s.sendto((
                        f"NOTIFY * HTTP/1.1\r\nHOST: {self.group[0]}:1900\r\n"
                        f"CACHE-CONTROL: max-age={LAST}\r\nLOCATION: http://"
                        f"{here}:{self.port}/device.xml\r\nNT: {name}\r\n"
                        f"NTS: ssdp:{what}\r\nSERVER: {SERVER}\r\n"
                        f"USN: {self.usn(name)}\r\n\r\n").encode(),
                        self.group)
        except OSError:
            pass                        # no network for now

    def answers(self, text, here):
        """To "who is there?": one answer for each name asked for."""
        if not text.startswith("M-SEARCH") or "ssdp:discover" not in text:
            return []
        want = re.search(r"(?im)^ST:[ \t]*(\S+)", text)
        want = want[1] if want else ""
        return [(f"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age={LAST}\r\n"
                 f"EXT:\r\nLOCATION: http://{here}:{self.port}/device.xml"
                 f"\r\nSERVER: {SERVER}\r\nST: {name}\r\n"
                 f"USN: {self.usn(name)}\r\n\r\n").encode()
                for name in self.names() if want in ("ssdp:all", name)]

    def listen(self):
        stop, joined, again = self.stop_it, None, 0
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("", self.group[1]))
            s.settimeout(1)
            while not stop.is_set():
                if time.monotonic() > again:
                    # The network may come later, or change.
                    here = device.lan_address()
                    if here and here != joined:
                        try:
                            s.setsockopt(
                                socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                                struct.pack("4s4s", socket.inet_aton(
                                    self.group[0]), socket.inet_aton(here)))
                            joined = here
                        except OSError:
                            pass
                    self.announce()
                    again = time.monotonic() + (300 if joined else 15)
                try:
                    data, who = s.recvfrom(2048)
                    if is_home(who[0]):
                        for answer in self.answers(
                                data.decode("latin-1"), way_to(who[0])):
                            s.sendto(answer, who)
                except TimeoutError:
                    pass
                except OSError:
                    stop.wait(1)

    # -- what plays ---------------------------------------------------------
    def mine(self):
        """What we started and still runs, None otherwise."""
        for info in (self.core.running, self.core.now_playing):
            if info and info["entry"].get("app") == "dlna":
                return info
        return None

    def player(self, info):
        return Mpv() if info["kind"] == "audio" else self.core.panel.player

    def look(self, fresh=False):
        info = self.mine()
        if not info:
            return None
        when, token, now = self.seen
        if fresh or token != info["token"] or time.monotonic() - when > .8:
            now = self.player(info).look()
            self.seen = (time.monotonic(), info["token"], now)
        return now

    def status(self):
        if not self.link:
            return "NO_MEDIA_PRESENT"
        if not self.mine():
            # Being opened, or opened again another way.
            return "TRANSITIONING" if "retry" in self.core.jobs or \
                time.monotonic() - self.asked < 2 else "STOPPED"
        now = self.look()
        return "TRANSITIONING" if not now else \
            "PAUSED_PLAYBACK" if now["paused"] else "PLAYING"

    def play(self):
        info = self.mine()
        if info and info["entry"]["url"] == self.link:
            now = self.look(fresh=True)
            if now and now["paused"]:
                self.player(info).pause()
            return
        if not self.link:
            raise Refused(701, "Nothing to play")
        about = describe(self.meta, self.link)
        self.asked = time.monotonic()
        if self.core.state.settings["cecWake"]:
            self.core.spawn("dlna-wake", device.cec_wake)
        out = self.core.action("play", {
            "url": self.link, "app": "dlna", **about})
        if out.get("error"):
            self.asked = 0
            self.core.toast(out.get("toast", ""), "warning")
            raise Refused(704, "Playing failed")
        self.core.emit("refresh")

    def halt(self):
        self.asked = 0
        if self.mine():
            self.core.stop_running()
            self.core.emit("refresh")

    # -- orders ---------------------------------------------------------------
    def order(self, service, name, given):
        if name not in ACTIONS.get(service, {}):
            raise Refused(401, "Invalid Action")
        if given.get("InstanceID", "0") != "0":
            raise Refused(718, "Invalid InstanceID")
        return getattr(self, "on_" + name)(given) or {}

    def on_SetAVTransportURI(self, given):
        link = (given.get("CurrentURI") or "").strip()
        if link:
            parts = urllib.parse.urlsplit(link)
            host = parts.hostname or ""
            if parts.scheme not in ("http", "https") or not host or \
                    host == "localhost" or host.startswith("127.") or \
                    host in ("::1", "0.0.0.0", "::"):
                raise Refused(716, "Resource not found")
        meta = given.get("CurrentURIMetaData") or ""
        if link:
            describe(meta, link)
        playing = self.mine()
        self.link, self.meta = link, meta
        if playing and playing["entry"]["url"] != link:
            # The next one of a list: the phone may not say "play".
            if link:
                self.play()
            else:
                self.halt()

    def on_Play(self, given):
        self.play()

    def on_Pause(self, given):
        info, now = self.mine(), self.look(fresh=True)
        if not now:
            raise Refused(701, "Transition not available")
        if not now["paused"]:
            self.player(info).pause()

    def on_Stop(self, given):
        self.halt()

    def on_Next(self, given):
        raise Refused(711, "Illegal seek target")
    on_Previous = on_Next

    def on_Seek(self, given):
        if given.get("Unit") not in ("REL_TIME", "ABS_TIME"):
            raise Refused(710, "Seek mode not supported")
        there = seconds_of(given.get("Target") or "")
        info = self.mine()
        if not info:
            raise Refused(701, "Transition not available")
        self.player(info).seek(there)

    def on_GetTransportInfo(self, given):
        return {"CurrentTransportState": self.status(),
                "CurrentTransportStatus": "OK", "CurrentSpeed": "1"}

    def on_GetPositionInfo(self, given):
        now = self.look() or {"position": 0, "duration": 0}
        here = hms(now["position"])
        return {"Track": int(bool(self.link)),
                "TrackDuration": hms(now["duration"]),
                "TrackMetaData": self.meta, "TrackURI": self.link,
                "RelTime": here, "AbsTime": here,
                "RelCount": 2147483647, "AbsCount": 2147483647}

    def on_GetMediaInfo(self, given):
        now = self.look() or {"duration": 0}
        return {"NrTracks": int(bool(self.link)),
                "MediaDuration": hms(now["duration"]),
                "CurrentURI": self.link, "CurrentURIMetaData": self.meta,
                "NextURI": "", "NextURIMetaData": "",
                "PlayMedium": "NETWORK" if self.link else "NONE",
                "RecordMedium": "NOT_IMPLEMENTED",
                "WriteStatus": "NOT_IMPLEMENTED"}

    def on_GetDeviceCapabilities(self, given):
        return {"PlayMedia": "NETWORK", "RecMedia": "NOT_IMPLEMENTED",
                "RecQualityModes": "NOT_IMPLEMENTED"}

    def on_GetTransportSettings(self, given):
        return {"PlayMode": "NORMAL", "RecQualityMode": "NOT_IMPLEMENTED"}

    def on_GetCurrentTransportActions(self, given):
        return {"Actions": "Play,Pause,Stop,Seek" if self.mine()
                else "Play" if self.link else ""}

    def on_ListPresets(self, given):
        return {"CurrentPresetNameList": "FactoryDefaults"}

    def on_SelectPreset(self, given):
        pass

    def on_GetVolume(self, given):
        return {"CurrentVolume": self.core.state.settings["volume"]}

    def on_SetVolume(self, given):
        try:
            level = max(0, min(100, int(given["DesiredVolume"])))
        except (KeyError, ValueError):
            raise Refused(402, "Invalid Args") from None
        s = self.core.state.settings
        self.core.do_volume(level - s["volume"])

    def on_GetMute(self, given):
        return {"CurrentMute": int(self.core.state.settings["muted"])}

    def on_SetMute(self, given):
        want = (given.get("DesiredMute") or "").lower() in ("1", "true", "yes")
        if want != self.core.state.settings["muted"]:
            self.core.do_volume(mute=True)

    def on_GetProtocolInfo(self, given):
        return {"Source": "", "Sink": ",".join(
            f"http-get:*:{f}:*" for f in FORMATS)}

    def on_GetCurrentConnectionIDs(self, given):
        return {"ConnectionIDs": "0"}

    def on_GetCurrentConnectionInfo(self, given):
        return {"RcsID": 0, "AVTransportID": 0, "ProtocolInfo": "",
                "PeerConnectionManager": "", "PeerConnectionID": -1,
                "Direction": "Input", "Status": "OK"}

    # -- tell the phone ---------------------------------------------------------
    def subscribe(self, service, who, callback):
        """Only to the one who asks: no messages to somebody else."""
        for link in re.findall(r"<([^>]+)>", callback):
            parts = urllib.parse.urlsplit(link)
            if parts.scheme == "http" and parts.hostname == who:
                break
        else:
            raise Refused(412, "Precondition Failed")
        sid = f"uuid:{uuid.uuid4()}"
        with self.lock:
            while len(self.guests) >= 20:
                self.guests.pop(next(iter(self.guests)))
            self.guests[sid] = {"link": link, "service": service, "n": 0,
                                "until": time.time() + LAST}
        threading.Timer(.2, self.tell, (sid, self.changes(service))).start()
        return sid

    def changes(self, service):
        if service == "ConnectionManager":
            return {**self.on_GetProtocolInfo({}),
                    "CurrentConnectionIDs": "0"}
        quote = lambda x: html.escape(str(x), True)  # noqa: E731
        if service == "AVTransport":
            # Not the place: a phone asks for it itself.
            now = self.look() or {"duration": 0}
            values = {"TransportState": self.status(),
                      "TransportStatus": "OK",
                      "AVTransportURI": self.link,
                      "CurrentTrackURI": self.link,
                      "CurrentTrackMetaData": self.meta,
                      "CurrentTrackDuration": hms(now["duration"]),
                      "CurrentTransportActions":
                      self.on_GetCurrentTransportActions({})["Actions"]}
            space = "AVT"
        else:
            s, space = self.core.state.settings, "RCS"
            values = {"Volume": s["volume"], "Mute": int(s["muted"])}
        where = ' channel="Master"' if space == "RCS" else ""
        inner = "".join(
            f'<{k}{where} val="{quote(v)}"/>' for k, v in values.items())
        return {"LastChange": f'<Event xmlns="urn:schemas-upnp-org:metadata-'
                              f'1-0/{space}/"><InstanceID val="0">{inner}'
                              "</InstanceID></Event>"}

    def tell(self, sid, values):
        with self.lock:
            guest = self.guests.get(sid)
            if not guest:
                return
            n, guest["n"] = guest["n"], guest["n"] + 1
        parts = urllib.parse.urlsplit(guest["link"])
        body = ('<?xml version="1.0"?><e:propertyset xmlns:e="urn:schemas-'
                'upnp-org:event-1-0">' + "".join(
                    f"<e:property><{k}>{html.escape(str(v))}</{k}>"
                    "</e:property>" for k, v in values.items())
                + "</e:propertyset>").encode()
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query
                                      else "")
        try:
            with socket.create_connection(
                    (parts.hostname, parts.port or 80), 3) as s:
                s.sendall((
                    f"NOTIFY {path} HTTP/1.1\r\nHOST: {parts.netloc}\r\n"
                    'CONTENT-TYPE: text/xml; charset="utf-8"\r\n'
                    f"CONTENT-LENGTH: {len(body)}\r\nNT: upnp:event\r\n"
                    f"NTS: upnp:propchange\r\nSID: {sid}\r\nSEQ: {n}\r\n"
                    "CONNECTION: close\r\n\r\n").encode() + body)
                s.recv(64)
        except (OSError, ValueError, UnicodeError):
            with self.lock:             # the phone has left
                self.guests.pop(sid, None)

    def watch(self):
        """Changes made with the remote, or the end of the film."""
        stop, told = self.stop_it, {}
        while not stop.wait(1):
            with self.lock:
                now = time.time()
                self.guests = {k: g for k, g in self.guests.items()
                               if g["until"] > now}
                guests = dict(self.guests)
            for service in ("AVTransport", "RenderingControl"):
                mine = [k for k, g in guests.items()
                        if g["service"] == service]
                if not mine:
                    told.pop(service, None)
                    continue
                values = self.changes(service)
                if values != told.get(service):
                    first, told[service] = service not in told, values
                    for sid in () if first else mine:
                        self.tell(sid, values)

    # -- papers -------------------------------------------------------------------
    def card(self):
        services = "".join(
            f"<service><serviceType>{kind}</serviceType><serviceId>urn:"
            f"upnp-org:serviceId:{name}</serviceId><SCPDURL>/{name}.xml"
            f"</SCPDURL><controlURL>/control/{name}</controlURL>"
            f"<eventSubURL>/event/{name}</eventSubURL></service>"
            for name, kind in TYPES.items())
        return ('<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:'
                'device-1-0"><specVersion><major>1</major><minor>0</minor>'
                f"</specVersion><device><deviceType>{DEVICE}</deviceType>"
                "<friendlyName>PlumeTV</friendlyName><manufacturer>PlumeTV"
                "</manufacturer><modelName>PlumeTV</modelName>"
                f"<UDN>{self.udn}</UDN>"
                '<dlna:X_DLNADOC xmlns:dlna="urn:schemas-dlna-org:device-'
                '1-0">DMR-1.50</dlna:X_DLNADOC>'
                f"<serviceList>{services}</serviceList></device></root>")

    @staticmethod
    def manual(service):
        """Each action with its arguments, each argument with a type."""
        actions, types = "", {}
        for name, words in ACTIONS[service].items():
            args = "" if service == "ConnectionManager" else \
                argument("InstanceID", "in", "A_ARG_TYPE_InstanceID")
            for word in words.split():
                way, word = ("out", word[1:]) if word[0] == "<" \
                    else ("in", word)
                kind = related(word)
                types[kind] = True
                args += argument(word, way, kind)
            actions += (f"<action><name>{name}</name><argumentList>{args}"
                        "</argumentList></action>")
        if service != "ConnectionManager":
            types["A_ARG_TYPE_InstanceID"] = types["LastChange"] = True
        table = "".join(
            f'<stateVariable sendEvents="{"yes" if k in EVENTED else "no"}">'
            f"<name>{k}</name>{LIMITS.get(k, '<dataType>string</dataType>')}"
            "</stateVariable>" for k in types)
        return ('<?xml version="1.0"?><scpd xmlns="urn:schemas-upnp-org:'
                'service-1-0"><specVersion><major>1</major><minor>0</minor>'
                f"</specVersion><actionList>{actions}</actionList>"
                f"<serviceStateTable>{table}</serviceStateTable></scpd>")


def argument(name, way, kind):
    return (f"<argument><name>{name}</name><direction>{way}</direction>"
            f"<relatedStateVariable>{kind}</relatedStateVariable></argument>")


RELATED = {
    "CurrentTransportState": "TransportState", "Actions":
    "CurrentTransportActions", "CurrentTransportStatus": "TransportStatus",
    "CurrentSpeed": "TransportPlaySpeed", "Speed": "TransportPlaySpeed",
    "CurrentURI": "AVTransportURI", "NrTracks": "NumberOfTracks",
    "CurrentURIMetaData": "AVTransportURIMetaData", "Track": "CurrentTrack",
    "TrackDuration": "CurrentTrackDuration", "MediaDuration":
    "CurrentMediaDuration", "TrackMetaData": "CurrentTrackMetaData",
    "TrackURI": "CurrentTrackURI", "RelTime": "RelativeTimePosition",
    "AbsTime": "AbsoluteTimePosition", "RelCount":
    "RelativeCounterPosition", "AbsCount": "AbsoluteCounterPosition",
    "Unit": "A_ARG_TYPE_SeekMode", "Target": "A_ARG_TYPE_SeekTarget",
    "Channel": "A_ARG_TYPE_Channel", "CurrentVolume": "Volume",
    "DesiredVolume": "Volume", "CurrentMute": "Mute", "DesiredMute": "Mute",
    "CurrentPresetNameList": "PresetNameList", "PresetName":
    "A_ARG_TYPE_PresetName", "Source": "SourceProtocolInfo",
    "Sink": "SinkProtocolInfo", "ConnectionIDs": "CurrentConnectionIDs",
    "NextURI": "NextAVTransportURI", "NextURIMetaData":
    "NextAVTransportURIMetaData", "PlayMode": "CurrentPlayMode",
    "RecQualityMode": "CurrentRecordQualityMode", "PlayMedium":
    "PlaybackStorageMedium", "RecordMedium": "RecordStorageMedium",
    "WriteStatus": "RecordMediumWriteStatus", "PlayMedia":
    "PossiblePlaybackStorageMedia", "RecMedia":
    "PossibleRecordStorageMedia", "RecQualityModes":
    "PossibleRecordQualityModes"}
EVENTED = {"LastChange", "SourceProtocolInfo", "SinkProtocolInfo",
           "CurrentConnectionIDs"}


def related(name):
    return RELATED.get(name) or f"A_ARG_TYPE_{name}"


def one_of(*words):
    return ("<dataType>string</dataType><allowedValueList>" + "".join(
        f"<allowedValue>{w}</allowedValue>" for w in words)
        + "</allowedValueList>")


LIMITS = {
    "A_ARG_TYPE_InstanceID": "<dataType>ui4</dataType>",
    "NumberOfTracks": "<dataType>ui4</dataType>",
    "CurrentTrack": "<dataType>ui4</dataType>",
    "RelativeCounterPosition": "<dataType>i4</dataType>",
    "AbsoluteCounterPosition": "<dataType>i4</dataType>",
    **{f"A_ARG_TYPE_{k}": "<dataType>i4</dataType>" for k in (
        "ConnectionID", "RcsID", "AVTransportID", "PeerConnectionID")},
    "Mute": "<dataType>boolean</dataType>",
    "Volume": "<dataType>ui2</dataType><allowedValueRange><minimum>0"
              "</minimum><maximum>100</maximum><step>1</step>"
              "</allowedValueRange>",
    "TransportState": one_of(*STATES),
    "A_ARG_TYPE_SeekMode": one_of("REL_TIME", "ABS_TIME"),
    "A_ARG_TYPE_Channel": one_of("Master"),
    "A_ARG_TYPE_Direction": one_of("Input", "Output")}


def way_to(address):
    """Our own address, as that one sees it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect((address, 9))
        return s.getsockname()[0]


class Web(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = SERVER, ""
    timeout = 20
    box: Receiver

    def log_message(self, *args):
        pass

    def reply(self, code, text="", **headers):
        data = text.encode()
        self.send_response(code)
        if data:
            self.send_header("Content-Type", 'text/xml; charset="utf-8"')
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def parse_request(self):
        if not super().parse_request():
            return False
        if not is_home(self.client_address[0]):
            self.close_connection = True
            self.send_error(403)
            return False
        return True

    def do_GET(self):
        name = self.path.strip("/").removesuffix(".xml")
        if name == "device":
            return self.reply(200, self.box.card())
        if name in TYPES:
            return self.reply(200, self.box.manual(name))
        return self.reply(404)
    do_HEAD = do_GET

    def do_POST(self):
        service = self.path.removeprefix("/control/")
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        # A web page cannot send this header without our permission.
        asked = re.fullmatch(r'"?urn:[^#"]+#(\w+)"?',
                             (self.headers.get("SOAPACTION") or "").strip())
        if service not in TYPES or not asked or not 0 < size <= 1 << 18:
            self.close_connection = True
            return self.reply(400)
        try:
            tree = parse(self.rfile.read(size))
            call = next((n for n in tree.iter() if n.tag.rpartition("}")[2]
                         == asked[1]), None)
            given = {n.tag.rpartition("}")[2]: n.text or ""
                     for n in (call if call is not None else ())}
            out = self.box.order(service, asked[1], given)
        except Refused as exc:
            return self.fault(*exc.args)
        except (ValueError, ET.ParseError):
            return self.fault(402, "Invalid Args")
        name = asked[1]
        inner = "".join(f"<{k}>{html.escape(str(v))}</{k}>"
                        for k, v in out.items())
        return self.reply(200, envelope(
            f'<u:{name}Response xmlns:u="{TYPES[service]}">{inner}'
            f"</u:{name}Response>"), EXT="")

    def fault(self, number, words):
        self.reply(500, envelope(
            "<s:Fault><faultcode>s:Client</faultcode><faultstring>UPnPError"
            '</faultstring><detail><UPnPError xmlns="urn:schemas-upnp-org:'
            f'control-1-0"><errorCode>{number}</errorCode><errorDescription>'
            f"{words}</errorDescription></UPnPError></detail></s:Fault>"))

    def do_SUBSCRIBE(self):
        service = self.path.removeprefix("/event/")
        sid = self.headers.get("SID")
        if service not in TYPES:
            return self.reply(404)
        if sid:
            guest = self.box.guests.get(sid)
            if not guest:
                return self.reply(412)
            guest["until"] = time.time() + LAST
        else:
            try:
                sid = self.box.subscribe(service, self.client_address[0],
                                         self.headers.get("CALLBACK") or "")
            except (Refused, ValueError):
                return self.reply(412)
        return self.reply(200, SID=sid, TIMEOUT=f"Second-{LAST}")

    def do_UNSUBSCRIBE(self):
        found = self.box.guests.pop(self.headers.get("SID"), None)
        return self.reply(200 if found else 412)


def envelope(body):
    return ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.'
            'xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.'
            f'xmlsoap.org/soap/encoding/"><s:Body>{body}</s:Body>'
            "</s:Envelope>")
