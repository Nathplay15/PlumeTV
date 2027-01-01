"""Core tests: every screen of every model, updates, store, players,
sessions, phone remote and inputs. No network, no hardware."""
import contextlib
import importlib.util
import hashlib
import http.client
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from demo_server import demo_core  # noqa: E402
from system import (content, device, kodi, live, ota, panel, shells,  # noqa: E402
                    player, server, state, tube, vlc)
from system import store as store_mod  # noqa: E402
from system.session import Agent  # noqa: E402

MODELS = ("zero", "zero2", "pi3", "pi4", "pi5")


def wait_for(test, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        if test():
            return True
        time.sleep(.02)
    return False


class Reply(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


def make_bundle(version, extra=()):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        files = {f"{c}/file.txt": f"{c} {version}" for c in ota.COMPONENTS}
        files["VERSION"] = version
        for name, text in [*files.items(), *extra]:
            info = tarfile.TarInfo(name)
            info.size = len(text)
            tar.addfile(info, io.BytesIO(text.encode()))
    return buf.getvalue()


class ScreensTest(unittest.TestCase):
    """Follow every link of the interface, like a very patient user."""

    def crawl(self, core, start="home", limit=400):
        todo, seen, actions = [start, "live", "search?q=art", "store",
                               "settings"], set(), set()
        while todo and len(seen) < limit:
            path = todo.pop(0)
            if path in seen:
                continue
            seen.add(path)
            page = core.screen(path)
            self.assertIn("rows", page, path)
            self.assertNotIn("error", page, path)
            items = [i for r in page["rows"] for i in r["items"]]
            self.assertTrue(items or page.get("text") or page.get("empty")
                            or page.get("hero")
                            or page["layout"] != "rows", f"{path} is empty")
            if path != start:
                self.assertTrue(page["title"] or page.get("hero")
                                or page["layout"] in ("search", "slideshow"),
                                path)
            for item in items:
                for entry in [item, *(item.get("menu") or [])]:
                    self.assertTrue(entry.get("title"), f"{path}: {entry}")
                    do = entry.get("open") or {}
                    if do.get("screen"):
                        # One detail page per kind is enough.
                        todo.append(do["screen"])
                    if do.get("action"):
                        actions.add(do["action"])
        return seen, actions

    def test_no_dead_end(self):
        for model in ("zero", "pi5"):
            with self.subTest(model=model):
                core = demo_core(model)
                seen, actions = self.crawl(core)
                self.assertGreater(len(seen), 60)
                for name in actions:
                    self.assertTrue(hasattr(core, f"do_{name}"), name)

    def test_first_start_reaches_home(self):
        core = demo_core("zero", new=True)
        self.assertFalse(core.boot()["onboarded"])
        seen, _ = self.crawl(core, "welcome", 12)
        self.assertIn("welcome", seen)

    def test_store_only_lists_what_runs(self):
        for model in MODELS:
            core = demo_core(model)
            for app in core.store.available():
                self.assertIn(model, app["models"])
            if model in state.LIGHT:
                self.assertFalse([a for a in core.store.available()
                                  if a["type"] == "web"])

    def test_error_answers_are_messages(self):
        core = demo_core("pi5")
        out = core.action("no-such-action", {})
        self.assertTrue(out["error"])
        self.assertTrue(out["toast"])

    def test_every_text_exists(self):
        import re
        english = json.loads((HERE.parent / "shell/i18n/en.json").read_text())
        used = set()
        for path in (HERE.parent / "system").glob("*.py"):
            used |= set(re.findall(r'(?:\bt|\.t)\("([a-z0-9_]+)"',
                                   path.read_text("utf-8")))
        self.assertGreater(len(used), 100)
        self.assertEqual(sorted(used - set(english)), [])

    def test_app_first_pages(self):
        """Each app opens on something to do, not on an empty page."""
        c = demo_core("pi3")
        titles = lambda path: [r["title"] for r in c.screen(path)["rows"]]  # noqa: E731,E501
        self.assertEqual(len(c.screen("app/youtube-lite")["rows"][-1][
            "items"]), 8)
        c.youtube_search = lambda text, remember=True: []
        page = c.screen("app/radio")
        first = page["rows"][1]["items"][0]
        keep = first["menu"][0]["open"]
        self.assertFalse(c.action(keep["action"], keep["args"]).get("error"))
        c.state.push_played({k: v for k, v in first["open"]["args"].items()})
        self.assertEqual(titles("app/radio")[1:3], [
            c.state.t("my_radios"), c.state.t("listened")])
        c.action(keep["action"], keep["args"])
        self.assertNotIn(c.state.t("my_radios"), titles("app/radio"))
        self.assertIn(c.state.t("popular_podcasts"), titles("app/music"))
        page = c.screen("app/photos")
        self.assertTrue(page["subtitle"])
        self.assertEqual(page["rows"][0]["items"][-1]["id"], "network")

    def test_drm_shells(self):
        """Netflix/Prime/Disney+/Crunchyroll: native shell on Pi 4/5,
        playback in the service web player, never on small boards."""
        core = demo_core("pi5")
        for app_id, entries in shells.SHELLS.items():
            app = core.store.catalog[app_id]
            self.assertEqual(app["models"], ["pi4", "pi5"], app_id)
            self.assertIn(app_id, content.APPS)
            page = core.screen(f"app/{app_id}")
            items = page["rows"][0]["items"]
            self.assertEqual(len(items), len(entries), app_id)
            for n, item in enumerate(items):
                args = item["open"]["args"]
                self.assertEqual(args, {"id": app_id, "shortcut": n})
                self.assertTrue(shells.shortcut_url(app_id, n)
                                .startswith("https://"))
            self.assertIn("Widevine", page["hero"]["text"])
        self.assertIsNone(shells.shortcut_url("netflix-web", 99))
        self.assertIsNone(shells.shortcut_url("netflix-web", "x"))
        for model in ("zero", "zero2", "pi3"):
            small = demo_core(model)
            for app_id in shells.SHELLS:
                self.assertNotIn(app_id,
                                 [a["id"] for a in small.store.available()])

    def test_silent_server_is_not_a_cut_cable(self):
        from system import device
        core = demo_core("pi3")
        for links, title, buttons in (([{"name": "x"}], "no_answer", 1),
                                      ([], "offline", 2)):
            with mock.patch.object(device, "network_status",
                                   return_value=links), \
                    mock.patch("system.screens.render",
                               side_effect=OSError("down")):
                page = core.screen("app/jellyfin")
            self.assertEqual(page["hero"]["title"], core.state.t(title))
            self.assertEqual(len(page["rows"][0]["items"]), buttons)


class RemoteHelpTest(unittest.TestCase):
    def test_explained_once_then_opens(self):
        core = demo_core("pi5")
        app = core.store.catalog["netflix-web"]
        first = core.action("open", {"id": app["id"]})
        self.assertEqual(first["goto"], "store/app/netflix-web/remote")
        self.assertIn("text", core.screen(first["goto"])["hero"])
        shell = core.action("open", {"id": app["id"]})
        self.assertEqual(shell["goto"], "app/netflix-web")
        core.action("open", {"id": app["id"], "shortcut": 0})
        argv = core.launched[-1]["argv"]
        folder = next(a for a in argv if a.startswith("--load-extension="))
        folder = Path(folder.split("=", 1)[1])
        self.assertIn("azertyuiop", (folder / "config.js").read_text())
        self.assertTrue((folder / "manifest.json").exists())

    def test_every_app_has_an_explanation(self):
        from system import screens
        core = demo_core("pi5")
        for app in core.store.catalog.values():
            if app["type"] != "native":
                self.assertTrue(screens.remote_help(core, app))


class KodiTest(unittest.TestCase):
    """Services that run in Kodi, on the boards without a browser."""
    def setUp(self):
        self.core = demo_core("pi3")
        self.core.home = Path(self.core.run_dir) / "home"
        self.core.home.mkdir(exist_ok=True)
        self.core.store.registry["tf1-plus"] = {"version": "1"}
        self.core.state.data["guides"] = ["keys"]

    def order(self):
        argv = self.core.launched[-1]["argv"]
        self.assertTrue(argv[1].endswith("kodi.py"))
        return json.loads(argv[2])

    def test_opens_the_service_itself(self):
        self.core.action("open", {"id": "tf1-plus"})
        order = self.order()
        self.assertEqual(order["app"], "plugin.video.catchuptvandmore")
        self.assertIn("tf1plus_root", order["page"])
        self.assertTrue(order["light"])
        self.assertFalse(order["settings"])
        self.assertIn("TF1+", order["words"]["opening"])

    def test_account_goes_through_a_private_file(self):
        for field, value in (("user", " me@home.fr "), ("password", "pa ss")):
            self.core.action("app_account", {
                "id": "tf1-plus", "field": field, "value": value})
        page = json.dumps(self.core.screen("store/app/tf1-plus"))
        self.assertIn("me@home.fr", page)
        self.assertNotIn("pa ss", page)
        self.core.action("open", {"id": "tf1-plus"})
        self.assertNotIn("pa ss", json.dumps(self.core.launched[-1]))
        path = self.core.home / kodi.ACCOUNT
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(kodi.taken(self.core.home)), {
            "tf1plus.login": "me@home.fr", "tf1plus.password": "pa ss"})
        self.assertFalse(path.exists())
        self.core.action("uninstall", {"id": "tf1-plus"})
        self.assertNotIn("app:tf1-plus", self.core.state.secrets)

    def test_install_brings_the_repository_and_widevine(self):
        with mock.patch.object(self.core.store, "apt",
                               return_value=(True, "")) as apt:
            self.assertTrue(self.core.store.install("france-tv")[0])
        self.assertEqual(apt.call_args[0][0], kodi.PACKAGES)

    def test_not_for_children(self):
        self.assertIn("tf1-plus", [
            a["id"] for a in self.core.store.available()])
        self.assertNotIn("tf1-plus", [
            a["id"] for a in self.core.store.available(kids=True)])

    def test_add_on_from_its_author(self):
        def pack(files):
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as box:
                for name, text in files.items():
                    box.writestr(name, text)
            return data.getvalue()

        def xml(name, *needs):
            return f'<addon id="{name}"><requires>' + "".join(
                f'<import addon="{n}"/>' for n in needs) + \
                "</requires></addon>"
        first = pack({"module.a/addon.xml": xml("module.a"),
                      "module.a/new.py": "", "../out.py": ""})
        second = pack({
            "repo-1/app/addon.xml": xml("app", "module.a", "xbmc.python"),
            "repo-1/app/lib/x.py": "1",
            "repo-1/module.a/addon.xml": xml("module.a"),
            "repo-1/other/addon.xml": xml("other")})
        served = {"https://a": first, "https://b": second}
        archives = [{"url": u, "sha256": hashlib.sha256(d).hexdigest()}
                    for u, d in served.items()]
        with tempfile.TemporaryDirectory() as tmp, mock.patch(
                "urllib.request.urlopen",
                side_effect=lambda url, **_: io.BytesIO(served[url])) as web:
            for _ in range(2):
                kodi.unpack(tmp, "app", archives)
            self.assertEqual(web.call_count, 2)  # once each
            base = Path(tmp) / ".kodi/plumetv"
            self.assertEqual(sorted(p.name for p in base.iterdir()),
                             ["app", "module.a"])
            self.assertTrue((base / "app/lib/x.py").exists())
            self.assertTrue((base / "module.a/new.py").exists())
            archives[1]["sha256"] = "0" * 64
            with self.assertRaises(ValueError):
                kodi.unpack(tmp, "app", archives)

    def test_home_of_kodi_is_ready_before_it_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, cdm = Path(tmp), Path(tmp) / "libwidevinecdm.so"
            cdm.write_bytes(b"module")
            for _ in range(2):  # the second start changes nothing
                kodi.prepare(home, cdm)
                kodi.enable(home, ["service.plumetv"])
            here = home / ".kodi"
            self.assertTrue((here / "addons/service.plumetv/addon.xml")
                            .exists())
            self.assertEqual((here / "cdm/libwidevinecdm.so").read_bytes(),
                             b"module")
            path = here / "userdata/Database/Addons33.db"
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute("UPDATE installed SET enabled=0")
                db.commit()
            kodi.enable(home, ["service.plumetv"])
            with contextlib.closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute(
                    "SELECT addonID, enabled FROM installed").fetchall(),
                    [("service.plumetv", 1)])


class StateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_bad_values_never_enter(self):
        self.assertEqual(state.coerce("volume", 300), 100)
        with self.assertRaises((ValueError, KeyError)):
            state.coerce("theme", "../../etc")

    def test_survives_a_damaged_file(self):
        st = state.State(self.tmp.name, model="pi5")
        st.settings["volume"] = 35
        st.save()
        again = state.State(self.tmp.name, model="pi5")
        self.assertEqual(again.settings["volume"], 35)  # second copy
        for name in ("state.json", "state.json.good"):
            (Path(self.tmp.name) / name).write_text("{broken")
        again = state.State(self.tmp.name, model="pi5")
        self.assertEqual(again.settings["volume"],
                         state.DEFAULT_SETTINGS["volume"])

    def test_pin_is_hashed(self):
        stored = state.hash_pin("1234")
        self.assertNotIn("1234", json.dumps(stored))
        self.assertTrue(state.check_pin(stored, "1234"))
        self.assertFalse(state.check_pin(stored, "1235"))

    def test_models(self):
        for text, model in (("raspberrypi,model-zero-w\0brcm,bcm2835", "zero"),
                            ("raspberrypi,model-zero-2-w\0brcm,bcm2837",
                             "zero2"),
                            ("raspberrypi,3-model-b-plus\0brcm,bcm2837",
                             "pi3"),
                            ("raspberrypi,4-model-b\0brcm,bcm2711", "pi4"),
                            ("raspberrypi,5-model-b\0brcm,bcm2712", "pi5")):
            self.assertEqual(state.detect_model(text), model)


class ScreenTimeTest(unittest.TestCase):
    def setUp(self):
        self.core = demo_core("pi5")
        st = self.core.state
        st.active = st.add_profile("Lou", kids=True)["id"]
        st.set_secret("parental", state.hash_pin("1234"))
        self.at("15:00")

    def at(self, clock):
        real = time.strftime
        patch = mock.patch.object(
            state.time, "strftime", lambda f, *a: clock
            if f == "%H:%M" and not a else real(f, *a))
        patch.start()
        self.addCleanup(patch.stop)

    def test_daily_limit_stops_and_a_parent_adds_time(self):
        core, st = self.core, self.core.state
        st.settings["kidsMinutes"] = 30
        core.now_playing = {"kind": "player", "token": 1}
        for _ in range(29):
            core.every_minute(time.time())
        self.assertIsNone(st.time_over)
        core.every_minute(time.time())
        self.assertEqual(st.time_over, "limit")
        self.assertIsNone(core.now_playing)
        self.assertTrue(core.action("play", {"url": "http://x/"})["error"])
        self.assertEqual(core.screen("home")["title"],
                         st.t("time_limit"))
        self.assertTrue(core.action("more_time", {"value": "0"})["error"])
        self.assertEqual(st.time_over, "limit")
        core.action("more_time", {"value": "1234"})
        self.assertIsNone(st.time_over)
        self.assertNotEqual(core.screen("home")["title"],
                            st.t("time_limit"))

    def test_bedtime(self):
        st = self.core.state
        st.settings["kidsBedtime"] = "20:00"
        self.assertIsNone(st.time_over)
        self.at("20:01")
        self.assertEqual(st.time_over, "bedtime")
        self.at("05:00")
        self.assertEqual(st.time_over, "bedtime")
        self.at("06:00")
        self.assertIsNone(st.time_over)
        self.at("21:00")
        st.active = st.profiles[0]["id"]  # adults
        self.assertIsNone(st.time_over)


class NightUpgradeTest(unittest.TestCase):
    def setUp(self):
        self.core = core = demo_core("pi5")
        core.jobs.clear()
        core.state.settings["autoUpdates"] = True
        core.state.data["recordings"] = []
        core.active_at = 0
        self.night = time.mktime((2027, 1, 5, 3, 30, 0, 0, 0, -1))
        core.state.data["upgraded"] = self.night - 86400
        patch = mock.patch("system.device.disk_usage",
                           lambda _: (1e9, 9e9))
        patch.start()
        self.addCleanup(patch.stop)

    def test_only_when_quiet(self):
        core, night = self.core, self.night
        self.assertTrue(core.upgrade_due(night))
        self.assertFalse(core.upgrade_due(night + 12 * 3600))
        core.state.data["upgraded"] = night - 5 * 86400
        self.assertTrue(core.upgrade_due(night + 12 * 3600))
        core.active_at = night - 60
        self.assertFalse(core.upgrade_due(night))
        core.active_at = 0
        core.now_playing = {"kind": "player"}
        self.assertFalse(core.upgrade_due(night))
        core.now_playing = None
        core.state.data["recordings"] = [
            {"state": "planned", "start": night + 3600}]
        self.assertFalse(core.upgrade_due(night))

    def test_commands(self):
        calls = []

        def runner(cmd, **_):
            calls.append(cmd)
            return subprocess.CompletedProcess(
                cmd, 100 if "update" in cmd and len(calls) > 4 else 0, "",
                "E: no network")
        self.core.store.runner = runner
        self.assertTrue(self.core.store.upgrade()[0])
        self.assertEqual(calls[0][0], "dpkg")
        self.assertIn("Dpkg::Options::=--force-confold", calls[2])
        self.assertFalse(self.core.store.upgrade()[0])
        self.assertEqual(len(calls), 6)  # stops at the failure


    def test_new_kernel(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("6.12.9+rpt-rpi-v7", "6.12.47+rpt-rpi-v7",
                         "6.12.62+rpt-rpi-v7", "6.12.62+rpt-rpi-v8"):
                (Path(tmp) / name).mkdir()
                (Path(tmp) / name / "modules.dep").touch()
            run = "6.12.47+rpt-rpi-v7"
            self.assertEqual(device.kernel_waiting(tmp, run),
                             "6.12.62+rpt-rpi-v7")
            self.assertIsNone(device.kernel_waiting(
                tmp, "6.12.62+rpt-rpi-v7"))
            self.assertIsNone(device.kernel_waiting(tmp, "6.18.0-generic"))
            self.assertEqual(device.old_kernels(tmp, run),
                             ["6.12.9+rpt-rpi-v7"])

    def test_restart_only_at_night_and_once(self):
        core, calls = self.core, []
        core.store.upgrade = lambda: (True, "")

        def night(hour):
            calls.clear()
            clock = time.localtime(self.night + (hour - 3) * 3600)
            with mock.patch.object(device, "kernel_waiting",
                                   return_value="k2"), \
                    mock.patch.object(device, "run", side_effect=lambda c, *_:
                                      calls.append(c) or (True, "")), \
                    mock.patch("system.core.time.localtime",
                               return_value=clock):
                core.upgrade()
            return ["systemctl", "reboot"] in calls
        self.assertFalse(night(15))
        core.active_at = time.time()
        self.assertFalse(night(3))
        core.active_at = 0
        self.assertTrue(night(3))
        self.assertFalse(night(3))  # it did not start: no loop
        with mock.patch.object(device, "cec_wake") as wake:
            core.wake_tv()
            wake.assert_not_called()  # the TV stays off
            core.wake_tv()
            wake.assert_called()


    def test_channels_before_the_network(self):
        core = self.core
        with mock.patch.object(device, "network_status",
                               side_effect=[[], [], [{"name": "e"}]]), \
                mock.patch("system.core.time.sleep"), \
                mock.patch.object(core, "load_channels") as load:
            core.first_channels()
        self.assertEqual(load.call_args_list,
                         [mock.call(guide=False), mock.call()])


class PanelTest(unittest.TestCase):
    """What the remote does during a film."""
    class Player:
        def __init__(self):
            self.did, self.view, self.here, self.paused = [], None, 100, False

        def look(self):
            return {"position": self.here, "duration": 6000,
                    "paused": self.paused, "title": "Chaîne"}

        def tracks(self, kind):
            return [{"id": n, "on": n == 1, "language": code, "title": ""}
                    for n, code in ((1, "en"), (2, "fr"))]

        def show(self, view):
            self.view = view

        def __getattr__(self, name):
            return lambda *a: self.did.append((name, *a))

    def start(self, **entry):
        core = demo_core("pi3")
        core.running = {"token": 9, "kind": "player", "entry": {
            "title": "Film", "engine": "vlc", **entry}}
        self.panel, self.tv = panel.Panel(core), self.Player()
        with mock.patch.object(panel.threading, "Thread"), \
                mock.patch.object(panel, "Vlc", return_value=self.tv):
            self.panel.begin(core.running)
        core.session = mock.Mock(return_value={"ok": True})
        self.step()
        return core

    def step(self):
        self.assertTrue(self.panel.step(9, self.tv))

    def press(self, *names):
        for name in names:
            self.panel.key(name)
            self.step()

    def test_film(self):
        core = self.start()
        self.assertEqual(self.tv.view["right"], "1:40:00")
        self.panel.key("ok")
        self.step()
        self.assertEqual(self.tv.did, [("pause",)])
        for _ in range(3):
            self.panel.key("right")
        self.assertEqual(self.panel.target, 190)
        self.panel.seek_at = 0
        self.step()  # three presses, one jump
        self.assertEqual(self.tv.did[1:], [("seek", 190)])
        self.press("back")
        self.assertIsNone(self.tv.view)
        core.session.assert_not_called()
        self.press("back")
        core.session.assert_called_with({"cmd": "stop"})

    def test_options(self):
        core = self.start(series="s", of="s", names={
            "Audio": ["a-en", "a-fr"], "Subtitle": ["s-en", "s-fr"]})
        self.press("down")
        self.assertEqual(self.tv.view["rows"][0][1], "English")
        self.press("right")
        self.assertIn(("choose", "Audio", 2), self.tv.did)
        self.press("down", "left")
        self.assertIn(("choose", "Subtitle", None), self.tv.did)
        self.assertEqual(core.state.data["tracks"]["s"],
                         {"Audio": "a-fr", "Subtitle": "none"})
        volume = core.state.settings["volume"]
        self.press("down", "left")
        self.assertEqual(core.state.settings["volume"], volume - 5)
        for view in (self.tv.view, {"title": "{x}\\ 5 %"}):
            self.assertTrue(panel.as_text(view))
            self.assertNotIn("{x}", panel.as_drawing(view))

    def test_channels(self):
        self.start(live=True)
        self.assertEqual(self.tv.view["title"], "Chaîne")
        self.press("up", "down", "right")
        self.assertEqual(self.tv.did, [("zap", 1), ("zap", -1)])
        self.press("ok")
        self.assertTrue(self.tv.view["rows"])

    def test_leaves_with_the_film(self):
        core = self.start()
        self.panel.until = 0
        self.step()
        self.assertIsNone(self.tv.view)
        core.running = None
        self.assertFalse(self.panel.step(9, self.tv))


class MediaServerTest(unittest.TestCase):
    def setUp(self):
        import fakenet
        self.accepted = fakenet.ACCEPTED
        self.accepted.clear()
        self.addCleanup(self.accepted.clear)

    def test_plex_with_a_code(self):
        core = demo_core("zero2")
        page = core.screen("app/plex")
        self.assertEqual(page["hero"]["title"], "K7QX")
        self.assertTrue(page["refresh"])
        self.assertIn("hero", core.screen("app/plex"))
        self.accepted.add("plex")
        self.assertIn("rows", core.screen("app/plex"))
        # At home first, with the key of that server.
        self.assertEqual(core.state.secrets["plex"], {
            "base": "http://plex.test:32400", "token": "srv"})
        home = core.screen("app/plex")
        self.assertEqual(len(home["rows"][0]["items"]), 1)  # begun
        films = core.screen("app/plex/in/%2Fx/Films")["rows"][0]["items"]
        self.assertEqual(films[1]["progress"], 40)
        self.assertIn("nosub", json.dumps(core.screen(
            films[1]["open"]["screen"])))

    def plex(self, model):
        import fakenet
        core = demo_core(model)
        core.state.set_secret("plex", {"base": "http://plex.test:32400",
                                       "token": "srv"})
        fakenet.PLEX.clear()
        return core, fakenet.PLEX

    def test_plex_plays(self):
        core, asked = self.plex("pi3")

        def play(n):
            out = core.action("play", {"url": "http://old/", "app": "plex",
                                       "key": f"plex:{n}", "title": "t"})
            self.assertFalse(out.get("error"), out)
            return core.launched[-1]["argv"]
        argv = play(0)  # this board can read it: the file itself
        self.assertIn("/library/parts/0/file.mkv", argv[-1])
        self.assertIn("--audio-track=1", argv)
        self.assertIn("--sub-track=99", argv)
        core.action("track", {"of": "0", "kind": "Subtitle",
                              "track": "deu||srt||"})
        argv = play(0)
        # VLC only knows subtitles by the end of the address.
        self.assertTrue(any("/library/streams/5.srt?" in a for a in argv))
        self.assertIn("--sub-track=1", argv)
        # Converted: languages chosen on the server, then its agreement.
        core.action("track", {"of": "1", "kind": "Subtitle",
                              "track": "fra||srt||"})
        asked.clear()
        first = play(1)[-1]
        self.assertIn("/transcode/universal/start.m3u8", first)
        self.assertIn("1280x720", first)
        wanted = dict(asked)["/library/parts/51"]
        self.assertEqual((wanted["audioStreamID"],
                          wanted["subtitleStreamID"]), ("3", "4"))
        self.assertLess([a for a, _ in asked].index("/library/parts/51"),
                        [a for a, _ in asked].index(
                            "/video/:/transcode/universal/decision"))
        token, place = core.running["token"], {"position": 30,
                                               "duration": 6000}
        core.session_event({"token": token, "alive": True, **place})
        core.session_event({"token": token, "code": 0, "stopped": True,
                            **place})
        self.assertTrue(wait_for(lambda: any(
            a.endswith("universal/stop") for a, _ in asked)))
        states = [q["state"] for a, q in asked if a == "/:/timeline"]
        self.assertEqual(sorted(states), ["playing", "stopped"])
        # The server never takes a stopped session again.
        self.assertNotEqual(play(1)[-1], first)
        core.state.model = "pi5"
        self.assertIn("/library/parts/1/file.mkv", play(1)[-1])

    def test_plex_next_episode(self):
        core, _ = self.plex("pi3")
        client = content.plex_client(core)
        self.assertEqual(client.after("9", "21")["Id"], "22")
        self.assertIsNone(client.after("9", "23"))  # the last one
        self.assertIsNone(client.after("9", "20"))  # an extra
        core.action("play", {"url": "http://old/", "app": "plex",
                             "key": "plex:21", "title": "t"})
        entry = core.running["entry"]
        self.assertEqual(entry["series"], "9")
        core.play_next(entry, now=True)
        self.assertEqual(core.running["entry"]["key"], "plex:22")
        self.assertIn("S1E2", core.running["entry"]["title"])

    def test_plex_refusal_is_said(self):
        core, _ = self.plex("pi3")
        with mock.patch.object(player.Plex, "PROFILE", ""), \
                mock.patch("fakenet.plex", lambda u, d: {"MediaContainer": {
                    "transcodeDecisionCode": 4005}} if "decision" in u.path
                    else {"MediaContainer": {"Metadata": [
                        __import__("fakenet").plex_film(1, "x", 1)]}}):
            self.assertTrue(core.action("play", {
                "url": "http://old/", "app": "plex", "key": "plex:1"})[
                    "error"])

    def test_jellyfin_found_then_code(self):
        core = demo_core("pi5")
        core.action("forget", {"key": "jellyfin"})
        with mock.patch.object(player.Jellyfin, "discover", lambda: [
                {"name": "NAS", "base": "http://jelly.test:8096"}]):
            page = core.screen("app/jellyfin")
        self.assertIn("NAS", json.dumps(page))
        path = core.action("app_link", {"app": "jellyfin", "value":
                                        "jelly.test"})["goto"]
        self.assertEqual(core.screen(path)["hero"]["title"], "482913")
        self.accepted.add("jellyfin")
        self.assertNotIn("hero", core.screen(path))
        self.assertEqual(core.state.secrets["jellyfin"]["token"], "tok")

    def test_jellyfin_plays(self):
        core = demo_core("pi3")
        watch = {"url": "http://jelly.test:8096/old", "app": "jellyfin"}
        core.action("play", {**watch, "key": "jellyfin:f0"})
        argv = core.launched[-1]["argv"]
        self.assertIn("static=true", argv[-1])  # this board can play it
        self.assertNotIn("api_key", argv[-1])   # refused by Jellyfin 12
        # A film in our language: no subtitles unless they are chosen.
        self.assertIn("--audio-track=1", argv)
        self.assertNotIn(".srt", str(argv))
        self.assertIn("--sub-track=99", argv)  # -1 would mean automatic
        page = json.dumps(core.screen("app/jellyfin/item/f0"))
        self.assertIn("nosub", page)
        core.action("track", {"of": "f0", "kind": "Subtitle",
                              "track": "fre||subrip||"})
        core.action("play", {**watch, "key": "jellyfin:f0"})
        argv = core.launched[-1]["argv"]
        self.assertIn("--input-slave=http://jelly.test:8096/Videos/x/fr.srt",
                      argv)
        self.assertIn("--sub-track=0", argv)
        self.assertNotIn("en.srt", str(argv))
        core.action("play", {**watch, "key": "jellyfin:f1"})
        self.assertIn("master.m3u8", core.launched[-1]["argv"][-1])
        self.assertIn("VideoBitrate=5000000&MaxWidth=1280",
                      core.launched[-1]["argv"][-1])

    def test_tracks(self):
        def s(kind, language, **more):
            return {"Type": kind, "Language": language, **more}
        eng, fre = s("Audio", "eng", IsDefault=True), s("Audio", "fra")
        sub, forced = s("Subtitle", "fre"), s("Subtitle", "fre",
                                              IsForced=True)
        pick = player.pick_tracks
        self.assertEqual(pick([eng, fre, sub, forced], "fr"), (fre, forced))
        self.assertEqual(pick([eng, sub, forced], "fr"), (eng, sub))
        self.assertEqual(pick([eng, sub], "fr", subtitles=False),
                         (eng, None))
        self.assertEqual(pick([eng, fre, sub], "fr", {
            "Audio": player.track_id(eng), "Subtitle": "none"}), (eng, None))
        self.assertEqual(pick([], "fr"), (None, None))

    def test_next_episode_by_itself(self):
        core = demo_core("pi3")
        ep = {"Id": "e2", "Name": "Two", "Type": "Episode",
              "SeriesId": "s", "SeriesName": "Show"}
        client = content.jelly_client(core)
        entry = {"series": "s", "key": "jellyfin:e1"}
        with mock.patch.object(content, "jelly_client",
                               return_value=client), \
                mock.patch.object(client, "after", return_value=ep), \
                mock.patch.object(core, "action", return_value={}) as did, \
                mock.patch("system.core.time.sleep"):
            core.running = None
            core.active_at -= 1
            core.play_next(entry)
            self.assertEqual(did.call_args[0][1]["key"], "jellyfin:e2")
            self.assertEqual(core.in_a_row, 1)
            with mock.patch("system.core.time.sleep", side_effect=lambda _:
                            setattr(core, "active_at", time.time() + 1)):
                core.play_next(entry)  # a key was pressed
            self.assertEqual(did.call_count, 1)
        info = {"entry": entry, "since": time.time()}
        end = {"position": 1190, "duration": 1200}
        core.active_at = time.time()
        self.assertTrue(core.finished(info, end))
        self.assertFalse(core.finished(info, {**end, "stopped": True}))
        self.assertFalse(core.finished(info, {**end, "position": 700}))
        core.in_a_row = 3
        self.assertFalse(core.finished(info, end))

    def test_checkup(self):
        core = demo_core("pi3")
        self.assertIn("check_sound", json.dumps(core.screen("checkup")))
        self.assertFalse(core.action("check_picture", {}).get("error"))
        self.assertTrue(core.launched[-1]["argv"][-1].endswith("check.mp4"))
        first = core.video_engine()
        core.action("check_black", {})
        self.assertNotEqual(core.video_engine(), first)
        self.assertEqual(core.action("check_black", {})["goto"],
                         "checkup/help")
        for page in ("checkup/sound/9", "checkup/picture", "checkup/help",
                     "checkup/done"):
            self.assertTrue(core.screen(page)["rows"])

    def test_jellyfin_tries_the_other_way(self):
        core = demo_core("pi3")
        core.action("play", {"url": "http://jelly.test:8096/old",
                             "app": "jellyfin", "key": "jellyfin:f0"})
        count = len(core.launched)
        core.session_event({"token": core.running["token"], "code": 2})
        self.assertTrue(wait_for(lambda: len(core.launched) > count))
        self.assertIn("master.m3u8", core.launched[-1]["argv"][-1])
        self.assertTrue(wait_for(lambda: core.running))
        core.session_event({"token": core.running["token"], "code": 2})
        time.sleep(.2)
        self.assertEqual(len(core.launched), count + 1)
        self.assertIn("toast", [e["type"] for e in core.events])

    def test_jellyfin_in_a_container(self):
        core = demo_core("pi3")
        core.action("forget", {"key": "jellyfin"})
        core.jelly_found = (0, [])
        with mock.patch.object(player.Jellyfin, "discover", list), \
                mock.patch.object(player.Jellyfin, "look", lambda _: [
                    {"name": "Docker", "base": "http://192.168.1.9:8096"}]):
            self.assertIn("Docker", json.dumps(core.screen("app/jellyfin")))

    def test_jellyfin_without_quick_connect(self):
        core = demo_core("pi5")
        core.action("forget", {"key": "jellyfin"})
        page = core.screen("app/jellyfin/code/http%3A%2F%2Fold.test%3A8096")
        self.assertIn("http://old.test:8096", json.dumps(page))
        self.assertIn("jellyfin_login", json.dumps(page))


FAKE_LIB = """
import re
class utils:
    class YoutubeDLError(Exception): pass
class YoutubeDL:
    def __init__(self, options): self.o = options
    def extract_info(self, what, download):
        if what.startswith("ytsearch"):
            return {"entries": [{"id": "a" * 11, "title": what}]}
        quick = "extractor_args" in self.o
        if "bad" in what or (quick and "hard" in what):
            raise utils.YoutubeDLError("Private video")
        return {"requested_formats": [
            {"url": "v" + str(quick), "acodec": "none"}, {"url": "a"}]}
"""


class TubeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lib = Path(tmp.name) / "yt-1/yt_dlp"
        (lib / "extractor/youtube").mkdir(parents=True)
        (lib / "__init__.py").write_text(FAKE_LIB)
        (lib / "extractor/__init__.py").touch()
        (lib / "extractor/youtube/__init__.py").write_text(
            "class YoutubeIE:\n    _DEFAULT_JSLESS_CLIENTS = ('x',)\n")
        self.tube = tube.Tube(tmp.name, 720, user=None)
        self.addCleanup(self.tube.close)

    def test_one_helper_for_every_video(self):
        t, page = self.tube, "https://www.youtube.com/watch?v="
        self.assertIn("jazz", t.ask("search", "jazz")[0]["title"])
        first = t.proc.pid
        self.assertEqual(t.ask("resolve", page + "easy")["url"], "vTrue")
        self.assertEqual(t.ask("resolve", page + "hard")["url"], "vFalse")
        with self.assertRaisesRegex(OSError, "Private"):
            t.ask("resolve", page + "bad")
        self.assertEqual(t.ask("resolve", page + "easy")["audio"], "a")
        self.assertEqual(t.proc.pid, first)
        t.doubt()  # the quick way gave a video that does not play
        self.assertEqual(t.ask("resolve", page + "easy")["url"], "vFalse")

    def test_comes_back_and_goes_away(self):
        t = self.tube
        t.ask("ready")
        t.proc.kill()
        t.proc.wait()
        self.assertTrue(t.ask("ready"))
        t.tidy()
        self.assertTrue(t.proc)
        t.used -= 10_000
        t.tidy()
        self.assertIsNone(t.proc)

    def test_small_models_get_30_pictures(self):
        self.assertIn("fps<=?30", tube.wanted(720))
        self.assertNotIn("fps", tube.wanted(1080))
        self.assertTrue(tube.is_page("https://www.france.tv/x/direct.html"))
        self.assertFalse(tube.is_page("https://x.test/youtube.com/a.m3u8"))


class SoundTest(unittest.TestCase):
    JACK = {"id": 1, "name": "alsa_output.platform-3f00b840.mailbox.stereo",
            "label": "Built-in Audio Stereo", "card": "bcm2835 Headphones"}
    HDMI = [{"id": 2 + n, "card": f"vc4-hdmi-{n}", "label": "Built-in Audio",
             "name": f"alsa_output.platform-fef0{n}700.hdmi.hdmi-stereo"}
            for n in (0, 1)]

    def test_the_tv_speaks_not_the_headphone_socket(self):
        both = [self.JACK, *self.HDMI]
        self.assertEqual(device.tv_sink([self.JACK, self.HDMI[0]])["id"], 2)
        self.assertEqual(device.tv_sink(both, ["2"])["id"], 3)
        self.assertEqual(device.tv_sink(both, ["1"])["id"], 2)
        self.assertEqual(device.tv_sink(both, [])["id"], 2)
        self.assertIsNone(device.tv_sink([self.JACK]))


class LiveTest(unittest.TestCase):
    def test_free_channels_without_typing(self):
        path = HERE.parent / "catalog/channels.json"
        every = json.loads(path.read_text("utf-8"))
        for part in every.values():
            for c in (c for found in part.values() for c in found):
                self.assertRegex(c["url"], r"^https://[a-z][\w.-]+\.[a-z]+/")
        found = live.free_channels(path, "FR", "fr", "Free")
        names = [c["name"] for c in found]
        self.assertEqual(names[0], "France 2")
        self.assertEqual(len(names), len(set(names)))
        # Another country still gets the channels of its language.
        self.assertTrue(live.free_channels(path, "SN", "fr", "Free"))
        core = demo_core("pi3")
        core.state.settings["country"] = "FR"
        core.state.data["playlists"] = []
        core.load_channels(False)
        self.assertIn("France 2", json.dumps(core.screen("live")))
        core.action("free_tv", {})
        self.assertEqual(core.channels, [])

    def test_a_channel_page_is_opened_first(self):
        core = demo_core("pi3")
        core.channels = [{"id": "a", "name": "A", "url": "https://x/a.m3u8"},
                         {"id": "b", "name": "B",
                          "url": "https://www.france.tv/france-2/direct.html"}]
        core.tube.ask = lambda do, url: {"url": "https://x/b.m3u8",
                                         "audio": ""}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(player, "RUNTIME", tmp), \
                mock.patch.object(core, "launch", return_value={}) as run:
            core.do_channel("b")
            text = Path(tmp, "live.m3u").read_text()
            self.assertIn("https://x/b.m3u8", text)
            self.assertEqual(run.call_args[0][0][0], "vlc")
            turned = Path(tmp, "turned.m3u").read_text().split()
            self.assertEqual([x for x in turned if "//" in x],
                             ["https://x/b.m3u8", "https://x/a.m3u8"])
            core.state.settings["videoPlayer"] = "mpv"
            core.do_channel("b")
            self.assertIn("--ytdl=yes", run.call_args[0][0])

    def test_playlist_with_commas_and_junk(self):
        found, _ = live.parse_m3u('#EXTM3U\n#EXTINF:-1 tvg-id="a" '
                               'group-title="Info, sport",Chaîne, Une\n'
                               "http://x/1.m3u8\njunk\n")
        self.assertEqual(found[0]["name"], "Chaîne, Une")
        self.assertEqual(found[0]["group"], "Info, sport")

    def test_recording_copies(self):
        cmd = live.record_command("http://x/1", "/tmp/a.ts", 60)
        self.assertIn("copy", cmd)


class PlayerTest(unittest.TestCase):
    settings = dict(state.DEFAULT_SETTINGS)

    def test_command_per_model(self):
        light = player.mpv_command("http://x", "zero", self.settings)
        self.assertIn("--gpu-context=drm", light)
        full = player.mpv_command("http://x", "pi5", self.settings)
        self.assertIn("--gpu-context=wayland", full)
        self.assertEqual(full[-2:], ["--", "http://x"])

    def test_refuses_local_files_outside_media(self):
        self.assertFalse(player.valid_url("/etc/shadow", ["/media"]))
        self.assertFalse(player.valid_url("file:///etc/shadow"))
        self.assertTrue(player.valid_url("https://a.b/c.m3u8"))

    @unittest.skipUnless(shutil.which("mpv"), "mpv not installed")
    def test_mpv_accepts_our_options(self):
        for model in MODELS:
            cmd = player.mpv_command("av://lavfi:testsrc", model,
                                     self.settings, title="x", start=1)
            cmd = [c for c in cmd if not c.startswith("--input-ipc")]
            done = subprocess.run([*cmd[:-2], "--version"],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class VlcTest(unittest.TestCase):
    """The player of the small boards, without a screen."""
    settings = dict(state.DEFAULT_SETTINGS)

    def test_command(self):
        cmd = vlc.command("http://x/a#b", self.settings, start=9, card="tv",
                          sound="http://x/s", subs=["http://x/t.srt"])
        self.assertIn("--alsa-audio-device=sysdefault:CARD=tv", cmd)
        self.assertIn("--input-slave=http://x/s#http://x/t.srt", cmd)
        self.assertEqual(cmd[-2:], ["--", "http://x/a#b"])
        self.assertEqual(device.tv_card(
            " 0 [Headphones     ]: bcm\n 1 [vc4hdmi        ]: vc4"), "vc4hdmi")
        self.assertIsNone(device.tv_card(" 0 [vc4hdmi0       ]: vc4"))

    def test_first_sound_is_not_at_full_volume(self):
        calls = []
        with mock.patch.object(device, "wait_for_sound"), \
                mock.patch.object(device, "tv_card", return_value="tv"), \
                mock.patch.object(device, "as_user"), \
                mock.patch.object(device, "run", side_effect=lambda c, **k:
                                  calls.append(c) or (False, "")):
            device.ready_card("tv", 70, False)
            self.assertEqual([c[0] for c in calls],
                             ["amixer", "aplay", "amixer"])
            self.assertEqual(calls[-1][-2:], ["PCM", "82%"])
            device.set_volume(70, True)
            self.assertEqual(calls[-1][-1], "0%")

    def test_other_player_after_a_black_screen(self):
        core = demo_core("pi3")
        core.which = lambda name: "/usr/bin/" + name
        sent = []
        core.session = lambda m, *a: sent.append(m) or {
            "ok": True, "token": len(sent)}
        core.spawn = lambda name, work, *args: name == "retry" and work(*args)
        core.action("play", {"url": "http://x/film.mkv", "title": "Film",
                             "key": "http://x/film.mkv"})
        self.assertEqual(sent[-1]["argv"][0], "vlc")
        core.session_event({"token": core.running["token"], "code": 1,
                            "blank": True})
        launched = [m for m in sent if m["cmd"] == "launch"]
        self.assertEqual([m["argv"][0] for m in launched], ["vlc", "mpv"])
        core.session_event({"token": core.running["token"], "code": 0,
                            "shown": True, "position": 90, "duration": 900})
        self.assertEqual(core.state.data["engine"], "mpv")  # remembered
        self.assertEqual(core.state.profile["continue"][0]["position"], 90)
        core.action("set", {"key": "videoPlayer", "value": "vlc"})
        self.assertEqual(core.video_engine(), "vlc")

    @unittest.skipUnless(shutil.which("vlc") and shutil.which("ffmpeg")
                         and os.geteuid() != 0, "vlc, or run as root")
    def test_real_vlc(self):
        self.run_real()

    def run_real(self):
        from system import session
        with tempfile.TemporaryDirectory(dir="/tmp") as run:
            film = f"{run}/a.mkv"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi",
                            "-i", "testsrc=d=120:s=320x180", "-f", "lavfi",
                            "-i", "sine=d=120", film], check=True)
            events = []
            agent = session.Agent(run, report=events.append)

            def play(url):
                cmd = vlc.command(url, self.settings, start=5)
                cmd = [{"--vout=drm_vout,any": "--vout=vdummy"}.get(c, c)
                       for c in cmd]
                cmd[cmd.index("--rc-unix") + 1] = f"{run}/vlc.sock"
                agent.launch([*cmd[:-2], "--aout=adummy", *cmd[-2:]],
                             "player")

            def wait(ready, seconds=12):
                end = time.time() + seconds
                while not ready() and time.time() < end:
                    time.sleep(.1)
            play(film)
            path = f"{run}/vlc.sock"
            wait(lambda: (vlc.health(path) or {}).get("shown"))
            before = vlc.health(path)
            vlc.tell(vlc.KEYS["right"], path=path)
            self.assertGreaterEqual(before["position"], 5)
            self.assertGreater(before["heard"], 0)
            time.sleep(2.5)
            agent.stop()
            wait(lambda: events)
            self.assertTrue(events[0]["stopped"] and events[0]["shown"])
            self.assertGreater(events[0]["position"], 30)
            self.assertGreater(events[0]["duration"], 110)
            play("http://127.0.0.1:9/nothing.mkv")
            wait(lambda: len(events) == 2)
            self.assertEqual(events[1]["code"], 1)  # VLC itself says 0


class StoreTest(unittest.TestCase):
    def test_install_remove(self):
        calls = []

        def runner(cmd, **_):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with tempfile.TemporaryDirectory() as tmp:
            st = store_mod.Store(HERE.parent, tmp, "pi5", runner)
            self.assertTrue(st.install("kodi")[0])
            self.assertIn("kodi", calls[-1])
            self.assertIn("kodi", store_mod.Store(HERE.parent, tmp, "pi5")
                          .registry)
            self.assertTrue(st.uninstall("kodi")[0])
            self.assertFalse(store_mod.Store(HERE.parent, tmp, "zero", runner)
                             .install("netflix-web")[0])
            self.assertFalse(st.apt(["--allow-unauthenticated"])[0])


class SecondCopyTest(unittest.TestCase):
    def test_a_damaged_card_keeps_the_accounts(self):
        folder = Path(tempfile.mkdtemp())
        first = state.State(folder, model="pi3")
        first.onboarded = True
        first.save()
        first.set_secret("plex", {"token": "t"})
        state.State(folder, model="pi3")  # the next start
        for name in ("state.json", "secrets.json"):
            (folder / name).write_bytes(b"\0" * 40)
        again = state.State(folder, model="pi3")
        self.assertTrue(again.onboarded)
        self.assertEqual(again.secrets["plex"]["token"], "t")
        self.assertEqual((folder / "secrets.json.good").stat().st_mode
                         & 0o777, 0o600)
        again.set_secret("plex", None)
        self.assertNotIn('"t"', "".join(
            p.read_text() for p in folder.glob("secrets*")))


class OtaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "opt"
        for comp in ota.COMPONENTS:
            (self.root / comp).mkdir(parents=True)
            (self.root / comp / "file.txt").write_text("old")
        (self.root / "VERSION").write_text("0.2.0")
        bundle = make_bundle("0.3.0")
        name = "plumetv-bundle-0.3.0.tar.gz"
        self.files = {"https://x/bundle": bundle, "https://x/sums":
                      f"{hashlib.sha256(bundle).hexdigest()}  {name}\n"
                      .encode()}
        self.releases = [{"tag_name": "v0.3.0", "assets": [
            {"name": name, "browser_download_url": "https://x/bundle"},
            {"name": "SHA256SUMS",
             "browser_download_url": "https://x/sums"}]}]
        self.mgr = ota.OtaManager(
            self.root, self.base / "state", self.base / "key.pem",
            lambda url: Reply(json.dumps(self.releases).encode()
                              if "api.github" in url else self.files[url]),
            units=self.base / "none")

    def update(self):
        return self.mgr.apply(self.mgr.check())

    def test_versions(self):
        for a, b, want in (("1.0.0", "0.9.9", 1), ("1.0.0-beta", "1.0.0", -1),
                           ("v1.0.0", "1.0.0", 0),
                           ("1.0.0-beta.10", "1.0.0-beta.2", 1)):
            self.assertEqual(ota.compare_versions(a, b), want)

    def test_channel(self):
        rel = [dict(self.releases[0], prerelease=True)]
        # Before 1.0 there are only pre-releases: they reach every box.
        self.assertTrue(ota.pick_release(rel, "0.2.0", "stable"))
        self.assertIsNone(ota.pick_release(rel, "1.0.0", "stable"))
        name = ota.bundle_asset_name("1.1.0")
        rel[0].update(tag_name="v1.1.0", assets=[
            {"name": name, "browser_download_url": "x"},
            {"name": "SHA256SUMS", "browser_download_url": "x"}])
        self.assertIsNone(ota.pick_release(rel, "1.0.0", "stable"))
        self.assertTrue(ota.pick_release(rel, "1.0.0", "prerelease"))
        rel = [dict(self.releases[0], prerelease=True)]
        self.assertTrue(ota.pick_release(rel, "0.2.0", "prerelease"))

    def test_update_then_manual_rollback(self):
        self.assertTrue(self.update()["ok"])
        self.assertEqual((self.root / "shell/file.txt").read_text(),
                         "shell 0.3.0")
        self.assertEqual(ota.main(self.mgr, .1, lambda: True), "keep")
        self.assertTrue(self.mgr.rollback()["ok"])
        self.assertEqual(self.mgr.current_version(), "0.2.0")

    def pull_the_plug(self, work, watchdog):
        """Stops work at each of its changes to the card, one run each,
        then starts the box again. Yields what is then installed."""
        real = {n: getattr(os, n) for n in ("replace", "sync")}
        tree = shutil.copytree

        class Cut(BaseException):
            pass
        for stop in range(1, 60):
            self.setUp()
            left = [stop]

            def count(do):
                def step(*a, **kw):
                    left[0] -= 1
                    if not left[0]:
                        raise Cut
                    return do(*a, **kw)
                return step
            over = True
            with mock.patch.object(os, "replace", count(real["replace"])), \
                    mock.patch.object(os, "sync", count(lambda: None)), \
                    mock.patch.object(shutil, "copytree", count(tree)):
                try:
                    work()
                except Cut:
                    over = False
            for _ in range(4):
                alive = len({(self.root / c / "file.txt").read_text()
                             .split()[-1] if (self.root / c / "file.txt").exists()
                             else None for c in ota.COMPONENTS}) == 1 \
                    and (self.root / "system/file.txt").exists()
                if watchdog(alive) in ("none", "keep"):
                    break
            yield {(self.root / c / "file.txt").read_text().split()[-1]
                   for c in ota.COMPONENTS}, self.mgr.current_version()
            if over:
                return
        self.fail("never finished")

    def test_plug_pulled_during_an_update(self):
        def now(alive):
            return ota.main(self.mgr, .01, lambda: alive, lambda: True,
                            lambda: None)

        def older(alive):
            """The watchdog of the cards written before 0.4."""
            if not self.mgr.load_state().get("pending_health"):
                return "none"
            return self.mgr.boot_health(alive)["action"]
        for watchdog in (now, older):
            seen = set()
            for texts, version in self.pull_the_plug(
                    lambda: self.update(), watchdog):
                self.assertEqual(len(texts), 1, texts)  # never a mixture
                # The number comes last: new code under the old number is
                # only updated once more, the contrary would stay.
                if version == "0.3.0" or watchdog is now:
                    self.assertEqual(texts, {"old"} if version == "0.2.0"
                                     else {"0.3.0"})
                seen.add(version)
            self.assertEqual(seen, {"0.2.0", "0.3.0"})

    def test_plug_pulled_while_going_back(self):
        def both():
            self.assertTrue(self.update()["ok"])
            self.mgr.rollback()
        for texts, _ in self.pull_the_plug(both, lambda alive: ota.main(
                self.mgr, .01, lambda: alive, lambda: True, lambda: None)):
            self.assertEqual(len(texts), 1, texts)

    def test_bad_checksum(self):
        self.files["https://x/bundle"] += b"x"
        self.assertFalse(self.update()["ok"])
        self.assertEqual(self.mgr.current_version(), "0.2.0")

    def test_signature_required_with_a_key(self):
        (self.base / "key.pem").write_text("key")
        self.assertFalse(self.update()["ok"])

    @unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
    def test_real_signature(self):
        def ssl(*args):
            subprocess.run(["openssl", *args], check=True,
                           capture_output=True, cwd=self.base)
        ssl("genpkey", "-algorithm", "ed25519", "-out", "private.pem")
        ssl("pkey", "-in", "private.pem", "-pubout", "-out", "key.pem")
        (self.base / "sums").write_bytes(self.files["https://x/sums"])
        ssl("pkeyutl", "-sign", "-inkey", "private.pem", "-rawin", "-in",
            "sums", "-out", "sig")
        self.files["https://x/sig"] = (self.base / "sig").read_bytes()
        self.releases[0]["assets"].append({
            "name": "SHA256SUMS.sig", "browser_download_url": "https://x/sig"})
        mine = (self.base / "key.pem").read_text()
        ssl("genpkey", "-algorithm", "ed25519", "-out", "b.pem")
        ssl("pkey", "-in", "b.pem", "-pubout", "-out", "key.pem")
        other = (self.base / "key.pem").read_text()
        self.assertEqual(self.update()["error"],
                         "signature verification failed")
        # While the key is being changed, both halves are in the file.
        (self.base / "key.pem").write_text(other + mine)
        self.assertTrue(self.update().get("signed"))

    @unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
    def test_no_release_that_boxes_refuse(self):
        root = self.base / "repo"
        for comp in ota.COMPONENTS:
            (root / comp).mkdir(parents=True)
        for name in ("system/ota.py", "system/__init__.py",
                     "tools/make_ota_bundle.py", "VERSION"):
            if (HERE.parent / name).exists():
                shutil.copy(HERE.parent / name, root / name)
        for name in ("a", "b"):
            subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519",
                            "-out", str(self.base / name)], check=True)
        (root / "system/files").mkdir()
        subprocess.run(["openssl", "pkey", "-in", str(self.base / "a"),
                        "-pubout", "-out",
                        str(root / "system/files/update-pubkey.pem")],
                       check=True)

        def build(key):
            return subprocess.run(
                [sys.executable, str(root / "tools/make_ota_bundle.py")],
                env={**os.environ, "PLUMETV_SIGNING_KEY":
                     str(self.base / key) if key else ""},
                capture_output=True).returncode
        self.assertEqual([build("a"), build("b")], [0, 1])
        (root / "dist/SHA256SUMS.sig").unlink()
        self.assertEqual(build(""), 1)

    def test_dead_interface_brings_the_old_version_back(self):
        self.assertTrue(self.update()["ok"])
        boots = []

        def boot():
            return ota.main(self.mgr, .05, lambda: False, lambda: True,
                            lambda: boots.append(1))
        self.assertEqual([boot(), boot(), boot()],
                         ["retry", "retry", "rollback"])
        self.assertEqual(self.mgr.current_version(), "0.2.0")
        self.assertEqual(len(boots), 3)

    def test_no_screen_is_not_a_failure(self):
        self.update()
        self.assertEqual(ota.main(self.mgr, .05, lambda: False,
                                  lambda: False), "no-display")

    def test_traversal_refused(self):
        evil = self.base / "evil.tar.gz"
        evil.write_bytes(make_bundle("1.0.0", [("../evil.txt", "x")]))
        with self.assertRaises(ValueError):
            ota.safe_extract(evil, self.base / "out")


class SessionTest(unittest.TestCase):
    """Real processes."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.screen, self.events = [], []
        self.agent = Agent(tmp.name, lambda: self.screen.append("free"),
                           lambda: self.screen.append("back"),
                           self.events.append)
        self.addCleanup(self.agent.stop)

    def test_program_end_gives_the_screen_back(self):
        self.agent.launch(["sh", "-c", "exit 3"], "gui")
        self.assertTrue(wait_for(lambda: self.events))
        self.assertEqual(self.events[0]["code"], 3)
        self.assertEqual(self.screen, ["free", "back"])

    def test_stop_kills_the_whole_family(self):
        with tempfile.NamedTemporaryFile("r") as out:
            self.agent.launch(["sh", "-c", f"trap '' TERM; sh -c 'trap \"\" "
                               f"TERM; echo $$ > {out.name}; sleep 60'"],
                              "gui")
            self.assertTrue(wait_for(lambda: Path(out.name).read_text()
                                     .strip()))
            child = int(Path(out.name).read_text())
        self.agent.handle({"cmd": "stop"})

        def gone():
            try:
                stat = Path(f"/proc/{child}/stat").read_text()
                return stat.rsplit(")", 1)[1].split()[0] == "Z"
            except OSError:
                return True
        self.assertTrue(wait_for(gone))
        self.assertTrue(wait_for(lambda: self.events))
        self.assertTrue(self.events[0]["stopped"])

    def test_music_leaves_the_interface(self):
        self.agent.launch(["sleep", "30"], "audio")
        self.agent.stop()
        self.assertEqual(self.screen, [])

    def test_missing_program(self):
        out = self.agent.launch(["/no/such/program"], "gui")
        self.assertFalse(out["ok"])
        self.assertEqual(self.screen, ["free", "back"])


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = demo_core("pi5")
        cls.ports = []
        cls.servers = [server.make_server(cls.core, ("127.0.0.1", 0), h)
                       for h in (server.TvHandler, server.RemoteHandler)]
        for srv in cls.servers:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            cls.ports.append(srv.server_address[1])

    @classmethod
    def tearDownClass(cls):
        for srv in cls.servers:
            srv.shutdown()
            srv.server_close()

    def ask(self, which, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.ports[which],
                                          timeout=10)
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
        conn.request("POST" if body is not None else "GET", path,
                     json.dumps(body) if body is not None else None, headers)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp, data

    def test_tv_api_is_closed_to_web_pages(self):
        ok, _ = self.ask(0, "/api/boot", X_PlumeTV="1")
        self.assertEqual(ok.status, 200)
        for bad in ({}, {"X_PlumeTV": "1", "Host": "evil.example"},
                    {"X_PlumeTV": "1", "Sec_Fetch_Site": "cross-site"}):
            resp, _ = self.ask(0, "/api/boot", **bad)
            self.assertEqual(resp.status, 403, bad)

    def test_static_files_stay_in_the_shell(self):
        self.assertEqual(self.ask(0, "/index.html")[0].status, 200)
        for path in ("/../VERSION", "/..%2fVERSION", "/../system/core.py"):
            self.assertEqual(self.ask(0, path)[0].status, 404, path)

    def test_phone_pairing(self):
        with mock.patch.object(server.time, "sleep"):
            self.assertEqual(self.ask(1, "/api/key", {"key": "up"})[0]
                             .status, 401)
            wrong = "000000" if self.core.pair_code != "000000" else "1"
            first = self.core.pair_code
            for _ in range(5):
                self.assertEqual(self.ask(1, "/api/pair", {"code": wrong})[0]
                                 .status, 403)
            self.assertNotEqual(self.core.pair_code, first)
            resp, _ = self.ask(1, "/api/pair", {"code": self.core.pair_code})
        self.assertEqual(resp.status, 200)
        cookie = resp.headers["Set-Cookie"].split(";")[0]
        resp, _ = self.ask(1, "/api/key", {"key": "up"}, Cookie=cookie)
        self.assertEqual(resp.status, 200)
        self.assertEqual(self.core.events[-1]["key"], "up")
        # A text field on the TV opens the keyboard of the phone.
        self.assertEqual(self.ask(1, "/api/typing")[0].status, 401)
        self.assertEqual(self.ask(1, "/api/typing", Cookie=cookie)[1], b"{}")
        out = self.core.action("typing", {"title": "Serveur"})
        self.assertIn(":8090", out["phone"])
        self.assertIn(b"Serveur", self.ask(1, "/api/typing",
                                           Cookie=cookie)[1])
        self.ask(1, "/api/text", {"text": "nas", "enter": True},
                 Cookie=cookie)
        self.assertTrue(self.core.events[-1]["enter"])
        self.core.action("typing", {})
        self.assertEqual(self.ask(1, "/api/typing", Cookie=cookie)[1], b"{}")
        resp, _ = self.ask(1, "/api/key", {"key": "reboot"}, Cookie=cookie)
        self.assertEqual(resp.status, 400)


try:
    import evdev
except ImportError:
    evdev = None


@unittest.skipUnless(evdev, "evdev not installed")
class InputsTest(unittest.TestCase):
    def setUp(self):
        from system import inputs
        self.mod, self.sent = inputs, []
        test = self

        class Output:
            def __init__(self, *_, **__):
                pass

            def write(self, kind, code, value):
                test.sent.append((kind, code, value))

            def syn(self):
                pass
        patch = mock.patch.object(inputs.evdev, "UInput", Output)
        patch.start()
        self.addCleanup(patch.stop)
        self.core = demo_core("pi5")
        self.inputs = inputs.Inputs(self.core)

    def pad(self, code, value):
        e = self.mod.e
        self.inputs.on_pad(mock.Mock(path="/dev/x"), mock.Mock(
            type=e.EV_KEY, code=code, value=value))

    def test_ok_can_be_held(self):
        """The interface hears the press and the release apart."""
        self.core.running = self.core.overlay = None
        ok, name = self.mod.KEYS["ok"], "ok"
        keys = lambda: [s for s in self.sent if ok in s]  # noqa: E731
        self.inputs.hold(name, True)
        down = len(keys())
        self.inputs.hold(name, False)
        self.assertEqual((down, len(keys())), (1, 2))
        self.inputs.hold(name, True)
        self.inputs.let_go()  # the remote disappears: never left down
        self.assertEqual(len(keys()), 4)

    def test_pad_buttons_are_keys(self):
        e = self.mod.e
        self.pad(e.BTN_SOUTH, 1)
        self.pad(e.BTN_SOUTH, 0)
        self.assertEqual(self.sent, [(e.EV_KEY, e.KEY_ENTER, 1),
                                     (e.EV_KEY, e.KEY_ENTER, 0)])

    def test_long_back_goes_home(self):
        self.pad(self.mod.e.BTN_EAST, 1)
        self.inputs.held["back"][0] -= 2
        self.inputs.held["back"][1] = 0
        self.inputs.repeat()
        self.assertEqual(self.core.events[-1]["type"], "home")

    def test_pointer_mode_moves_the_mouse(self):
        e = self.mod.e
        self.inputs.set_mode("pointer")
        self.inputs.tap("right")
        self.assertEqual(self.sent[0][:2], (e.EV_REL, e.REL_X))

    def test_games_own_the_pad(self):
        self.inputs.set_mode("keys", game=True)
        self.pad(self.mod.e.BTN_SOUTH, 1)
        self.assertEqual(self.sent, [])

    def remote(self, code, value=1):
        self.inputs.on_key(mock.Mock(type=self.mod.e.EV_KEY, code=code,
                                     value=value), "remote")

    def test_app_keys_replace_remote_keys(self):
        """Kodi goes back with Backspace and has its own menu."""
        e = self.mod.e
        app = self.core.store.catalog["kodi"]["install"]
        self.core.running = {"kind": "gui"}
        self.inputs.set_mode(app["input"], remap=app["remote"])
        self.sent.clear()
        self.assertTrue(self.inputs.translated)
        self.remote(e.KEY_ESC)
        self.remote(e.KEY_UP)
        self.remote(e.KEY_MENU)
        self.assertEqual([c for _, c, v in self.sent if v],
                         [e.KEY_BACKSPACE, e.KEY_UP, e.KEY_C])

    def test_menu_switches_to_the_pointer_and_back(self):
        e = self.mod.e
        self.core.running = {"kind": "web"}
        self.inputs.set_mode("keys", web=True)
        self.inputs.tap("menu")
        self.assertEqual(self.inputs.mode, "pointer")
        self.assertIn((e.EV_KEY, e.KEY_F13, 1), self.sent)
        self.inputs.tap("menu")
        self.assertEqual(self.inputs.mode, "keys")
        self.assertIn((e.EV_KEY, e.KEY_F14, 1), self.sent)

    def overlay(self, kind="gui"):
        self.told = []

        def session(message, timeout=6, name="session.sock"):
            self.told.append(message)
            return {"ok": True}
        self.core.session = session
        self.core.inputs = self.inputs
        self.core.running = {"kind": kind, "title": "App"}

    def test_quick_menu_then_keyboard(self):
        e = self.mod.e
        self.overlay()
        self.inputs.set_mode("pointer")
        self.inputs.tap("menu")
        self.assertEqual(self.told[-1]["view"], "menu")
        self.sent.clear()
        self.inputs.tap("right")  # drives the menu, not the pointer
        self.assertEqual(self.told[-1], {"cmd": "key", "name": "right"})
        self.assertEqual(self.sent, [])
        self.core.overlay_event({"event": "choose", "id": "keyboard"})
        self.assertEqual(self.core.overlay, "keyboard")
        self.assertEqual(len(self.told[-1]["layout"][0]), 10)
        self.core.overlay_event({"event": "type", "text": "a"})
        self.core.overlay_event({"event": "press", "keys": "enter"})
        self.assertEqual([c for _, c, v in self.sent if v],
                         [e.KEY_A, e.KEY_ENTER])
        self.core.overlay_event({"event": "closed"})
        self.assertIsNone(self.core.overlay)

    def test_a_remote_that_says_it_is_a_keyboard(self):
        e = self.mod.e
        self.overlay()
        pressed = [e.KEY_F10]
        device = mock.Mock(ours=False, active_keys=lambda: pressed)
        self.inputs.open = {"x": (device, "keyboard")}

        def key(code):
            for value in (1, 0):
                self.inputs.on_key(mock.Mock(type=e.EV_KEY, code=code,
                                             value=value), "keyboard")
        self.assertTrue(self.core.show_overlay("menu"))
        device.grab.assert_not_called()  # the program sees the release
        pressed.clear()
        self.assertTrue(self.inputs.pending)
        self.inputs.regrab()
        device.grab.assert_called_once()
        key(e.KEY_RIGHT)
        self.assertEqual(self.told[-1], {"cmd": "key", "name": "right"})
        self.sent.clear()
        key(e.KEY_B)  # typing still works
        key(e.KEY_SPACE)
        self.assertEqual([c for _, c, v in self.sent if v],
                         [e.KEY_B, e.KEY_SPACE])
        self.core.close_overlay()
        device.ungrab.assert_called_once()

    def test_keyboard_opens_only_for_a_remote(self):
        self.overlay()
        self.core.overlay_event({"event": "field"})
        self.assertIsNone(self.core.overlay)
        self.inputs.tap("ok")
        self.core.overlay_event({"event": "field"})
        self.assertEqual(self.core.overlay, "keyboard")

    def test_pad_leaves_a_game_only_through_guide(self):
        self.overlay("game")
        self.inputs.set_mode("keys", game=True)
        self.assertTrue(self.inputs.pad_free)
        self.pad(self.mod.e.BTN_MODE, 1)
        self.assertEqual(self.core.overlay, "menu")
        self.assertFalse(self.inputs.pad_free)

    def test_first_start_with_only_a_phone(self):
        from system import device
        core = demo_core("pi5", new=True)
        core.inputs = self.mod.Inputs(core)
        calls = []
        with mock.patch.object(device, "hotspot_start", lambda **k: (
                calls.append(k), True)[1]), \
                mock.patch.object(device, "hotspot_stop",
                                  lambda: calls.append("stop")), \
                mock.patch.object(device, "bt_input_nearby", lambda: ""), \
                mock.patch.object(server, "serve_captive"):
            core.last_beat = core.contact_at = 1
            core.tick()
            self.assertTrue(wait_for(lambda: core.hotspot))
            hero = core.screen("welcome")["hero"]
            self.assertIn(core.hotspot["password"], hero["text"])
            self.assertIn(device.HOTSPOT_IP, core.remote_url())
            core.last_phone = True
            core.inputs.tap("down")
            self.assertNotIn("hero", core.screen("welcome"))
            # A wrong password brings our network back for the phone.
            self.assertTrue(core.action("wifi_join", {
                "ssid": "Maison", "value": "no"})["error"])
            self.assertTrue(core.hotspot)
            out = core.action("wifi_join", {"ssid": "Maison",
                                            "value": "secret"})
            self.assertEqual(out["goto"], "welcome/apps")
            self.assertIsNone(core.hotspot)
            self.assertIn(core.pair_code,
                          core.screen("welcome/apps")["subtitle"])

    def test_wifi_connection(self):
        from system import device
        real = importlib.util.spec_from_file_location("dev", device.__file__)
        dev = importlib.util.module_from_spec(real)
        real.loader.exec_module(dev)
        calls, lists = [], ["", "Autre:WPA2\n", "Livebox:WPA2 WPA3\n"]

        def run(cmd, *a, **k):
            calls.append(cmd)
            if "list" in cmd:
                return True, lists.pop(0) if len(lists) > 1 else lists[0]
            return answer(cmd)
        dev.run = run
        with mock.patch("time.sleep"), mock.patch("builtins.print"):
            # Our own Wi-Fi just stopped: the list needs a moment.
            answer = lambda cmd: (True, "")  # noqa: E731
            self.assertTrue(dev.wifi_connect("Livebox", "ABCDEF12")[0])
            added = next(c for c in calls if "add" in c)
            self.assertEqual(added[added.index("wifi-sec.key-mgmt") + 1],
                             "wpa-psk")
            self.assertEqual(added[-2:], ["wifi-sec.pmf", "disable"])
            # Refused with WPA2: WPA3 is tried, then the reason is told.
            calls.clear()
            answer = lambda cmd: (  # noqa: E731
                "up" not in cmd, "Passwords or encryption keys are required"
                if not any("sae" in c for c in calls)
                else "The Wi-Fi network could not be found.")
            ok, out = dev.wifi_connect("Livebox", "ABCDEF12")
            self.assertEqual([ok, dev.wifi_reason(out)], [False, "refused"])
            self.assertTrue(any("sae" in c for c in calls))
            answer = lambda cmd: ("up" not in cmd,  # noqa: E731
                                  "The Wi-Fi network could not be found")
            self.assertEqual(dev.wifi_reason(
                dev.wifi_connect("Livebox", "ABCDEF12")[1]), "refused")
            self.assertEqual(dev.wifi_reason(
                dev.wifi_connect("Livebox", "short")[1]), "refused")
            lists[:] = [""]
            self.assertEqual(dev.wifi_reason(
                dev.wifi_connect("Loin", "ABCDEF12")[1]), "missing")
        self.assertEqual(dev.wifi_profiles("", ""), [[]])

    def test_bluetooth_remote_pairs_alone(self):
        from system import device
        core = demo_core("pi5", new=True)
        core.inputs = self.mod.Inputs(core)
        paired = []
        with mock.patch.object(device, "bt_input_nearby", lambda: "AA"), \
                mock.patch.object(device, "bt_pair", lambda mac: (
                    paired.append(mac), (True, ""))[1]), \
                mock.patch.object(device, "network_status", lambda: [1]):
            core.first_contact()
        self.assertEqual(paired, ["AA"])

    def test_every_app_key_exists(self):
        for app in self.core.store.catalog.values():
            for keys in app["install"].get("remote", {}).values():
                self.assertTrue(self.mod.combo(keys), app["id"])

    def test_accents_are_typed(self):
        e = self.mod.e
        self.inputs.type_text("éA")
        self.assertEqual([c for _, c, v in self.sent if v],
                         [e.KEY_E, e.KEY_LEFTSHIFT, e.KEY_A])


if __name__ == "__main__":
    unittest.main()
