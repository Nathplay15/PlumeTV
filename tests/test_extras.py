"""Updates of the system, report, Spotify, Moonlight, Home Assistant,
voice, ideas and the search everywhere, on the pretend network."""
import base64
import hashlib
import http.client
import json
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import fakenet  # noqa: E402
from demo_server import demo_core  # noqa: E402
from system import (dlna, homeassistant, ideas, moonlight, player,  # noqa: E402
                    provision, report, retro, server, spotify, voice)


def setUpModule():
    player.RUNTIME = tempfile.mkdtemp(prefix="plumetv-run-")


def wait_for(test, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        if test():
            return True
        time.sleep(.02)
    return False


def titles(screen, style=None):
    return [i["title"] for r in screen["rows"] for i in r["items"]
            if style in (None, r["style"])]


class ProvisionTest(unittest.TestCase):
    def test_lists(self):
        light, full = provision.packages(True), provision.packages(False)
        self.assertIn("vlc-bin", light)
        self.assertNotIn("chromium", light)
        self.assertIn("chromium", full)
        self.assertIn("mpv", light)
        for _, source, place in provision.places():
            self.assertTrue(source.is_file(), source)
            self.assertTrue(place.startswith("/"))

    def test_files_are_copied_once(self):
        root = tempfile.mkdtemp()
        places = [p for _, _, p in provision.places()]
        self.assertEqual(provision.install_files(root), places)
        self.assertEqual(provision.install_files(root), [])
        ctl = Path(root) / "usr/local/bin/plumetvctl"
        self.assertEqual(ctl.stat().st_mode & 0o777, 0o755)
        ctl.write_text("old")
        self.assertEqual(provision.install_files(root),
                         ["/usr/local/bin/plumetvctl"])

    def test_key_of_the_updates(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "places").write_text("")
        (folder / "packages").write_text("mpv\n")
        self.assertEqual(provision.places(folder), [])
        before = provision.wanted(True, folder)
        (folder / provision.KEY).write_text("key")
        self.assertNotEqual(provision.wanted(True, folder), before)
        root = tempfile.mkdtemp()
        provision.install_files(root, folder)
        self.assertEqual((Path(root) / "etc/plumetv/update-pubkey.pem")
                         .read_text(), "key")

    def test_only_missing_packages(self):
        def dpkg(cmd, **kw):
            return subprocess.CompletedProcess(
                cmd, 1, "mpv installed\nlabwc config-files\n", "")
        self.assertEqual(provision.missing(
            ["mpv", "labwc", "foot"], dpkg), ["labwc", "foot"])

    def test_in_the_background(self):
        core = demo_core("pi3")
        root, asked = tempfile.mkdtemp(), []
        answers = [(False, "no network"), (True, "")]

        def bring(store, light):
            asked.append(light)
            ok, message = answers.pop(0)
            return ok, message, provision.install_files(root)
        with mock.patch.object(provision, "bring", bring), \
                mock.patch("time.sleep"), mock.patch("builtins.print"):
            core.provision()
            self.assertEqual(asked, [True, True])
            self.assertEqual(core.provision_note(), "up to date")
            core.provision()  # nothing left to do
        self.assertEqual(len(asked), 2)


class ReportTest(unittest.TestCase):
    def test_nothing_private(self):
        text = report.redact(
            "GET http://me:pw@nas.local/x?api_key=abc password=\"hello you\" "
            "token: abcd1234 aa:bb:cc:dd:ee:ff 192.168.1.20 me@mail.com "
            "fe80::1ff:fe23:4567:890a Livebox-1234 kept 127.0.0.1 "
            "psk=ABCDEF", ["Livebox-1234"])
        for bad in ("nas.local", "abc", "hello", "you\"", "aa:bb", "192.168",
                    "mail.com", "fe80", "Livebox", "ABCDEF"):
            self.assertNotIn(bad, text)
        self.assertIn("kept 127.0.0.1", text)

    def test_times_stay_readable(self):
        line = "[   12.345678] plumetv[412]: 12:34:56 player: vlc works"
        self.assertEqual(report.redact(line), line)

    def test_read_from_the_phone(self):
        core = demo_core("pi3")
        core.state.set_secret("plex", {"base": "https://x.test", "token":
                                       "very-secret-token"})
        core.screen("home")
        srv = server.make_server(core, ("127.0.0.1", 0),
                                 server.RemoteHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def get(path):
            c = http.client.HTTPConnection(*srv.server_address)
            c.request("GET", path)
            reply = c.getresponse()
            out = reply.status, reply.read().decode()
            c.close()
            return out
        self.assertEqual(get("/report/")[0], 404)  # none made yet
        text = core.report.make()
        for bad in ("very-secret-token", "Maison", "jelly.test", "tv.test"):
            self.assertNotIn(bad, text)
        self.assertIn("page home", text)
        core.state.settings["remoteServer"] = False
        status, page = get(f"/report/{core.report.token}")
        self.assertEqual(status, 200)
        self.assertIn("PlumeTV", page)
        self.assertEqual(get("/report/wrong")[0], 404)
        core.report.at -= report.LIFE + 1
        self.assertEqual(get(f"/report/{core.report.token}")[0], 404)

    def test_screen(self):
        core = demo_core("pi3")
        core.screen("report")
        self.assertTrue(wait_for(lambda: core.report.text and
                                 "report" not in core.jobs))
        shown = core.screen("report")
        self.assertIn(core.report.token, shown["hero"]["image"])


class Player(threading.Thread):
    """Soloist, as its documentation describes its WebSocket."""

    def __init__(self):
        super().__init__(daemon=True)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.heard, self.conn = [], None
        self.start()

    def run(self):
        self.conn, _ = self.server.accept()
        file = self.conn.makefile("rb")
        key = ""
        while (line := file.readline().strip()):
            if line.lower().startswith(b"sec-websocket-key:"):
                key = line.split(b":", 1)[1].strip()
        accept = base64.b64encode(hashlib.sha1(
            key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()).decode()
        self.conn.sendall(
            b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
            b"Connection: Upgrade\r\nSec-WebSocket-Accept: "
            + accept.encode() + b"\r\n\r\n")
        while len(head := file.read(2)) == 2:
            size = head[1] & 127
            if size == 126:
                size = struct.unpack(">H", file.read(2))[0]
            mask = file.read(4)
            data = bytes(b ^ mask[n % 4] for n, b in
                         enumerate(file.read(size)))
            self.heard.append((head[0] & 15, data))

    def say(self, message, parts=1):
        data = json.dumps(message).encode()
        step = len(data) // parts + 1
        pieces = [data[n:n + step] for n in range(0, len(data), step)]
        for n, piece in enumerate(pieces):
            first = (0x80 if n == len(pieces) - 1 else 0) | (1 if not n else 0)
            size = bytes([len(piece)]) if len(piece) < 126 else \
                b"\x7e" + struct.pack(">H", len(piece))
            self.conn.sendall(bytes([first]) + size + piece)


SONG = {"uri": "spotify:track:1", "decorations": {
    "identity": {"name": "Clair de lune"},
    "creators": [{"entity": {"decorations": {"identity": {
        "name": "Debussy"}}}}],
    "visual_identity": {"cover": [{"url": "https://img.test/c.jpg",
                                   "size": "large"}]}}}


class SpotifyTest(unittest.TestCase):
    def setUp(self):
        self.core = demo_core("pi3")
        self.me = self.core.spotify

    def test_conversation(self):
        player = Player()
        self.core.state.data["spotify"] = True
        self.addCleanup(self.core.state.data.pop, "spotify")
        link = spotify.Link
        with mock.patch.object(spotify, "Link",
                               lambda: link(player.port)):
            self.me.begin()
            self.assertTrue(wait_for(lambda: player.conn and self.me.link))
            player.conn.sendall(b"\x89\x02hi")  # ping
            player.say({"type": "playback_state", "status": "playing",
                        "is_active": True, "item": SONG, "filler": "x" * 900},
                       parts=3)
            self.assertTrue(wait_for(lambda: self.me.playing))
            self.assertEqual(self.me.song["artist"], "Debussy")
            player.say({"type": "volume_changed", "volume": 33})
            self.assertTrue(wait_for(
                lambda: self.core.state.settings["volume"] == 33))
            self.core.action("volume", {"delta": 7})
            self.me.toggle()
            self.assertTrue(wait_for(lambda: len(player.heard) >= 3))
        self.assertEqual(player.heard[0], (10, b"hi"))
        sent = [json.loads(d) for _, d in player.heard[1:]]
        self.assertEqual([(m["command"], m.get("volume")) for m in sent],
                         [("set_volume", 40), ("pause", None)])
        home = self.core.screen("home")
        self.assertIn("Clair de lune", titles(home))
        player.conn.shutdown(socket.SHUT_RDWR)
        self.assertTrue(wait_for(lambda: not self.me.active))

    def test_one_sound_at_a_time(self):
        self.me.send = lambda *a, **k: self.sent.append(a[0]) or True
        self.sent = []
        self.me.hear({"type": "playback_state", "status": "playing",
                      "is_active": True, "item": SONG})
        channel = self.core.channels[0]["id"]
        self.core.action("channel", {"id": channel})
        self.assertEqual(self.sent, ["pause"])
        self.assertFalse(self.me.playing)
        # An echo of before the pause does not stop the film...
        self.me.hear({"type": "playback_changed", "status": "playing"})
        self.assertTrue(self.core.running)
        # ... somebody who chooses the TV on a phone does.
        self.me.held = 0
        self.me.hear({"type": "playback_changed", "status": "playing"})
        self.assertFalse(self.core.running)

    def test_key(self):
        for bad in ("", "short", "é" * 20):
            with self.assertRaises(ValueError):
                self.me.switch_on(bad)
        self.me.program.parent.mkdir(parents=True, exist_ok=True)
        self.me.program.write_bytes(b"\x7fELF")
        seen = []

        def as_user(cmd, **kw):
            seen.append((cmd[1], kw.get("stdin")))
            return True, ""
        with mock.patch.object(spotify.device, "as_user", as_user), \
                mock.patch.object(self.me, "begin"):
            self.me.switch_on(" abcd efgh ijkl ")
        self.assertEqual(seen, [("setup-api-key", "abcdefghijkl\n")])
        self.assertTrue(self.me.on)

    def test_not_for_the_first_pi_zero(self):
        core = demo_core("zero")
        self.assertFalse(core.spotify.possible)
        page = core.screen("app/spotify-connect")
        self.assertNotIn("qr", page["hero"]["image"])


CONF = (r"""[General]
width=1280
[hosts]
1\hostname=SALON
1\localaddress=192.168.1.20
1\manualaddress=
1\srvcert="@ByteArray(-----BEGIN CERTIFICATE-----\nMII\n)"
2\hostname=BUREAU
2\localaddress=192.168.1.21
2\srvcert=@ByteArray()
size=2
""")


class MoonlightTest(unittest.TestCase):
    def test_reads_moonlight(self):
        self.assertTrue(moonlight.paired(CONF, "192.168.1.20"))
        self.assertFalse(moonlight.paired(CONF, "192.168.1.21"))
        self.assertFalse(moonlight.paired("", "192.168.1.20"))
        found = moonlight.parse_browse(
            "+;eth0;IPv4;SALON;_nvstream._tcp;local\n"
            "=;eth0;IPv4;PC\\032du\\032salon;_nvstream._tcp;local;pc.local;"
            "192.168.1.20;47989;\n"
            "=;eth0;IPv6;x;_nvstream._tcp;local;pc.local;fe80::1;47989;\n",
            "_nvstream._tcp")
        self.assertEqual(found, {"192.168.1.20": "PC du salon"})

    def test_from_the_pc_to_the_game(self):
        core = demo_core("pi3")
        core.which = lambda name: "/usr/bin/" + name
        me = core.moonlight
        me.look = lambda: me.found.update({"192.168.1.20": "Salon"})
        core.screen("app/moonlight")
        self.assertTrue(wait_for(lambda: me.found and not core.jobs))
        self.assertIn("Salon", titles(core.screen("app/moonlight")))
        answers = [(False, "not paired"), (True, "Desktop\nHades II\n")]
        with mock.patch.object(moonlight.device, "as_user",
                               lambda cmd, **kw: answers.pop(0)):
            path = "app/moonlight/pc/192.168.1.20"
            core.screen(path)
            self.assertTrue(wait_for(lambda: len(answers) == 1
                                     and not core.jobs))
            self.assertIn("moonlight_pair", json.dumps(core.screen(path)))
            me.ask_games("192.168.1.20")
        self.assertIn("Hades II", titles(core.screen(path)))
        out = core.action("moonlight_play", {"host": "192.168.1.20",
                                             "game": "Hades II"})
        self.assertFalse(out.get("error"))
        launched = core.launched[-1]
        self.assertEqual(launched["kind"], "game")
        self.assertEqual(launched["argv"][:4], [
            "moonlight-qt", "stream", "192.168.1.20", "Hades II"])
        for bad in ({"host": "1.2.3.4", "game": "Desktop"},
                    {"host": "192.168.1.20", "game": "--evil"}):
            self.assertTrue(core.action("moonlight_play", bad)["error"])
        self.assertTrue(core.action("moonlight_add",
                                    {"value": "--help"})["error"])

    def test_the_source_is_signed(self):
        text = (HERE.parent / "system/files/moonlight.sources").read_text()
        self.assertIn("URIs: https://", text)
        self.assertIn("BEGIN PGP PUBLIC KEY BLOCK", text)
        for line in text.split("Signed-By:\n")[1].splitlines():
            self.assertTrue(line.startswith(" "))


class HomeAssistantTest(unittest.TestCase):
    def setUp(self):
        self.core = demo_core("pi3")
        fakenet.PRESSED.clear()
        self.core.drafts["homeassistant"] = {"server": "ha.test",
                                             "token": "tok"}
        out = self.core.action("ha_login", {})
        self.assertFalse(out.get("error"), out)

    def test_lights(self):
        self.assertEqual(self.core.state.secrets["homeassistant"]["base"],
                         "http://ha.test:8123")
        page = self.core.screen("app/home-assistant")
        self.assertIn("Salon", titles(page))
        self.assertNotIn("Pluie", titles(page))
        self.core.action("ha_press", {"entity": "light.salon"})
        self.assertEqual(fakenet.PRESSED, ["light.salon"])
        with self.assertRaises((KeyError, ValueError)):
            homeassistant.client(self.core).press("lock.door")

    def test_scene_with_a_film(self):
        core = self.core
        for moment, scene in (("play", "scene.cinema"),
                              ("stop", "scene.fin")):
            core.action("ha_moment", {"moment": moment, "entity": scene})
        self.assertTrue(core.action("ha_moment", {
            "moment": "play", "entity": "lock.door"})["error"])
        now = time.time()
        core.action("channel", {"id": core.channels[0]["id"]})
        core.watch_film(now)  # the news do not dim the room
        self.assertEqual(fakenet.PRESSED, [])
        core.running = {"kind": "player", "token": 1, "entry": {}}
        core.watch_film(now)
        core.watch_film(now)
        self.assertTrue(wait_for(lambda: fakenet.PRESSED == ["scene.cinema"]
                                 and not core.jobs))
        core.running = None
        core.watch_film(now)
        core.running = {"kind": "player", "token": 2, "entry": {}}
        core.watch_film(now + 6)  # the next episode
        core.running = None
        core.watch_film(now + 20)
        core.watch_film(now + 40)
        self.assertTrue(wait_for(lambda: len(fakenet.PRESSED) == 2))
        self.assertEqual(fakenet.PRESSED[1], "scene.fin")

    def test_the_doorbell(self):
        core = self.core
        core.state.data["cameras"] = [{"name": "Entrée",
                                       "url": "rtsp://cam.test/1"}]
        srv = server.make_server(core, ("127.0.0.1", 0),
                                 server.RemoteHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def post(**data):
            c = http.client.HTTPConnection(*srv.server_address)
            c.request("POST", "/api/notify", json.dumps(data),
                      {"Content-Type": "application/json"})
            status = c.getresponse().status
            c.close()
            return status
        self.assertEqual(post(key="", message="x"), 403)
        key = core.notify_key()
        self.assertEqual(post(key="wrong", message="x"), 403)
        self.assertEqual(post(key=key, message="On sonne",
                              camera="entrée"), 200)
        self.assertIn("rtsp://cam.test/1", core.launched[-1]["argv"])
        self.assertEqual(core.events[-1]["text"], "On sonne")
        # An address is not accepted, only a camera of the box.
        count = len(core.launched)
        post(key=key, message="x", camera="rtsp://evil.test/")
        self.assertEqual(len(core.launched), count)


class DlnaTest(unittest.TestCase):
    def setUp(self):
        self.core = demo_core()
        self.core.emit = lambda *a, **kw: None
        self.box = self.core.dlna = dlna.Receiver(self.core, 0)
        for name in ("listen", "announce"):
            patch = mock.patch.object(self.box, name, lambda *a: None)
            patch.start()
            self.addCleanup(patch.stop)
        home = mock.patch.object(dlna, "is_home", lambda a: self.home)
        home.start()
        self.addCleanup(home.stop)
        self.home = True
        self.sent, self.now = [], {"position": 5, "duration": 3700,
                                   "paused": False}
        self.token = 0

        def session(message, *a):
            self.sent.append(message)
            self.token += message["cmd"] == "launch"
            return {"ok": True, "token": self.token}
        self.core.session = session
        test = self

        class Player:
            def look(self):
                return dict(test.now) if test.now else None

            def pause(self):
                test.now["paused"] = not test.now["paused"]

            def seek(self, seconds):
                test.now["position"] = seconds
        self.box.player = lambda info: Player()
        self.box.start()
        self.addCleanup(self.box.stop)

    def ask(self, method, path, body="", **headers):
        link = http.client.HTTPConnection("127.0.0.1", self.box.port,
                                          timeout=5)
        link.request(method, path, body.encode(), {k.replace("_", "-"): v for k, v
                                          in headers.items()})
        answer = link.getresponse()
        text = answer.read().decode()
        link.close()
        return answer.status, text, answer.headers

    def order(self, service, name, **given):
        inner = "".join(f"<{k}>{dlna.html.escape(str(v))}</{k}>" for k, v in
                        {"InstanceID": 0, **given}.items())
        status, text, _ = self.ask("POST", f"/control/{service}", (
            '<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.'
            f'xmlsoap.org/soap/envelope/"><s:Body><u:{name} xmlns:u="'
            f'{dlna.TYPES[service]}">{inner}</u:{name}></s:Body>'
            "</s:Envelope>"), SOAPACTION=f'"{dlna.TYPES[service]}#{name}"')
        nodes = {n.tag.rpartition("}")[2]: n.text or ""
                 for n in dlna.ET.fromstring(text).iter()}
        return int(nodes["errorCode"]) if status == 500 else nodes

    def send(self, link, title="", kind="object.item.videoItem"):
        meta = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-'
                'Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:'
                'upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item>'
                f"<dc:title>{dlna.html.escape(title)}</dc:title>"
                f"<upnp:class>{kind}"
                "</upnp:class></item></DIDL-Lite>") if title else ""
        return self.order("AVTransport", "SetAVTransportURI",
                          CurrentURI=link, CurrentURIMetaData=meta)

    def state(self):
        return self.order("AVTransport", "GetTransportInfo")[
            "CurrentTransportState"]

    def test_film_of_a_phone(self):
        self.assertEqual(self.state(), "NO_MEDIA_PRESENT")
        self.send("http://192.168.1.20:8080/a b&c.mkv", "Été & hiver")
        self.assertEqual(self.sent, [])         # not before "play"
        self.order("AVTransport", "Play", Speed=1)
        launch = self.sent[-1]
        self.assertEqual(launch["kind"], "player")
        self.assertEqual(launch["argv"][-1],
                         "http://192.168.1.20:8080/a b&c.mkv")
        self.assertEqual(self.core.running["title"], "Été & hiver")
        self.assertEqual(self.state(), "PLAYING")
        where = self.order("AVTransport", "GetPositionInfo")
        self.assertEqual((where["RelTime"], where["TrackDuration"]),
                         ("0:00:05", "1:01:40"))
        self.order("AVTransport", "Pause")
        self.assertTrue(self.now["paused"])
        self.order("AVTransport", "Pause")      # twice is still paused
        self.assertTrue(self.now["paused"])
        self.order("AVTransport", "Play", Speed=1)
        self.assertFalse(self.now["paused"])
        self.assertEqual([m["cmd"] for m in self.sent].count("launch"), 1)
        self.order("AVTransport", "Seek", Unit="REL_TIME",
                   Target="0:10:02.500")
        self.assertEqual(self.now["position"], 602)
        self.assertEqual(self.order("AVTransport", "Seek", Unit="REL_TIME",
                                    Target="soon"), 711)
        self.order("AVTransport", "Stop")
        self.assertIsNone(self.core.running)
        self.assertEqual(self.state(), "STOPPED")

    def test_music_and_the_next_song(self):
        self.send("http://192.168.1.20/1", "Un",
                  "object.item.audioItem.musicTrack")
        self.order("AVTransport", "Play", Speed=1)
        self.assertEqual(self.core.now_playing["title"], "Un")
        self.send("http://192.168.1.20/2.mp3")
        self.assertEqual(self.core.now_playing["title"], "2.mp3")

    def test_what_is_refused(self):
        for link in ("file:///etc/shadow", "http://127.0.0.1:8080/api",
                     "http://localhost/x", "http://[::1]/x", "/etc/passwd"):
            self.assertEqual(self.send(link), 716, link)
        self.assertEqual(self.send("http://192.168.1.2/a.jpg"), 714)
        self.assertEqual(self.order("AVTransport", "Play", Speed=1), 701)
        self.assertEqual(self.order("AVTransport", "Record"), 401)
        soap = f'"{dlna.TYPES["AVTransport"]}#Stop"'
        self.assertEqual(self.ask("POST", "/control/AVTransport", "<a/>")[0],
                         400)                   # a web page cannot say more
        self.assertIn("402", self.ask(
            "POST", "/control/AVTransport", '<!DOCTYPE a [<!ENTITY b "c">]>'
            "<a>&b;</a>", SOAPACTION=soap)[1])
        self.home = False
        self.assertEqual(self.ask("GET", "/device.xml")[0], 403)
        self.assertEqual(self.sent, [])

    def test_a_child_has_no_time_left(self):
        self.send("http://192.168.1.20/a.mkv")
        with mock.patch.object(type(self.core.state), "time_over", "limit"):
            self.assertEqual(self.order("AVTransport", "Play", Speed=1), 704)
        self.assertEqual(self.sent, [])

    def test_volume(self):
        with mock.patch("system.device.set_volume") as sound:
            self.order("RenderingControl", "SetVolume", Channel="Master",
                       DesiredVolume=23)
            sound.assert_called_with(23, False)
            self.order("RenderingControl", "SetMute", Channel="Master",
                       DesiredMute="1")
            sound.assert_called_with(23, True)
        self.assertEqual(self.order("RenderingControl", "GetVolume",
                                    Channel="Master")["CurrentVolume"], "23")
        self.assertEqual(self.order("RenderingControl", "SetVolume",
                                    Channel="Master", DesiredVolume="x"), 402)

    def test_papers(self):
        status, text, _ = self.ask("GET", "/device.xml")
        self.assertEqual(status, 200)
        self.assertIn(self.box.udn, text)
        for name, actions in dlna.ACTIONS.items():
            self.assertIn(f"/{name}.xml", text)
            tree = dlna.ET.fromstring(self.ask("GET", f"/{name}.xml")[1])
            space = "{urn:schemas-upnp-org:service-1-0}"
            known = {n.findtext(space + "name") for n in tree.iter(
                space + "stateVariable")}
            self.assertEqual({n.text for n in tree.iter(
                space + "relatedStateVariable")} - known, set())
            for action in actions:
                self.assertTrue(hasattr(self.box, "on_" + action), action)

    def test_search_on_the_network(self):
        hello = ('M-SEARCH * HTTP/1.1\r\nMAN: "ssdp:discover"\r\n'
                 "ST: %s\r\n\r\n")
        self.assertEqual(len(self.box.answers(hello % "ssdp:all", "h")), 6)
        one, = self.box.answers(hello % dlna.DEVICE, "192.168.1.9")
        self.assertIn(b"LOCATION: http://192.168.1.9:", one)
        self.assertEqual(self.box.answers(hello % "urn:x:printer", "h"), [])

    def test_the_phone_is_told(self):
        heard, ear = [], socket.create_server(("127.0.0.1", 0))
        self.addCleanup(ear.close)

        def listen():
            while True:
                try:
                    link, _ = ear.accept()
                except OSError:
                    return
                with link:
                    heard.append(link.recv(1 << 16).decode())
                    link.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
        threading.Thread(target=listen, daemon=True).start()
        here = f"<http://127.0.0.1:{ear.getsockname()[1]}/e>"
        other = self.ask("SUBSCRIBE", "/event/AVTransport", NT="upnp:event",
                         CALLBACK="<http://192.168.1.77/e>")
        self.assertEqual(other[0], 412)         # messages to somebody else
        status, _, headers = self.ask("SUBSCRIBE", "/event/AVTransport",
                                      NT="upnp:event", CALLBACK=here)
        self.assertEqual(status, 200)
        self.assertTrue(wait_for(lambda: "NO_MEDIA_PRESENT" in
                                 "".join(heard)))
        time.sleep(1.1)
        self.send("http://192.168.1.20/a.mkv")
        self.order("AVTransport", "Play", Speed=1)
        self.assertTrue(wait_for(lambda: "&quot;PLAYING" in "".join(heard)
                                 or "PLAYING" in "".join(heard[1:])))
        self.assertEqual(self.ask("UNSUBSCRIBE", "/event/AVTransport",
                                  SID=headers["SID"])[0], 200)
        self.assertEqual(self.box.guests, {})


class VoiceTest(unittest.TestCase):
    def test_understand(self):
        for said, meant in {
                "Ouvre Netflix.": ("open", "Netflix"),
                "lance l'application": ("open", "application"),
                "mets TF1": ("open", "TF1"),
                "Mets la pause": ("pause", ""),
                "pause": ("pause", ""), "Monte le son !": ("louder", ""),
                "cherche les évadés": ("search", "évadés"),
                "search for the matrix": ("search", "matrix"),
                "éteins la télé": ("sleep", ""),
                "Star Wars": ("say", "Star Wars"),
                "schalte das erste": ("open", "erste"),
                "play": ("play", ""), "Accueil": ("home", "")}.items():
            self.assertEqual(voice.understand(said), meant, said)

    def test_obey(self):
        core = demo_core("pi5")
        self.assertEqual(core.hear("ouvre la radio"), "open")
        self.assertEqual(core.events[-1]["path"], "app/radio")
        core.hear("mets canal nature")
        self.assertEqual(core.running["id"], "iptv")
        before = core.state.settings["volume"]
        core.hear("plus fort")
        self.assertEqual(core.state.settings["volume"], min(100, before + 10))
        self.assertEqual(core.hear("le voyage de Chihiro"), "search")
        self.assertFalse(core.running)
        self.assertEqual(core.events[-1]["path"], "search?q="
                         + urllib.parse.quote("le voyage de Chihiro"))

    def test_child(self):
        core = demo_core("pi5")
        core.state.profile["kids"] = True
        out = core.from_afar("open", {"id": "netflix-web"})
        self.assertTrue(out["error"])


class IdeasTest(unittest.TestCase):
    def test_home(self):
        core = demo_core("pi3")
        self.assertNotIn("banner", [r["style"] for r in
                                    core.screen("home")["rows"]])
        self.assertTrue(core.ideas.stale())
        core.ideas.refresh()
        self.assertFalse(core.ideas.stale())
        home = core.screen("home")
        big = next(r for r in home["rows"] if r["style"] == "banner")
        self.assertIn("Les secrets du Pacifique", titles(home, "banner"))
        ids = [i["id"] for i in big["items"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn("/Backdrop/", big["items"][0]["image"])
        # The applications are under the finger.
        self.assertEqual(home["focus"], "iptv")
        again = ideas.Ideas(core)  # kept on the card
        self.assertEqual(len(again.rows()[0]), len(ids))
        core.action("toggle", {"key": "homeIdeas"})
        self.assertEqual(core.ideas.rows(), ([], []))
        self.assertFalse(core.ideas.stale())

    def test_arte_plays(self):
        core = demo_core("pi3")
        core.ideas.refresh()
        film = next(i for i in core.ideas.rows()[0]
                    if i["id"].startswith("arte:"))
        out = core.action("play", film["open"]["args"])
        self.assertFalse(out.get("error"), out)
        self.assertIn("https://arte-cmafhls.test/a/master.m3u8",
                      core.launched[-1]["argv"])
        # The address is asked again later: the page is what is kept.
        self.assertIn("www.arte.tv", core.running["entry"]["url"])

    def test_a_failing_service_keeps_its_row(self):
        core = demo_core("pi3")
        core.ideas.refresh()
        with mock.patch.object(ideas, "arte", side_effect=OSError("429")), \
                mock.patch("builtins.print"):
            core.ideas.refresh()
        self.assertTrue(core.ideas.kept[core.ideas.mine]["arte"])

    def test_search_inside_netflix(self):
        core = demo_core("pi5")
        core.action("open", {"id": "netflix-web"})  # the remote, once
        self.assertEqual(core.action("open", {"id": "netflix-web"})["goto"],
                         "app/netflix-web")
        core.action("open", {"id": "netflix-web", "search": "l'été & moi"})
        self.assertIn("l%27%C3%A9t%C3%A9%20%26%20moi",
                      " ".join(core.launched[-1]["argv"]))

    def test_search_everywhere(self):
        core = demo_core("pi3")
        first = core.screen("search?q=océans")
        self.assertTrue(first["more"])
        self.assertIn("Océans secrets", titles(first))  # of the guide
        self.assertNotIn("YouTube", [r["title"] for r in first["rows"]])
        last = {}

        def done():
            last.update(core.screen("search?q=océans"))
            return not last.get("more") or last.pop("more")and False
        self.assertTrue(wait_for(done))
        names = [r["title"] for r in last["rows"]]
        for name in ("Jellyfin", "YouTube", "Arte"):
            self.assertIn(name, names)


class RetroTest(unittest.TestCase):
    def test_game(self):
        core = demo_core("pi3")
        core.which = lambda name: "/usr/bin/" + name
        folder = core.state.dir / "media/roms/SNES"
        folder.mkdir(parents=True)
        rom = folder / "Zelda & Link (Europe) (Rev 1).sfc"
        rom.write_bytes(b"x")
        (folder / "disc.cue").write_bytes(b"x")  # too heavy for a Pi 3
        page = core.screen("app/retrogaming")
        self.assertEqual(titles(page), ["Zelda & Link"])
        self.assertIn("Zelda%20_%20Link%20%28Europe%29",
                      page["rows"][0]["items"][0]["image"]
                      if page["rows"][0]["items"] else
                      page["rows"][1]["items"][0]["image"])
        so = Path("/usr/lib/arm-linux-gnueabihf/libretro/x.so")
        with mock.patch("system.extras.Path.glob", lambda *a: iter([so])):
            core.action("rom", {"path": str(rom), "engine":
                                "bsnes_mercury_performance"})
            self.assertTrue(core.action("rom", {
                "path": str(rom), "engine": "../evil"})["error"])
        self.assertIn("--appendconfig", core.launched[-1]["argv"])
        core._cache.clear()
        self.assertEqual(core.screen("app/retrogaming")["rows"][0]["items"][0]
                         ["title"], "Zelda & Link")
        self.assertIn('savestate_auto_load = "true"', (
            core.run_dir / "retroarch.cfg").read_text())

    def test_packages(self):
        self.assertIn("libretro-beetle-psx", retro.packages("pi4"))
        self.assertNotIn("libretro-beetle-psx", retro.packages("pi3"))
        self.assertIn("libretro-bsnes-mercury-performance",
                      retro.packages("pi3"))


class SpeedTest(unittest.TestCase):
    def test_first_picture(self):
        core = demo_core("pi3")
        core.running = {"token": 5, "entry": {"app": "iptv",
                                              "engine": "vlc"}}
        core.session_event({"token": 5, "picture": 2.5})
        core.session_event({"token": 4, "picture": 9})
        self.assertEqual(core.marks[
            "film until its first picture (iptv vlc)"], (2.5, 2.5, 2.5, 1))
        self.assertTrue(core.running)


if __name__ == "__main__":
    unittest.main()
