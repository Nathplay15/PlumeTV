#!/usr/bin/env python3
"""PlumeTV core: the one service that makes the interface real.

  127.0.0.1:8080  interface files + JSON API (loopback only)
  0.0.0.0:8090    phone remote, paired with a code shown on the TV

Runs as root because it installs packages, joins Wi-Fi networks and
mounts drives; the interface, the browser and the player all run as
the unprivileged "plumetv" user (system/session.py).
"""
import collections
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from system import (content, device, live, ota, panel, player,  # noqa: E402
                    screens)
from system.actions import Actions, compile_gently  # noqa: E402
from system.extras import Extras  # noqa: E402
from system.tube import Tube, is_page  # noqa: E402
from system.state import MODELS, State  # noqa: E402
from system.store import Store  # noqa: E402

RUN = Path(player.RUNTIME)


class Core(Actions, Extras):
    def __init__(self, data_dir="/var/lib/plumetv", root=None, model=None,
                 opener=None, home="/home/plumetv"):
        root = root or Path(__file__).resolve().parent.parent
        self.state = State(data_dir, root, model)
        self.store = Store(root, data_dir, self.state.model)
        if not self.store.registry:
            for app_id in ("iptv", "jellyfin", "youtube-lite", "radio",
                           "music", "photos", "usb-files", "meteo"):
                if app_id in self.store.catalog:
                    self.store.registry[app_id] = {"version": "1.0.0"}
            self.store._save()
        self.home = Path(home)
        self.run_dir = RUN
        self.overlay = None          # None | "menu" | "keyboard"
        self.hotspot = None          # {"ssid", "password"} during set-up
        self.last_phone = False      # set up with a phone
        self.active_at = time.time()  # last use of the box
        self.minute_at = 0
        self.contact_at = time.time() + 25
        self.opener = opener or urllib.request.urlopen
        self.http = player.Http(self.opener)
        self.ota = ota.OtaManager(root=root,
                                  state_dir=Path(data_dir) / "ota")
        self.guide = live.Guide(Path(data_dir) / "guide.db")
        self.channels = []
        self.drafts, self.games, self.downloads = {}, {}, {}
        self.jobs = {}
        self.links = {}       # codes waiting to be accepted on a phone
        self.jelly_found = (0, [])
        self.in_a_row = 0            # episodes without a key press
        self.leaving = None          # just stopped, may still report
        self.running = None          # {"id", "kind", "input", ...}
        self.now_playing = None      # background audio
        self.last_answer = None
        self.last_beat = 0
        self.inputs = None
        self.panel = panel.Panel(self)
        self.sleep_at = 0
        self.wifi_cache, self.bt_cache, self.modes_cache = [], [], []
        self._weather = (0, None)
        self._cache = {}
        self.gear = None       # speed of the processor
        self.typing = None     # what the TV asks to type, for the phone
        self.tube = Tube(self.state.dir / "bin",
                         720 if self.state.light else 1080,
                         idle=90 if self.state.model == "zero" else 900)
        self._drives = (0, [])
        self.events = collections.deque(maxlen=80)
        self.event_id = 0
        self.wake = threading.Condition()
        self.pair_code = "".join(str(b % 10) for b in os.urandom(6))
        self.start_extras()

    # -- events to the interface ------------------------------------
    def emit(self, kind, **data):
        if kind == "home":
            self.typing = None
        with self.wake:
            self.event_id += 1
            self.events.append({"id": self.event_id, "type": kind, **data})
            self.wake.notify_all()

    def wait_events(self, since, timeout=25):
        end = time.time() + timeout
        with self.wake:
            if since > self.event_id:  # the core restarted
                since = 0
            while True:
                found = [e for e in self.events if e["id"] > since]
                left = end - time.time()
                if found or left <= 0:
                    return {"last": self.event_id, "events": found}
                self.wake.wait(left)

    def toast(self, text, icon="about"):
        self.emit("toast", text=text, icon=icon)

    # -- helpers used by the built-in apps ---------------------------
    @staticmethod
    def which(name):
        return shutil.which(name)

    def app_name(self, app_id):
        key = "app_" + app_id.replace("-", "_")
        strings = self.state.strings()
        return strings.get(key) or self.store.catalog.get(
            app_id, {}).get("name", app_id)

    def is_installed(self, app_id):
        return app_id in self.store.registry

    def drives(self):
        stamp, found = self._drives
        if time.time() - stamp > 3:
            found = device.mount_drives()
            self._drives = (time.time(), found)
        return found

    def nas_mounts(self):
        base = device.MEDIA
        return [{"name": p.name[4:] if p.name.startswith("nas-") else p.name,
                 "path": str(p)} for p in (base.iterdir() if base.is_dir()
                                           else [])
                if os.path.ismount(p) and str(p) not in
                {d["path"] for d in self.drives()}]

    def media_roots(self):
        roots = [d["path"] for d in self.drives()]
        roots += [m["path"] for m in self.nas_mounts()]
        return [*roots, str(self.state.dir / "media")]

    def media_path(self, text):
        path = Path(text).resolve()
        if not any(path.is_relative_to(Path(r).resolve())
                   for r in self.media_roots()) or not path.exists():
            raise ValueError("path not allowed")
        return path

    def cached(self, key, seconds, make):
        stamp, value = self._cache.get(key, (0, None))
        if time.time() - stamp > seconds:
            value = make()
            if len(self._cache) > 100:
                self._cache.clear()
            self._cache[key] = (time.time(), value)
        return value

    def podcast(self, url):
        if not url.startswith(("http://", "https://")):
            raise ValueError("bad feed")
        return self.cached(f"feed:{url}", 900, lambda: content.parse_feed(
            content.fetch_text(self.opener, url)))

    def youtube_tool(self):
        fresh = self.state.dir / "bin/yt-dlp"
        return str(fresh) if fresh.exists() else "yt-dlp"

    def youtube_search(self, text, remember=True):
        def search():
            entries = self.tube.ask("search", text)
            for e in entries:
                secs = int(e.get("duration") or 0)
                e["length"] = f"{secs // 60}:{secs % 60:02d}" if secs else ""
            return [e for e in entries if re.fullmatch(
                r"[\w-]{11}", e.get("id") or "")]
        if remember:
            history = self.state.data.setdefault("yt_history", [])
            if text in history:
                history.remove(text)
            history.insert(0, text)
            del history[10:]
            self.state.save()
        return self.cached(f"yt:{text}", 600, search)

    def weather(self):
        place = self.state.settings["weatherPlace"]
        if not place:
            return None
        stamp, data = self._weather
        if time.time() - stamp > 1200:
            try:
                data = self.http.json(
                    "https://api.open-meteo.com/v1/forecast?"
                    f"latitude={place['lat']}&longitude={place['lon']}"
                    "&current=temperature_2m,weather_code,is_day"
                    "&hourly=temperature_2m,weather_code&daily=weather_code,"
                    "temperature_2m_max,temperature_2m_min&timezone=auto",
                    timeout=8)
            except (OSError, ValueError):
                stamp = time.time() - 1080  # retry in two minutes
            self._weather = (max(stamp, time.time() - 1080)
                             if data is None else time.time(), data)
        return data

    def day_name(self, iso):
        names = self.state.t("weekdays").split(",")
        return names[datetime.fromisoformat(iso).weekday() % len(names)]

    @staticmethod
    def clock_left(seconds):
        seconds = max(0, int(seconds))
        return f"{seconds // 60}:{seconds % 60:02d}"

    def wanted_text(self):
        """The text field open on the TV, for the phone page."""
        if self.running:
            return {"title": self.running.get("title") or "PlumeTV",
                    "secret": False, "digits": False,
                    "id": self.running["token"], "app": True} \
                if self.overlay == "keyboard" else None
        if self.typing and time.time() - self.typing["id"] > 600:
            self.typing = None
        return self.typing

    def remote_url(self):
        host = device.HOTSPOT_IP if self.hotspot else device.lan_address()
        return f"http://{host}:8090/?c={self.pair_code}" if host else ""

    @staticmethod
    def lan_prefix():
        """Start of an address of this home: less to type."""
        return (device.lan_address().rpartition(".")[0]
                or "192.168.1") + "."

    def jellyfin_servers(self):
        when, found = self.jelly_found
        if time.time() - when > 20:
            # A server in a container does not hear the call: look for it.
            found = player.Jellyfin.discover() or player.Jellyfin.look(
                device.lan_address())
            self.jelly_found = (time.time(), found)
        return found

    # -- first start without anything plugged in ----------------------
    def waiting_for_remote(self):
        return bool(self.inputs) and not self.inputs.seen

    def first_contact(self):
        """Nobody pressed a key yet: the TV may not forward its remote.
        Offer our own Wi-Fi to phones and accept a Bluetooth remote."""
        if not self.wifi_cache:
            self.wifi_cache = device.wifi_scan()
        if self.waiting_for_remote() and not self.hotspot and \
                not device.network_status():
            self.start_hotspot()
        while self.waiting_for_remote() and not self.state.onboarded:
            mac = device.bt_input_nearby()
            if mac and self.waiting_for_remote():
                ok, _ = device.bt_pair(mac)
                if ok:
                    self.toast(self.state.t("remote_paired"), "controllers")
                    return
            time.sleep(3)

    def start_hotspot(self):
        from system.server import serve_captive
        spot = {"ssid": f"PlumeTV-{os.urandom(2).hex().upper()}",
                "password": f"{int.from_bytes(os.urandom(4)) % 10**8:08d}"}
        if device.hotspot_start(**spot):
            self.hotspot = spot
            serve_captive(self)
            self.emit("refresh")

    def stop_hotspot(self):
        if self.hotspot:
            self.hotspot = None
            device.hotspot_stop()

    # -- session (player, browser) -----------------------------------
    def session(self, message, timeout=6, name="session.sock"):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                s.connect(str(self.run_dir / name))
                s.sendall(json.dumps(message).encode() + b"\n")
                return json.loads(s.makefile().readline() or "{}")
        except (OSError, ValueError) as exc:
            return {"ok": False, "error": str(exc)}

    # -- keyboard and quick menu above an app (system/overlay.py) -----
    def show_overlay(self, view):
        """True when it is on screen."""
        run, t = self.running, self.state.t
        if not run or run["kind"] == "player" or not self.inputs:
            return False
        message = {"cmd": "show", "view": view}
        if view == "menu":
            pointing = self.inputs.mode == "pointer"
            message.update(title=run["title"], choices=[
                {"id": "keyboard", "title": t("keyboard"), "icon": "edit"},
                {"id": "mode", "icon": "controllers" if pointing else "link",
                 "title": t("mode_buttons" if pointing else "mode_pointer")},
                {"id": "home", "title": t("home"), "icon": "home"}])
        else:
            boards = json.loads((self.state.root / "shell/keyboards.json")
                                .read_text("utf-8"))
            layouts = boards["layouts"]
            message.update(symbols=boards["symbols"], layout=layouts.get(
                self.state.settings["language"], layouts["en"]))
        if not self.session(message, 2, "overlay.sock").get("ok"):
            return False
        self.overlay = view
        self.inputs.overlay_changed()
        return True

    def overlay_key(self, name):
        if not self.session({"cmd": "key", "name": name}, 2,
                            "overlay.sock").get("ok"):
            self.close_overlay()

    def close_overlay(self):
        self.overlay = None
        if self.inputs:
            self.inputs.overlay_changed()

    def overlay_event(self, event):
        kind, inputs = event.get("event"), self.inputs
        if not inputs or not self.running:
            return
        if kind == "closed":
            self.close_overlay()
        elif kind == "type":
            inputs.type_text(str(event["text"]))
        elif kind == "press":
            inputs.press_combo(str(event["keys"]))
        elif kind == "field":
            # The user selected a text field without a real keyboard.
            if not self.overlay and self.running["kind"] == "gui" and \
                    time.monotonic() - inputs.last_remote < 3:
                self.show_overlay("keyboard")
        elif kind == "choose":
            self.close_overlay()
            choice = event.get("id")
            if choice == "keyboard":
                self.show_overlay("keyboard")
            elif choice == "mode":
                inputs.toggle_pointer()
            elif choice == "home":
                inputs.system_key("home")

    def launch(self, argv, kind, app_id, title="", keys="keys", entry=None,
               remote=None):
        """Start something full screen in the TV session."""
        self.stop_running()
        self.spotify.pause()
        audio = kind == "audio"
        reply = self.session({"cmd": "launch", "argv": argv, "kind": kind})
        if not reply.get("ok"):
            return {"toast": self.state.t("cannot_start") + " "
                    + reply.get("error", ""), "error": True}
        info = {"token": reply.get("token"), "id": app_id, "kind": kind,
                "title": title, "entry": entry or {}, "since": time.time()}
        if audio:
            self.now_playing = info
        else:
            self.running = info
            if self.inputs:
                self.inputs.set_mode(keys, kind == "game", kind == "web",
                                     remote)
            if kind == "player":
                self.panel.begin(info)
        return {"reload": audio, "toast": f"♪ {title}" if audio else None}

    def stop_running(self):
        if self.running or self.now_playing:
            self.leaving = self.running or self.now_playing
            self.session({"cmd": "stop"})
        self.running = self.now_playing = None
        if self.overlay:
            self.session({"cmd": "hide"}, 2, "overlay.sock")
            self.overlay = None
        if self.inputs:
            self.inputs.set_mode("keys")

    def session_event(self, event):
        """The session agent reports the end of a program."""
        if event.get("picture"):
            info = self.running
            if info and info["token"] == event.get("token"):
                entry = info["entry"]
                self.mark("film until its first picture (" + " ".join(filter(
                    None, (entry.get("app"), entry.get("engine")))) + ")",
                          float(event["picture"]))
            return
        if event.get("alive"):  # a plug can be pulled out at any time
            info = self.running
            if info and info["token"] == event.get("token"):
                self.keep_place(info, event, over=False)
            return
        left = self.leaving
        if left and left["token"] == event.get("token"):
            self.leaving = None  # stopped by us: only the place is kept
            self.keep_place(left, event)
        for slot in ("running", "now_playing"):
            info = getattr(self, slot)
            if not info or info["token"] != event.get("token"):
                continue
            entry = info["entry"]
            self.keep_place(info, event)
            blank = event.get("blank")  # it ran, nothing on the screen
            quick = blank or time.time() - info["since"] < 12
            if event.get("code") and quick and entry.get("yt"):
                self.tube.doubt()  # another way at the next try
            again = entry.get("again") and (
                info["kind"] == "player" or entry.get("yt"))
            if entry.get("retry") == "blank" and not blank and \
                    event.get("shown"):  # the player that suits this board
                self.state.data["engine"] = entry["engine"]
                self.state.save()
            if event.get("code") and quick and not event.get("stopped"):
                if again and not entry.get("retry"):
                    # Once more, the other way: converted by the server.
                    setattr(self, slot, None)
                    self.spawn("retry", self.play_again, entry,
                               "blank" if blank else True)
                    return
                self.toast(self.state.t("playback_failed" if info["kind"] in (
                    "player", "audio") else "cannot_start"), "warning")
            if self.finished(info, event):
                self.spawn("next", self.play_next, entry)
            setattr(self, slot, None)
            if slot == "running" and self.overlay:
                self.session({"cmd": "hide"}, 2, "overlay.sock")
                self.overlay = None
            if slot == "running" and self.inputs:
                self.inputs.set_mode("keys")
            self.emit("refresh")

    def finished(self, info, event):
        """Seen to the end, and somebody is still there."""
        here, length = event.get("position") or 0, event.get("duration") or 0
        if self.active_at > info["since"] + 5:
            self.in_a_row = 0
        return info["entry"].get("series") and not event.get("stopped") \
            and self.state.settings["nextEpisode"] and length > 60 \
            and here > length - max(15, length * .03) and self.in_a_row < 3 \
            and not self.state.time_over

    def play_next(self, entry, now=False):
        """now: asked for with the remote, during the film."""
        app, _, film = entry["key"].partition(":")
        client = content.server_client(self, app)
        try:
            it = client.after(entry["series"], film)
        except (OSError, ValueError, KeyError) as exc:
            print(f"next: {exc}", file=sys.stderr)
            return
        if not it:
            return
        title = content.media_item(self, client, it)["title"]
        if now:
            self.stop_running()
        else:
            self.toast(self.state.t("next_soon", title=title), "next")
            began = time.time()
            time.sleep(6)
            if self.active_at > began or self.running:
                return  # a key was pressed: stay here
            self.in_a_row += 1
        active = self.active_at
        out = self.action("play", {
            "url": client.address(it), "title": title, "app": app,
            "key": f"{app}:{it['Id']}", "image": client.poster(it)})
        self.active_at = active  # nobody pressed anything
        if out.get("error"):
            self.toast(out["toast"], "warning")

    def keep_place(self, info, event, over=True):
        entry, here = info["entry"], event.get("position") or 0
        if entry.get("key") and not entry.get("live"):
            self.state.remember_position({k: v for k, v in entry.items()
                                          if k != "again"}, here,
                                         event.get("duration") or 0)
        app, _, film = entry.get("key", "").partition(":")
        if film and app in ("jellyfin", "plex") and not entry.get("audio"):
            self.spawn(f"stopped-{info['token']}", self.tell_server, app,
                       film, entry, here, over, event.get("duration") or 0)

    def tell_server(self, app, film, entry, position, over=True, length=0):
        try:
            content.server_client(self, app).stopped(
                film, entry.get("session", ""), position, over, length)
        except (OSError, ValueError, AttributeError) as exc:
            print(f"{app}: {exc}", file=sys.stderr)

    def play_again(self, entry, why=True):
        """Converted by the server, and with the other player."""
        out = self.action("play", {
            **entry["again"], "retry": why,
            "engine": "mpv" if entry.get("engine") == "vlc" else "vlc"})
        if out.get("error"):
            self.toast(out["toast"], "warning")
            self.emit("refresh")

    # -- live TV ------------------------------------------------------
    def first_channels(self, wait=300):
        """The box starts before the network: the known channels at
        once, then the new ones and the guide when it is there."""
        if not device.network_status():
            self.load_channels(guide=False)
            end = time.monotonic() + wait
            while not device.network_status() and time.monotonic() < end:
                time.sleep(2)
        self.load_channels()

    def load_channels(self, guide=True):
        channels, guides = [], []
        for n, plist in enumerate(self.state.data.get("playlists", [])):
            cache = self.state.dir / f"playlist-{n}.m3u"
            try:
                if plist["url"].startswith(("http://", "https://")):
                    text = content.fetch_text(self.opener, plist["url"])
                else:
                    text = self.media_path(plist["url"]).read_text(
                        "utf-8", "replace")
                if "#EXTM3U" not in text[:200] and "#EXTINF" not in text:
                    raise ValueError("not a playlist")
                cache.write_text(text, encoding="utf-8")
            except (OSError, ValueError):
                if not cache.exists():
                    continue
                text = cache.read_text(encoding="utf-8")
            found, url = live.parse_m3u(text)
            channels += [c for c in found if player.valid_url(c["url"])]
            if url:
                guides.append(url)
        if self.state.data.get("freeTv", True):
            channels += live.free_channels(
                self.state.root / "catalog/channels.json",
                self.state.settings["country"],
                self.state.settings["language"], self.state.t("free_channels"))
        seen = set()
        for c in channels:  # stable unique ids for favourites
            while c["id"] in seen:
                c["id"] += "+"
            seen.add(c["id"])
        self.channels = channels
        self.emit("refresh")
        guides = [self.state.data["guide"]] if self.state.data.get(
            "guide") else guides
        if guide and guides:
            wanted = {c["tvg"] for c in channels if c["tvg"]}
            try:
                req = urllib.request.Request(
                    guides[0], headers={"User-Agent": "PlumeTV"})
                with self.opener(req, timeout=60) as resp:
                    self.guide.load(resp, wanted)
                self.emit("refresh")
            except Exception as exc:  # a broken guide never breaks TV
                print(f"guide: {exc}", file=sys.stderr)

    # -- background work ----------------------------------------------
    def spawn(self, name, target, *args):
        if name in self.jobs:
            return False
        self.jobs[name] = True

        def work():
            try:
                target(*args)
            except Exception as exc:
                print(f"{name}: {exc!r}", file=sys.stderr)
                self.toast(str(exc)[:160], "warning")
            finally:
                self.jobs.pop(name, None)
                self.emit("refresh")
        threading.Thread(target=work, daemon=True, name=name).start()
        return True

    def apply_settings(self):
        """Push saved settings to the hardware at start-up."""
        s = self.state.settings
        for line in device.sound_report():
            print(line, file=sys.stderr)  # for the report of the box
        if s["timezone"]:
            device.set_timezone(s["timezone"])
        device.wifi_country(s["country"])
        device.cec_setup()
        self.wake_tv()
        ready = False
        end = time.monotonic() + 60
        while time.monotonic() < end:  # the TV session's PipeWire
            if device.set_sink(s["audioOutput"]):
                break
            if not ready and device.audio_sinks():
                ready = True  # some sound already, HDMI may come later
                device.set_volume(s["volume"], s["muted"])
            time.sleep(12 if ready else 2)
        device.set_volume(s["volume"], s["muted"])
        if s["resolution"] != "auto" and not self.state.light:
            device.set_resolution(s["resolution"])

    def wake_tv(self):
        """A start of our own at night must not light up the bedroom."""
        quiet = time.time() - self.state.data.pop("quiet", 0) < 900
        if self.state.settings["cecWake"] and not quiet:
            device.cec_wake()

    def tidy_services(self):
        """Once: what a TV never uses slows down each start."""
        if self.state.data.get("tidied") != 2:
            self.state.data["tidied"] = 2
            self.state.save()
            device.login_barrier_off()
            # Before 0.4, another program received from the phones.
            for unit in ("plumetv-cast.service",
                         *device.idle_units(self.state.light)):
                device.run(["systemctl", "disable", unit], 30)

    def tick(self):
        """Once a second: timers, recordings, sleep, guest expiry."""
        now, t = time.time(), self.state.t
        self.tube.tidy()
        self.full_speed(now)
        self.watch_film(now)
        if not self.last_beat:  # count from the first image on screen
            self.contact_at = now + 25
        if not self.state.onboarded and now > self.contact_at and \
                self.waiting_for_remote():
            self.contact_at = now + 10**9
            self.spawn("first-contact", self.first_contact)
        timers = self.state.data.get("timers", [])
        due = [x for x in timers if x["due"] <= now]
        if due:
            self.state.data["timers"] = [x for x in timers if x["due"] > now]
            self.state.save()
            for x in due:
                self.emit("alarm", text=f"{x['label']}")
                if self.running and self.running["kind"] == "player":
                    self.panel.say(str(x["label"]), 10)
        for rec in self.state.data.get("recordings", []):
            if rec["state"] == "planned" and rec["start"] - 30 <= now:
                rec["state"] = "missed" if rec["stop"] < now else "running"
                self.state.save()
                if rec["state"] == "running":
                    threading.Thread(target=self.record, args=(rec,),
                                     daemon=True).start()
        if self.sleep_at and now >= self.sleep_at:
            self.sleep_at = 0
            self.state.settings["sleepTimerMin"] = 0
            self.state.save()
            self.stop_running()
            self.emit("sleep")
            device.cec_standby()
        if self.state.end_guest_if_needed():
            self.toast(t("guest_over"), "guest")
            self.emit("home")

        if now >= self.minute_at:
            self.minute_at = now + 60
            self.every_minute(now)

    def every_minute(self, now):
        self.extras_minute()
        state = self.state
        busy = self.running or self.now_playing
        if state.profile["kids"] and (state.settings["kidsMinutes"]) and \
                (busy or now - self.active_at < 120):
            state.add_screen_time(1)
        why = state.time_over
        if why and busy:
            self.stop_running()
            self.toast(state.t(f"time_{why}"), "sleep")
            self.emit("home")
        if self.upgrade_due(now):
            state.data["upgraded"] = now
            state.save()
            self.spawn("upgrade", self.upgrade)

    def upgrade_due(self, now):
        """At night, or as soon as it is quiet for a box that is
        unplugged at night. Never while something plays or records."""
        since = now - self.state.data.get("upgraded", 0)
        if not self.state.settings["autoUpdates"] or since < 20 * 3600 or \
                not self.state.onboarded or self.jobs or \
                not self.nobody(now):
            return False
        used, total = device.disk_usage("/")
        return total - used > 1e9 and (
            3 <= time.localtime(now).tm_hour < 5 or since > 3 * 86400)

    def nobody(self, now=None):
        """Nothing plays or records, and no key for half an hour."""
        now = now or time.time()
        if self.running or self.now_playing or now - self.active_at < 1800:
            return False
        return not any(r["state"] == "running" or r["state"] == "planned"
                       and r["start"] < now + 3 * 3600
                       for r in self.state.data.get("recordings", []))

    def upgrade(self):
        browser = Path("/usr/lib/chromium/chromium")
        before = browser.stat().st_mtime if browser.exists() else 0
        ok, message = self.store.upgrade()
        if not ok:  # tried again tomorrow, nobody has to be disturbed
            print(f"upgrade: {message}", file=sys.stderr)
        new = device.kernel_waiting()
        if ok and new and new != self.state.data.get("kernel") and \
                2 <= time.localtime().tm_hour < 6 and self.nobody():
            print(f"upgrade: restart for kernel {new}", flush=True)
            self.state.data.update(kernel=new, quiet=time.time())
            self.state.save()
            device.run(["systemctl", "reboot"])
            return
        if before and browser.exists() and not self.running and \
                browser.stat().st_mtime != before:
            self.do_restart_ui()  # the old one is gone from the disk

    def recording_dir(self):
        """First drive with 1 GB free, else the SD card with 4 GB."""
        for base, need in [(d["path"], 1) for d in self.drives()] + [
                (str(self.state.dir / "media"), 4)]:
            Path(base).mkdir(parents=True, exist_ok=True)
            used, total = device.disk_usage(base)
            if total - used > need * 1e9:
                folder = Path(base) / "PlumeTV"
                folder.mkdir(exist_ok=True)
                return folder
        return None

    def record(self, rec):
        folder = self.recording_dir()
        if not folder:
            rec["state"] = "failed"
            self.toast(self.state.t("disk_full"), "warning")
        else:
            stamp = datetime.fromtimestamp(rec["start"]).strftime("%Y%m%d-%H%M")
            dest = folder / f"{live.safe_name(rec['title'])}-{stamp}.ts"
            seconds = rec["stop"] + 120 - time.time()
            try:
                code = subprocess.run(live.record_command(
                    rec["url"], dest, seconds), timeout=seconds + 300,
                    stdin=subprocess.DEVNULL).returncode
            except (OSError, subprocess.TimeoutExpired):
                code = 1
            rec["state"] = "done" if code == 0 and dest.exists() and \
                dest.stat().st_size > 100_000 else "failed"
            rec["file"] = str(dest)
        self.state.save()
        self.emit("refresh")

    def full_speed(self, now):
        """The small boards take a moment to leave their slow gear, at
        each key press: stay in the fast one while somebody is here."""
        if not self.state.light:
            return
        gear = "performance" if self.running or now - self.active_at < 600 \
            else "ondemand"
        if gear != self.gear:
            self.gear = gear
            for path in Path("/sys/devices/system/cpu/cpufreq").glob(
                    "policy*/scaling_governor"):
                try:
                    path.write_text(gear)
                except OSError as exc:
                    print(f"governor: {exc}", file=sys.stderr)

    def background(self):
        # After an update: the interface may not write next to its code,
        # and would translate it again at each start.
        compile_gently(self.state.root / "system")
        self.spawn("settings", self.apply_settings)
        self.spawn("channels", self.first_channels)
        if self.state.settings["castReceiver"]:
            self.spawn("cast", self.dlna.start)
        last_channels = last_update = last_hour = time.time()
        tool = False
        while True:
            time.sleep(1)
            try:
                self.tick()
                if not tool and time.time() - last_update > 45:
                    tool = True
                    self.spawn("tool", self.first_youtube_tool)
                    self.spawn("provision", self.provision)
                    self.spawn("tidy", self.tidy_services)
                if time.time() - last_channels > 6 * 3600:
                    last_channels = time.time()
                    self.spawn("channels", self.load_channels)
                if time.time() - last_hour > 3600:
                    last_hour = time.time()
                    self.spawn("spotify-fresh", self.spotify.keep_fresh)
                if time.time() - last_update > 86400 or \
                        last_update and time.time() - last_update > 300 and \
                        not self.state.data.get("checked"):
                    last_update = time.time()
                    self.state.data["checked"] = True
                    if self.state.settings["autoUpdates"]:
                        self.spawn("update", self.check_update, False)
            except Exception as exc:
                print(f"tick: {exc!r}", file=sys.stderr)

    def needs_youtube_tool(self):
        return self.is_installed("youtube-lite") or any(
            is_page(c["url"]) for c in self.channels)

    def first_youtube_tool(self):
        """Right after the first start: the one of the image is old."""
        if self.needs_youtube_tool() and not self.tube.ready():
            try:
                self.update_youtube_tool()
            except (OSError, ValueError) as exc:
                print(f"yt-dlp: {exc}", file=sys.stderr)

    def boot_model(self):
        return MODELS[self.state.model]

    def languages(self):
        if not hasattr(self, "_langs"):
            self._langs = json.loads((self.state.root / "shell/i18n/index.json"
                                      ).read_text("utf-8"))["languages"]
        return self._langs

    def countries(self):
        if not hasattr(self, "_countries"):
            self._countries = json.loads((
                self.state.root / "shell/countries.json").read_text("utf-8"))
        return self._countries[self.state.settings["language"]]

    def descriptions(self):
        if not hasattr(self, "_texts"):
            self._texts = json.loads((
                self.state.root / "catalog/descriptions.json"
                ).read_text("utf-8"))
        return self._texts

    # -- API -------------------------------------------------------------
    def boot(self):
        s, p = self.state.settings, self.state.profile
        return {"version": self.ota.current_version(),
                # A restarted interface must not replay old events.
                "event": self.event_id,
                "model": self.state.model, "modelName": MODELS[
                    self.state.model], "light": self.state.light,
                "settings": s, "strings": self.state.strings(),
                "rtl": bool(self.state.strings().get("_rtl")),
                "onboarded": self.state.onboarded,
                "start": self.state.data.get("start", "welcome"),
                "profile": {"id": p["id"], "name": p["name"],
                            "kids": p["kids"], "guest": p["guest"]},
                "weather": self.weather_badge(),
                "nowPlaying": self.now_playing and {
                    "title": self.now_playing["title"]}}

    def weather_badge(self):
        """Header weather; refreshed in the background, never blocking."""
        if not (self.state.settings["showWeather"]
                and self.state.settings["weatherPlace"]):
            return None
        if time.time() - self._weather[0] > 1200:
            self.spawn("weather", self.weather)
        data = self._weather[1]
        if not data:
            return None
        cur = data["current"]
        return {"text": f"{round(cur['temperature_2m'])}°",
                "icon": content.weather_icon(cur["weather_code"],
                                             not cur["is_day"])}

    def screen(self, path):
        """Never raises: a failing app shows a readable screen."""
        path, _, query = path.partition("?")
        parts = [urllib.parse.unquote(p) for p in path.split("/") if p]
        query = dict(urllib.parse.parse_qsl(query))
        began = time.monotonic()
        try:
            result = screens.render(self, parts or ["home"], query)
        except urllib.error.HTTPError as exc:
            key = "bad_login" if exc.code in (401, 403) else "server_error"
            result = screens.problem(self, self.state.t(key))
        except (OSError, TimeoutError):
            # A server that is off is not a broken connection.
            online = bool(device.network_status())
            result = screens.problem(self, *map(self.state.t, (
                "no_answer", "help_no_answer") if online
                else ("offline", "help_offline")), network=not online)
        except (ValueError, KeyError, IndexError, TypeError, StopIteration,
                AttributeError) as exc:
            print(f"screen {parts}: {exc!r}", file=sys.stderr)
            result = screens.problem(self, self.state.t("server_error"))
        result["path"] = path
        self.mark("page " + "/".join(parts[:2] if parts[:1] == ["app"]
                                     else parts[:1] or ["home"]),
                  time.monotonic() - began)
        return result

    def action(self, name, args):
        handler = getattr(self, f"do_{name}", None)
        if not handler:
            return {"error": True, "toast": f"unknown action {name}"}
        self.active_at = time.time()
        if name in self.TIMED and self.state.time_over:
            return {"error": True, "home": True, "toast": self.state.t(
                f"time_{self.state.time_over}")}
        if self.state.locked and name in self.PARENTAL:
            return {"error": True, "toast": self.state.t("parental_locked")}
        try:
            return {k: v for k, v in (handler(**args) or {}).items()
                    if v is not None}
        except urllib.error.HTTPError as exc:
            key = "bad_login" if exc.code in (401, 403) else "server_error"
            return {"error": True, "toast": self.state.t(key)}
        except OSError as exc:
            print(f"action {name}: {exc!r}", file=sys.stderr)
            return {"error": True, "toast": self.state.t("offline")}
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            print(f"action {name}: {exc!r}", file=sys.stderr)
            return {"error": True, "toast": self.state.t("invalid_value")}


def main():
    from system.server import serve
    data = os.environ.get("PLUMETV_DATA", "/var/lib/plumetv")
    core = Core(data_dir=data)
    if os.geteuid() == 0:
        from system.inputs import Inputs
        try:
            core.inputs = Inputs(core)
            core.inputs.start()
        except Exception as exc:  # no evdev: keyboards still work
            print(f"inputs: {exc!r}", file=sys.stderr)
    threading.Thread(target=core.background, daemon=True).start()
    serve(core)


if __name__ == "__main__":
    main()
