"""What surrounds the films: Spotify, Moonlight, Home Assistant, voice,
ideas for tonight, the system updates and the report. Part of Core."""
import os
import secrets
import sys
import threading
import time
from pathlib import Path

from . import (content, device, dlna, homeassistant, ideas, moonlight,
               player, provision, report, retro, spotify, voice)


class Extras:
    def start_extras(self):
        self.marks = {}              # speeds measured on this box
        self.spotify = spotify.Spotify(self)
        self.moonlight = moonlight.Moonlight(self)
        self.ideas = ideas.Ideas(self)
        self.dlna = dlna.Receiver(self)
        self.report = report.Report(self)
        self.hunt = None             # a search that is still going on
        self.filming, self.film_end = False, 0
        self.provision_error = ""
        self.mark_lock = threading.Lock()

    def mark(self, name, seconds):
        with self.mark_lock:
            _, total, worst, count = self.marks.get(name, (0, 0, 0, 0))
            self.marks[name] = (seconds, total + seconds,
                                max(worst, seconds), count + 1)

    def extras_minute(self):
        if self.ideas.stale() and not self.running and \
                device.network_status():
            self.spawn("ideas", self.ideas.refresh)
        self.spotify.begin()

    # -- the system around PlumeTV ---------------------------------------
    def provision(self):
        """After an update: packages and settings that this one needs."""
        want = provision.wanted(self.state.light)
        while self.state.data.get("provision") != want:
            while self.running:  # never during a film
                time.sleep(20)
            used, total = device.disk_usage("/")
            if total - used < 5e8:
                self.provision_error = self.state.t("disk_full")
                return
            ok, message, changed = provision.bring(
                self.store, self.state.light)
            if changed:
                print(f"system: {' '.join(changed)}", file=sys.stderr)
            self.provision_error = message
            if ok:
                self.state.data["provision"] = want
                self.state.save()
                return
            print(f"system: {message}", file=sys.stderr)
            time.sleep(600)

    def provision_note(self):
        if self.state.data.get("provision") == provision.wanted(
                self.state.light):
            return "up to date"
        return f"waiting: {self.provision_error or 'not done yet'}"

    def do_upgrade_now(self):
        """Everything Debian corrected, without waiting for the night."""
        def work():
            ok, message = self.store.upgrade()
            if not ok:
                self.toast(message[-120:], "warning")
                return
            self.state.data["upgraded"] = time.time()
            self.state.save()
            self.toast(self.state.t("restart_finish" if device
                                    .kernel_waiting() else "up_to_date"),
                       "check")
        self.spawn("upgrade", work)
        return {"reload": True, "toast": self.state.t("installing")}

    # -- report -------------------------------------------------------------
    def do_report(self):
        self.spawn("report", self.report.make)
        return {"goto": "report"}

    def do_report_usb(self):
        drives = self.drives()
        if not drives:
            return {"error": True, "toast": self.state.t("plug_usb")}
        dest = Path(drives[0]["path"]) / "plumetv-report.txt"
        dest.write_text(self.report.text or self.report.make(),
                        encoding="utf-8")
        os.sync()
        return {"toast": f"✓ {dest.name}"}

    # -- one sound at a time --------------------------------------------------
    def make_room(self):
        """Music starts on a phone: films and radio leave."""
        if self.now_playing or (self.running or {}).get("kind") == "player":
            self.stop_running()
            self.emit("refresh")

    def volume_from_spotify(self, volume):
        s = self.state.settings
        volume = max(0, min(100, volume))
        if s["volume"] == volume:
            return
        s["volume"], s["muted"] = volume, False
        self.state.save()
        device.set_volume(volume)
        self.emit("volume", volume=volume, muted=False)

    def play_pause(self, order="toggle"):
        """Whatever plays. Returns False when nothing does."""
        if self.running:
            if self.inputs:
                self.inputs.tap("play")
            return True
        if self.now_playing:
            if order != "play":
                self.stop_running()
                self.emit("refresh")
            return True
        if self.spotify.active:
            if order == "toggle" or self.spotify.playing != (order == "play"):
                self.spotify.toggle()
            return True
        return False

    # -- Spotify ------------------------------------------------------------------
    def do_spotify_key(self, value):
        def work():
            try:
                self.spotify.switch_on(value)
            except (OSError, ValueError) as exc:
                print(f"spotify: {exc!r}", file=sys.stderr)
                self.toast(self.state.t("spotify_refused"), "warning")
                return
            self.emit("go", path="app/spotify-connect")
        self.spawn("spotify", work)
        return {"reload": True, "toast": self.state.t("installing")}

    def do_spotify_off(self):
        self.spotify.switch_off()
        return {"reload": True}

    def do_spotify(self, command):
        if command == "toggle":
            self.spotify.toggle()
        elif command in ("skip_next", "skip_prev"):
            self.spotify.send(command)
        else:
            raise ValueError(command)
        return {}

    # -- Moonlight ------------------------------------------------------------------
    def do_moonlight_add(self, value):
        host = value.strip()
        if not device.valid_host(host):
            raise ValueError("host")
        self.moonlight.keep(host, host)
        return {"goto": f"app/moonlight/pc/{content.quote(host)}"}

    def pc_of(self, host):
        if host not in self.moonlight.hosts:
            raise ValueError("unknown PC")
        return host

    def do_moonlight_pair(self, host):
        self.spawn("moonlight-pair", self.moonlight.pair, self.pc_of(host))
        time.sleep(.3)  # the code is on the next picture
        return {"reload": True}

    def do_moonlight_cancel(self):
        self.moonlight.pin = None
        return {"reload": True}

    def do_moonlight_mode(self, mode):
        if mode not in moonlight.MODES:
            raise ValueError(mode)
        self.state.data.setdefault("moonlight", {})["mode"] = mode
        self.state.save()
        return {"reload": True}

    def do_moonlight_play(self, host, game):
        if game not in (self.moonlight.games.get(
                self.pc_of(host)) or (0, None))[1]:
            raise ValueError("unknown game")
        self.state.push_recent("moonlight")
        return self.launch(self.moonlight.command(host, game), "game",
                           "moonlight", game)

    # -- old consoles ------------------------------------------------------------------
    def do_rom(self, path, engine):
        rom = self.media_path(path)
        if engine not in retro.CORES:
            raise ValueError("core")
        found = next(iter(Path("/usr/lib").glob(
            f"*/libretro/{engine}_libretro.so")), None)
        if not found:
            return {"error": True, "toast": self.state.t("cannot_start")}
        saves = self.state.dir / "games"
        device.run(["install", "-d", "-o", device.USER, "-g", device.USER,
                    str(saves)])
        conf = self.run_dir / "retroarch.cfg"
        conf.write_text(retro.settings(saves, self.state.light), "utf-8")
        conf.chmod(0o644)
        self.state.push_recent("retrogaming")
        last = self.state.profile.setdefault("games", [])
        self.state.profile["games"] = [str(rom), *[
            p for p in last if p != str(rom)]][:12]
        self.state.save()
        return self.launch([
            "env", "SDL_GAMECONTROLLERCONFIG_FILE="
            "/usr/share/plumetv/gamecontrollerdb.txt",
            "retroarch", "--appendconfig", str(conf), "-L", str(found),
            str(rom)], "game", "retrogaming", retro.title(rom))

    # -- Home Assistant -------------------------------------------------------------------
    def do_ha_login(self):
        d = self.drafts.get("homeassistant", {})
        home = homeassistant.Home(self.http, d["server"], d["token"])
        home.ask("")  # raises when the token is refused
        self.state.set_secret("homeassistant", {"base": home.base,
                                                "token": home.token})
        self.drafts.pop("homeassistant")
        return {"reload": True, "toast": "✓ Home Assistant"}

    def do_ha_press(self, entity):
        homeassistant.client(self).press(entity)
        time.sleep(.4)  # the lamp answers, then the page shows it
        return {"reload": True}

    def do_ha_moment(self, moment, entity):
        if moment not in homeassistant.MOMENTS or entity and \
                entity.split(".")[0] not in ("scene", "script"):
            raise ValueError("moment")
        self.state.data.setdefault("homeassistant", {})[moment] = entity
        self.state.save()
        return {"reload": True}

    def do_ha_try(self):
        self.notice({"title": "Home Assistant", "message": "✓ PlumeTV"})
        return {}

    def watch_film(self, now):
        """Every second: the scenes chosen for the start and the end of
        a film. A short gap between two episodes is not an end."""
        run = self.running
        film = bool(run and run["kind"] == "player"
                    and not run["entry"].get("live"))
        if film:
            self.film_end = 0
        elif self.filming and not self.film_end:
            self.film_end = now + 12
        if film == self.filming or (not film and now < self.film_end):
            return
        self.filming, self.film_end = film, 0
        entity = self.state.data.get("homeassistant", {}).get(
            "play" if film else "stop")
        home = homeassistant.client(self)
        if entity and home:
            self.spawn("ha-scene", home.press, entity)

    def notify_key(self):
        key = self.state.secrets.get("notify")
        if not key:
            key = secrets.token_urlsafe(18)
            self.state.set_secret("notify", key)
        return key

    def notice(self, data):
        """A message of the home, and the camera of the door."""
        text = " · ".join(str(data[k]).strip()[:200] for k in (
            "title", "message") if data.get(k))
        name = str(data.get("camera") or "").lower()
        camera = next((c for c in self.state.data.get("cameras", [])
                       if name and name == c["name"].lower()), None)
        if camera and not self.state.locked:
            out = self.action("play", {"url": camera["url"], "live": True,
                                       "title": text or camera["name"],
                                       "app": "camera-dashboard"})
            if out.get("error"):
                self.toast(out["toast"], "warning")
        elif text and (self.running or {}).get("kind") == "player":
            self.panel.say(text, 8)
        if text:
            self.toast(text, "home")
        return bool(text or camera)

    # -- voice ---------------------------------------------------------------------------------
    def from_afar(self, name, args):
        """An action asked from the phone: the TV follows."""
        out = self.action(name, args)
        if out.get("toast"):
            self.toast(out["toast"], "warning" if out.get("error")
                       else "check")
        if out.get("goto"):
            self.stop_running()
            self.emit("go", path=out["goto"])
        return out

    def hear(self, text):
        return voice.obey(self, text)

    # -- search everywhere ------------------------------------------------------------------------
    def search_wide(self, text):
        """(rows found so far, True while some are missing). Nothing is
        asked outside while the text still changes."""
        hunt = self.hunt
        if not hunt or hunt["text"] != text:
            self.hunt = {"text": text, "at": time.monotonic(), "rows": {},
                         "left": None, "names": []}
            return [], True
        if hunt["left"] is None:
            if time.monotonic() - hunt["at"] < .6:
                return [], True
            jobs = ideas.finder(self, text)
            hunt["names"] = [n for n, _ in jobs]
            hunt["left"] = set(hunt["names"])
            for name, job in jobs:
                threading.Thread(target=self.search_one, daemon=True,
                                 args=(hunt, name, job)).start()
            time.sleep(.25)  # the home servers are quick
        old = time.monotonic() - hunt["at"] > 25
        return [hunt["rows"][n] for n in hunt["names"] if n in hunt["rows"]
                ], bool(hunt["left"]) and not old

    @staticmethod
    def search_one(hunt, name, job):
        try:
            hunt["rows"][name] = job()
        except Exception as exc:  # the others still answer
            print(f"search {name}: {exc!r}", file=sys.stderr)
        finally:
            hunt["left"].discard(name)

    def arte_url(self, key):
        url = ideas.arte_stream(self, key)
        if not player.valid_url(url, []):
            raise ValueError("url")
        return url
