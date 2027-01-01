#!/usr/bin/env python3
"""Run the real core on this computer against the pretend network.

  python3 tests/demo_server.py [model] [--new] [--port 8080]

Programs are recorded instead of launched. Used by the interface tests.
"""
import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fakenet  # noqa: E402
from system import device, player  # noqa: E402
from system.core import Core  # noqa: E402
from system.server import TvHandler, make_server  # noqa: E402

WIFI = [{"active": False, "ssid": "Maison", "signal": 82, "secure": True},
        {"active": False, "ssid": "Café du coin", "signal": 41,
         "secure": False}]


def demo_core(model="pi5", new=False, data_dir=None, language="fr"):
    device.run = lambda *a, **k: (False, "demo")
    device.wifi_scan = lambda: [dict(n) for n in WIFI]
    device.wifi_connect = lambda ssid, pw="": (
        pw == "secret" or ssid != "Maison",
        "Error: Secrets were required, but not provided")
    device.network_status = lambda: [] if new else [
        {"type": "wifi", "name": "Maison"}]
    device.lan_address = lambda: "192.168.1.42"
    device.audio_sinks = lambda: [{"id": 1, "name": "hdmi", "label": "HDMI"}]
    device.display_modes = lambda: ["1920x1080", "1280x720"]
    core = Core(data_dir=data_dir or tempfile.mkdtemp(prefix="plumetv-"),
                model=model, opener=fakenet.opener,
                home=tempfile.mkdtemp(prefix="plumetv-home-"))
    core.launched = []
    player.Jellyfin.look = staticmethod(lambda address: [])
    core.tube.warm = lambda: None
    core.tube.ask = lambda do, value="": [
        {"id": f"demo-video{n}", "title": f"{value} {n + 1}",
         "channel": "PlumeTV", "duration": 300 + n} for n in range(8)
        ] if do == "search" else {"url": "https://v.test/1", "audio": "",
                                  "agent": ""}
    core.run_dir = Path(tempfile.mkdtemp(prefix="plumetv-run-"))

    def session(message, timeout=6, name="session.sock"):
        if name != "session.sock":
            return {"ok": False}
        core.launched.append(message)
        return {"ok": True, "token": len(core.launched)}
    core.session = session
    core.store.apt = lambda packages, *a: (core.launched.append(
        {"apt": packages}), (True, ""))[1]
    if not new:
        core.state.onboarded = True
        core.state.settings.update(language=language, country="FR",
                                   timezone="Europe/Paris")
        core.state.data["playlists"] = [{"name": "Démo",
                                         "url": "http://tv.test/a.m3u"}]
        core.load_channels()
        core.do_weather_place("Paris")
        core.weather()
        core.state.set_secret("jellyfin", {"base": "http://jelly.test:8096",
                                           "token": "t", "user": "u1"})
        base = "http://jelly.test:8096/Items/f%d/Images/Primary"
        core.state.profile["continue"] = [
            {"key": f"jellyfin:f{n}", "title": fakenet.FILMS[n][0],
             "image": base % n, "app": "jellyfin", "url":
             "http://jelly.test:8096/v", "position": 1500 + n * 900,
             "duration": 6000} for n in range(4)]
        core.state.profile["favorites"] = [
            f"tv:{c['id']}" for c in core.channels[:5]]
        for app in ("netflix-web", "youtube-web", "spotify-web",
                    "disney-plus-web", "arte-web", "france-tv-web",
                    "prime-video-web", "kodi", "deezer-web"):
            if app in core.store.catalog and \
                    model in core.store.catalog[app]["models"]:
                core.store.registry[app] = {"version": "1"}
        core.state.profile["order"] = [
            "netflix-web", "youtube-web", "disney-plus-web",
            "prime-video-web", "spotify-web", "arte-web", "iptv"]
        core.state.save()
    return core


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model", nargs="?", default="pi5")
    parser.add_argument("--new", action="store_true")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    demo = demo_core(args.model, args.new)
    if not args.new:
        demo.ideas.refresh()
    make_server(demo, ("127.0.0.1", args.port), TvHandler).serve_forever()
