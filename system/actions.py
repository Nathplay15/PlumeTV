"""Everything a button of the interface can do. do_<name>(**args)
returns what the front-end does next: toast, goto, reload, back, home,
launched. Errors are turned into toasts by Core.action()."""
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
import urllib.parse
import zipfile
from pathlib import Path

from . import (content, device, kodi, live, moonlight, player, retro,
               screens, shells, tube, vlc)
from .state import DEFAULT_SETTINGS, check_pin, coerce, hash_pin


def compile_gently(*paths):
    """In another process, behind everything else: the screen must stay
    quick meanwhile."""
    try:
        subprocess.run(["nice", "-n", "19", sys.executable, "-m",
                        "compileall", "-q", *map(str, paths)],
                       stdin=subprocess.DEVNULL, timeout=900)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"compile: {exc!r}", file=sys.stderr)


class Actions:
    # Refused while a kids profile is locked (needs the parental PIN).
    PARENTAL = {"install", "uninstall", "set", "toggle", "profile_add",
                "profile_delete", "pin_set", "pin_clear", "factory_reset",
                "ota_apply", "ota_rollback", "backup", "restore",
                "wifi_forget", "forget", "guest", "playlist_remove",
                "playlist_add", "file_delete", "app_url", "ai_ask",
                "camera_remove", "vpn", "vpn_import", "upgrade_now", "report",
                "report_usb",
                "spotify_key", "spotify_off", "ha_login", "ha_moment"}

    # Refused once a child's time is over.
    TIMED = {"open", "play", "play_dir", "channel", "game", "rom",
             "nas_open", "moonlight_play"}

    # -- settings ----------------------------------------------------------
    def do_set(self, key, value):
        s = self.state.settings
        value = coerce(key, value)
        s[key] = value
        self.state.save()
        self.setting_changed(key, value)
        return {"reload": True, "boot": True}

    def do_toggle(self, key):
        if not isinstance(DEFAULT_SETTINGS.get(key), bool):
            raise ValueError(key)
        return self.do_set(key, not self.state.settings[key])

    def setting_changed(self, key, value):
        s = self.state.settings
        if key in ("volume", "muted"):
            device.set_volume(s["volume"], s["muted"])
        elif key == "audioOutput":
            device.set_sink(value)
        elif key == "videoPlayer":
            self.state.data.pop("engine", None)
        elif key == "country":
            self.spawn("wifi-country", device.wifi_country, value)
            self.spawn("channels", self.load_channels)
        elif key == "resolution":
            if not self.state.light:
                device.set_resolution(value)
            self.emit("display")
        elif key == "timezone":
            device.set_timezone(value)
        elif key == "dns":
            self.spawn("dns", device.set_dns, value)
        elif key == "sleepTimerMin":
            self.sleep_at = time.time() + value * 60 if value else 0
        elif key == "castReceiver":
            self.spawn("cast", self.apply_cast, value)
        elif key in ("gamepad", "buttonLayout", "stickDeadzone") and \
                self.inputs:
            self.inputs.reload()

    @staticmethod
    def apply_cast(on):
        for unit in ("plumetv-cast.service", "plumetv-airplay.service"):
            device.service(unit, on)

    def do_volume(self, delta=0, mute=False):
        s = self.state.settings
        if mute:
            s["muted"] = not s["muted"]
        else:
            s["muted"] = False
            s["volume"] = max(0, min(100, s["volume"] + int(delta)))
        self.state.save()
        device.set_volume(s["volume"], s["muted"])
        if self.spotify.active:
            self.spotify.send("set_volume", volume=0 if s["muted"]
                              else s["volume"])
        self.emit("volume", volume=s["volume"], muted=s["muted"])
        return {}

    # -- apps ----------------------------------------------------------------
    def do_open(self, id, settings=False, search="", shortcut=None):
        app = self.store.catalog.get(id)
        if not app or not self.is_installed(id):
            return {"goto": f"store/app/{id}"}
        if self.state.profile["kids"] and app["type"] in ("web", "kodi"):
            return {"error": True, "toast": self.state.t("parental_locked")}
        if id in shells.SHELLS and shortcut is None and not search:
            style = screens.remote_style(app)
            known = self.state.data.setdefault("guides", [])
            if style not in known:  # remote help before the shell, once
                known.append(style)
                self.state.save()
                return {"goto": f"store/app/{id}/remote"}
            self.state.push_recent(id)
            return {"goto": f"app/{id}"}
        if id in content.APPS and shortcut is None and not search:
            self.state.push_recent(id)
            return {"goto": f"app/{id}"}
        if app["type"] == "native":
            return self.open_bundled(app)
        url = ""
        if shortcut is not None:
            url = shells.shortcut_url(id, shortcut) or ""
            if not url:
                return {"goto": f"app/{id}"}
        if app["install"].get("ask_url"):
            url = self.state.data.get("urls", {}).get(id, "")
            if not url:
                return {"goto": f"store/app/{id}"}
        if search and app["install"].get("search"):
            url = app["install"]["search"].replace(
                "{q}", urllib.parse.quote(search, safe=""))
        style = screens.remote_style(app)
        known = self.state.data.setdefault("guides", [])
        if style not in known:  # explain the remote once per kind of app
            known.append(style)
            self.state.save()
            return {"goto": f"store/app/{id}/remote"}
        self.state.push_recent(id)
        s, t = self.state.settings, self.state.t
        card = self.sound_card() if id == "kodi" or \
            app["install"]["method"] == "kodi" else None
        if card:
            device.ready_card(card, s["volume"], s["muted"])
        if app["install"].get("account"):
            kodi.hand_over(self.home, self.state.secrets.get(f"app:{id}"))
        what = self.store.launch(
            app, self.state.light, url, self.home / "web",
            self.web_extension() if app["type"] == "web" else None,
            s["language"], card, {
                "installing": f"{app['name']} · {t('installing')}",
                "opening": app["name"], "failed": t("kodi_failed")},
            settings)
        return self.launch(what["argv"], what["kind"], id, app["name"],
                           what["input"], remote=what["remote"])

    def web_extension(self):
        """Folder of the browser extension that makes sites work with a
        remote, with the keyboard and texts of the current language."""
        dest = self.run_dir / "webnav"
        try:
            shutil.copytree(self.state.root / "system/webnav", dest,
                            dirs_exist_ok=True)
            boards = json.loads((self.state.root / "shell/keyboards.json")
                                .read_text("utf-8"))
            t = self.state.t
            words = {"layout": boards["layouts"].get(
                self.state.settings["language"], boards["layouts"]["en"]),
                "symbols": boards["symbols"], "again": t("back_again"),
                "pointer": t("mode_pointer"), "buttons": t("mode_buttons"),
                "hello": t("web_hello")}
            (dest / "config.js").write_text(
                f"const PLUME = {json.dumps(words)};\n", "utf-8")
        except OSError as exc:
            print(f"web remote: {exc!r}", flush=True)
            return None
        return dest

    def open_bundled(self, app):
        self.state.push_recent(app["id"])
        if app["id"] == "screen-mirror":
            return self.launch(["uxplay", "-n", "PlumeTV", "-nh", "-fs",
                                "-vs", "waylandsink"], "gui", app["id"],
                               app["name"])
        raise ValueError(f"no launcher for {app['id']}")

    def do_install(self, id):
        app = self.store.catalog[id]
        self.emit("refresh")

        def work():
            ok, message = self.store.install(id)
            if ok and id == "youtube-lite":
                self.update_youtube_tool()
            self.toast(f"{app['name']} · " + (self.state.t("installed")
                                              if ok else message),
                       "check" if ok else "warning")
        if not self.spawn(f"install:{id}", work):
            return {}
        return {"reload": True, "toast":
                f"{app['name']} · {self.state.t('installing')}"}

    def do_apt_app(self, id):
        packages = {"retrogaming": lambda: retro.packages(
            self.state.model)}[id]()

        def work():
            ok, message = self.store.apt(packages)
            self.toast(self.state.t("installed") if ok else message,
                       "check" if ok else "warning")
        self.spawn(f"install:{id}", work)
        return {"toast": self.state.t("installing")}

    def do_uninstall(self, id):
        if id == "spotify-connect":
            self.spotify.switch_off()
        elif id == "home-assistant":
            self.state.set_secret("homeassistant", None)
            self.state.set_secret("notify", None)
        ok, message = self.store.uninstall(id, self.home / "web")
        for p in self.state.profiles:
            p["recents"] = [r for r in p["recents"] if r != id]
        self.state.data.get("urls", {}).pop(id, None)
        self.state.set_secret(f"app:{id}", None)
        self.state.save()
        return {"reload": True, "toast": self.state.t("uninstalled")
                if ok else message}

    def do_app_url(self, id, value):
        value = value.strip()
        if not re.match(r"https?://[^\s/]+", value):
            raise ValueError("url")
        self.state.data.setdefault("urls", {})[id] = value
        self.state.save()
        return {"reload": True}

    def do_app_account(self, id, field, value):
        """Name or password that a service of Kodi asks for."""
        key = self.store.catalog[id]["install"]["account"][field]
        self.state.set_secret(f"app:{id}", {
            **self.state.secrets.get(f"app:{id}", {}), key: value.strip()
            if field == "user" else value})
        return {"reload": True}

    def do_clear_data(self, id):
        if id in self.store.catalog:
            shutil.rmtree(self.home / "web" / id, ignore_errors=True)
        return {"toast": self.state.t("done"), "reload": True}

    def do_move(self, id, delta):
        order = [a["id"] for a in self.ordered_apps()]
        i = order.index(id)
        j = max(0, min(len(order) - 1, i + int(delta)))
        order.insert(j, order.pop(i))
        self.state.profile["order"] = order
        self.state.save()
        return {"reload": True}

    def do_move_first(self, id):
        return self.do_move(id, -999)

    def ordered_apps(self):
        order = {a: n for n, a in enumerate(self.state.profile["order"])}
        apps = [a for a in self.store.installed() if self.state.model
                in a["models"] and not (self.state.profile["kids"]
                                        and a["type"] in ("web", "kodi"))]
        return sorted(apps, key=lambda a: order.get(a["id"], 999))

    def do_app_search(self, app, value):
        value = value.strip()
        if not value:
            return {}
        return {"goto": f"app/{app}/q/{urllib.parse.quote(value, safe='')}"}

    # -- playback -----------------------------------------------------------
    def do_play(self, url, title="", app="", key="", image="", start=0,
                audio=False, live=False, yt=False, playlist_start=None,
                pages=False, retry=False, engine=""):
        """retry: once more after a failure, another way."""
        again = {"url": url, "title": title, "app": app, "key": key,
                 "image": image, "live": live, "yt": yt, "audio": audio,
                 "playlist_start": playlist_start, "pages": pages}
        if key.startswith("arte:") and app == "arte" and not \
                url.endswith(".m3u8"):
            page, url = url, self.arte_url(key)
            again["url"] = page
        if not player.valid_url(url, [
                *self.media_roots(), player.RUNTIME,
                self.state.root / "shell/check.mp4"]):
            raise ValueError("url not allowed")
        if yt and not re.fullmatch(
                r"https://www\.youtube\.com/watch\?v=[\w-]{11}", url):
            raise ValueError("bad video")
        for old in self.state.profile["continue"]:
            if key and old["key"] == key and not start and not live:
                start = old["position"]
        found, film, series = {}, "", ""
        if app in ("jellyfin", "plex") and key.startswith(f"{app}:"):
            film = key.partition(":")[2]
            client = content.server_client(self, app)
            it = client.item(film)
            series = it.get("SeriesId") or ""
            found = client.play(it, self.state.model, *self.tracks(it),
                                convert=bool(retry))
        if yt:
            try:
                found = self.tube.ask("resolve", url)
            except OSError as exc:
                print(f"youtube: {exc}", flush=True)
                return {"error": True, "toast": self.state.t(
                    "playback_failed") + f" ({str(exc)[-90:]})"}
        card = self.sound_card()
        if card:
            self.stop_running()
            device.ready_card(card, self.state.settings["volume"],
                              self.state.settings["muted"])
        real, options = found.get("url", url), {
            "title": title, "start": start, "live": live, "card": card,
            "sound": found.get("audio", ""), "agent": found.get("agent", ""),
            "subs": found.get("subs", ()),
            "sound_track": found.get("sound_track"),
            "text_track": found.get("text_track")}
        if audio or engine == "mpv" or not self.vlc_ready():
            engine = "mpv"
        else:
            engine = engine or self.video_engine()
        if engine == "vlc" and playlist_start is not None:
            real = self.turned_list(url, playlist_start)
            engine = "vlc" if real else "mpv"
            real = real or url
        if engine == "vlc":
            cmd = vlc.command(real, self.state.settings, **options)
        else:
            cmd = player.mpv_command(
                real, self.state.model, self.state.settings, audio=audio,
                playlist_start=playlist_start,
                ytdl=self.youtube_tool() if pages else None, **options)
        entry = {"key": key, "title": title, "image": image or "",
                 "app": app, "live": live, "url": again["url"],
                 "audio": audio,
                 "series": series, "of": series or film,
                 "names": found.get("names"),
                 "yt": yt, "retry": retry, "engine": engine, "again": again,
                 "session": found.get("session", "")}
        if app in ("youtube-lite", "radio", "music") and key and title:
            self.state.push_played({k: v for k, v in {
                "url": url, "title": title, "app": app, "key": key,
                "image": image, "audio": audio, "live": live,
                "yt": yt}.items() if v})
        return self.launch(cmd, "audio" if audio else "player", app, title,
                           entry=entry)

    def tracks(self, it):
        """Sound and subtitles of a film or episode of a server."""
        s = self.state.settings
        return player.pick_tracks(
            it.get("MediaStreams") or [], s["language"],
            self.state.data.get("tracks", {}).get(
                it.get("SeriesId") or it["Id"]), s["subtitles"])

    def do_track(self, of, kind, track):
        """Chosen once for a film, or for a whole series."""
        if kind not in ("Audio", "Subtitle"):
            raise ValueError(kind)
        kept = self.state.data.setdefault("tracks", {})
        mine = {**kept.pop(str(of), {}), kind: str(track)}
        kept[str(of)] = mine
        while len(kept) > 200:
            kept.pop(next(iter(kept)))
        self.state.save()
        return {"reload": True}

    # -- guided check of sound and picture ---------------------------------
    def check_outputs(self):
        """What to try, the most likely first."""
        return ["auto"] + [k["name"] for k in device.audio_sinks()]

    def do_check_sound(self, output):
        self.do_set("audioOutput", output)
        self.do_sound_test()
        return {"toast": "♪"}

    def do_check_heard(self, output):
        self.do_set("audioOutput", output)
        return {"goto": "checkup/picture"}

    def do_check_picture(self):
        """A short film of our own, through the player of real films."""
        out = self.do_play(str(self.state.root / "shell/check.mp4"),
                           title=self.state.t("checkup"), app="checkup")
        return out

    def do_check_black(self):
        """Nothing seen: the other player from now on."""
        if not self.vlc_ready() or self.state.data.get("checkBlack"):
            self.state.data.pop("checkBlack", None)
            return {"goto": "checkup/help"}
        now = self.video_engine()
        self.do_set("videoPlayer", "mpv" if now == "vlc" else "vlc")
        self.state.data["checkBlack"] = True
        return {"reload": True, "toast": self.state.t("check_other")}

    def do_check_seen(self):
        self.state.data.pop("checkBlack", None)
        return {"goto": "checkup/done"}

    # -- which player --------------------------------------------------------
    def sound_card(self):
        """The TV itself, on the boards without a desktop."""
        return device.tv_card() if self.state.light and \
            self.state.settings["audioOutput"] == "auto" else None

    def vlc_ready(self):
        return self.state.light and self.which("vlc") is not None

    def video_engine(self):
        wanted = self.state.settings["videoPlayer"]
        return wanted if wanted != "auto" else \
            self.state.data.get("engine", "vlc")

    def turned_list(self, path, first):
        """The same channels, starting at this one: VLC has no option
        for it. None when a page must be read by the other player."""
        lines = Path(path).read_text(encoding="utf-8").splitlines()[1:]
        pairs = list(zip(lines[::2], lines[1::2]))
        pairs = pairs[first:] + pairs[:first]
        if not pairs or tube.is_page(pairs[0][1]):
            return None
        turned = Path(path).with_name("turned.m3u")
        turned.write_text("#EXTM3U\n" + "".join(
            f"{a}\n{b}\n" for a, b in pairs if not tube.is_page(b)),
            encoding="utf-8")
        turned.chmod(0o644)
        return str(turned)

    def do_play_dir(self, path, app):
        folder = self.media_path(path)
        songs = sorted(p for p in folder.iterdir()
                       if p.suffix.lower() in content.AUDIO)
        plist = Path(player.RUNTIME) / "queue.m3u"
        plist.write_text("\n".join(str(p) for p in songs) + "\n",
                         encoding="utf-8")
        plist.chmod(0o644)
        return self.do_play(str(plist), folder.name, app, audio=True,
                            live=True)

    def do_channel(self, id):
        """Play a channel with the others as a playlist: Up/Down zap."""
        index = next(i for i, c in enumerate(self.channels)
                     if c["id"] == id)
        plist = Path(player.RUNTIME) / "live.m3u"
        lines, pages = ["#EXTM3U"], False
        for n, c in enumerate(self.channels):
            name, url = c["name"].replace("\n", " "), c["url"]
            if tube.is_page(url):
                pages = True
                if n == index:  # much faster than from the player
                    try:
                        found = self.tube.ask("resolve", url)
                        url = url if found["audio"] else found["url"]
                    except OSError as exc:
                        print(f"channel: {exc}", flush=True)
                        return {"error": True, "toast": self.state.t(
                            "channel_failed")}
            lines += [f"#EXTINF:-1,{name}", url]
        plist.write_text("\n".join(lines) + "\n", encoding="utf-8")
        plist.chmod(0o644)
        self.state.push_recent("iptv")
        return self.do_play(str(plist), app="iptv", live=True,
                            playlist_start=index, pages=pages)

    def do_stop(self):
        if not self.running and not self.now_playing and self.play_pause():
            return {}
        self.stop_running()
        self.emit("refresh")
        return {"reload": True}

    def do_favorite(self, id):
        on = self.state.toggle_favorite(f"tv:{id}")
        return {"reload": True, "toast": ("★ " if on else "☆ ")
                + self.state.t("favorites")}

    def do_radio_keep(self, station):
        """On or off the first row of the radio."""
        args = {k: station.get(k) for k in (
            "url", "title", "app", "key", "audio", "live", "image")}
        if not player.valid_url(str(args["url"]), []):
            raise ValueError("url not allowed")
        mine = self.state.profile.setdefault("radios", [])
        left = [r for r in mine if r["key"] != args["key"]]
        on = len(left) == len(mine)
        self.state.profile["radios"] = [args, *left][:40] if on else left
        self.state.save()
        return {"reload": True, "toast": ("★ " if on else "☆ ")
                + self.state.t("my_radios")}

    def do_forget_position(self, key):
        p = self.state.profile
        p["continue"] = [i for i in p["continue"] if i["key"] != key]
        self.state.save()
        return {"reload": True}

    # -- live TV ----------------------------------------------------------------
    def do_playlist_add(self, value):
        value = value.strip()
        if not value.startswith(("http://", "https://")):
            value = str(self.media_path(value))
        lists = self.state.data.setdefault("playlists", [])
        if value in [p["url"] for p in lists]:
            return {}
        name = Path(urllib.parse.urlsplit(value).path).stem or "TV"
        lists.append({"url": value, "name": name[:40]})
        self.state.save()
        self.spawn("channels", self.load_channels)
        return {"toast": self.state.t("loading"), "goto": "live"}

    def do_playlist_remove(self, url):
        self.state.data["playlists"] = [
            p for p in self.state.data.get("playlists", [])
            if p["url"] != url]
        for old in self.state.dir.glob("playlist-*.m3u"):
            old.unlink()
        self.state.save()
        self.spawn("channels", self.load_channels)
        return {"reload": True}

    def do_playlist_refresh(self):
        self.spawn("channels", self.load_channels)
        return {"toast": self.state.t("loading")}

    def do_guide_set(self, value):
        self.state.data["guide"] = value.strip()
        self.state.save()
        self.spawn("channels", self.load_channels)
        return {"reload": True, "toast": self.state.t("loading")}

    def do_record(self, id, start, stop, title):
        channel = next(c for c in self.channels if c["id"] == id)
        recs = self.state.data.setdefault("recordings", [])
        if not any(r["start"] == start and r["channel"] == id for r in recs):
            recs.append({"id": secrets.token_hex(4), "channel": id,
                         "url": channel["url"], "title": title,
                         "start": int(start), "stop": int(stop),
                         "state": "planned"})
            self.state.save()
        return {"reload": True, "toast": f"● {title}"}

    def do_record_cancel(self, id):
        self.state.data["recordings"] = [
            r for r in self.state.data.get("recordings", [])
            if r["id"] != id or r["state"] == "running"]
        self.state.save()
        return {"reload": True}

    # -- accounts ------------------------------------------------------------------
    def do_draft(self, form, field, value):
        self.drafts.setdefault(form, {})[field] = value.strip() \
            if field != "password" else value
        return {"reload": True}

    def do_jellyfin_login(self):
        d = self.drafts.get("jellyfin", {})
        client = player.Jellyfin(d["server"], opener=self.opener)
        self.state.set_secret("jellyfin", client.login(
            d["user"], d.get("password", "")))
        self.drafts.pop("jellyfin")
        self.ideas.forget()
        return {"reload": True, "toast": "✓ Jellyfin"}

    def do_app_link(self, app, value):
        base = player.Jellyfin(value).base
        return {"goto": f"app/{app}/code/"
                        + urllib.parse.quote(base, safe="")}

    def do_plex_login(self):
        d = self.drafts.get("plex", {})
        client = player.Plex(d["server"], d["token"], self.opener)
        client.sections()  # raises when the token is refused
        self.state.set_secret("plex", {"base": client.base,
                                       "token": client.token})
        self.drafts.pop("plex")
        self.ideas.forget()
        return {"reload": True, "toast": "✓ Plex"}

    def do_forget(self, key):
        if key in ("jellyfin", "plex", "ai_key", "homeassistant"):
            self.state.set_secret(key, None)
            self.ideas.forget()
        return {"reload": True}

    def do_ai_key(self, value):
        self.state.set_secret("ai_key", value.strip())
        return {"reload": True}

    def do_ai_ask(self, value):
        s = self.state.settings
        url, headers, body = content.ai_request(
            s["aiProvider"], s["aiModel"], s["aiEndpoint"],
            self.state.secrets.get("ai_key", ""), value)
        data = self.http.json(url, headers, body, timeout=60)
        self.last_answer = (value, content.ai_answer(s["aiProvider"], data))
        return {"reload": True}

    # -- tools ---------------------------------------------------------------------------
    def do_weather_place(self, value):
        data = self.http.json(
            "https://geocoding-api.open-meteo.com/v1/search?count=1&language="
            f"{self.state.settings['language']}&name="
            + urllib.parse.quote(value.strip()))
        found = (data.get("results") or [None])[0]
        if not found:
            return {"error": True, "toast": self.state.t("no_results")}
        self.state.settings["weatherPlace"] = {
            "name": found["name"], "lat": found["latitude"],
            "lon": found["longitude"]}
        self._weather = (0, None)
        self.state.save()
        return {"reload": True, "boot": True}

    def do_timer_add(self, minutes=None, value=None):
        minutes = int(minutes or value)
        if not 0 < minutes <= 1440:
            raise ValueError("minutes")
        self.state.data.setdefault("timers", []).append({
            "id": secrets.token_hex(4), "label": f"{minutes} min",
            "due": time.time() + minutes * 60})
        self.state.save()
        return {"reload": True}

    def do_timer_cancel(self, id):
        self.state.data["timers"] = [
            x for x in self.state.data.get("timers", []) if x["id"] != id]
        self.state.save()
        return {"reload": True}

    def do_camera_add(self, value):
        value = value.strip()
        if not player.valid_url(value):
            raise ValueError("url")
        cams = self.state.data.setdefault("cameras", [])
        cams.append({"name": urllib.parse.urlsplit(value).hostname
                     or "Camera", "url": value})
        self.state.save()
        return {"reload": True}

    def do_camera_remove(self, url):
        self.state.data["cameras"] = [
            c for c in self.state.data.get("cameras", []) if c["url"] != url]
        self.state.save()
        return {"reload": True}

    def do_nas_open(self, value):
        host = value.strip()
        if not re.fullmatch(r"[\w.-]+", host):
            raise ValueError("host")
        return {"goto": f"app/nas-discovery/host/{host}"}

    def do_nas_mount(self, host, share):
        if not re.fullmatch(r"[\w.-]+", host) or "/" in share:
            raise ValueError("share")
        d = self.drafts.get("nas", {})
        ok, target = device.smb_mount(host, share, d.get("user", ""),
                                      d.get("password", ""))
        if not ok:
            return {"error": True, "toast": self.state.t("bad_login")}
        return {"goto": "app/usb-files/dir/"
                + urllib.parse.quote(target, safe="")}

    def do_eject(self, path):
        ok, message = device.eject(path)
        self._drives = (0, [])
        return {"reload": True, "toast": "✓" if ok else message}

    def do_file_delete(self, path):
        target = self.media_path(path)
        if not target.is_relative_to((self.state.dir / "media").resolve()):
            raise ValueError("path")
        target.unlink()
        return {"reload": True}

    def do_download(self, url, title):
        if not player.valid_url(url):
            raise ValueError("url")
        key = secrets.token_hex(4)
        folder = self.state.dir / "media" / "downloads"
        folder.mkdir(parents=True, exist_ok=True)
        used, total = device.disk_usage(folder)
        if total - used < 4e9:
            return {"error": True, "toast": self.state.t("disk_full")}
        part = folder / f".{live.safe_name(title)}.part"
        job = self.downloads[key] = {"id": key, "title": title, "bytes": 0}

        def work():
            job["proc"] = subprocess.Popen(live.record_command(
                url, part, 6 * 3600), stdin=subprocess.DEVNULL)
            while job["proc"].poll() is None:
                time.sleep(1)
                job["bytes"] = part.stat().st_size if part.exists() else 0
            self.downloads.pop(key, None)
            if job["proc"].returncode == 0 and part.exists():
                part.rename(folder / f"{live.safe_name(title)}.ts")
                self.toast(f"✓ {title}", "download")
            else:
                part.unlink(missing_ok=True)
        self.spawn(f"download:{key}", work)
        return {"toast": f"{self.state.t('download')} · {title}"}

    def do_download_cancel(self, id):
        job = self.downloads.get(id)
        if job and job.get("proc"):
            job["proc"].terminate()
        return {"reload": True}

    def do_game(self, game, cell):
        content.play_game(self, game, int(cell))
        return {"reload": True}

    # -- network ----------------------------------------------------------------------------
    def do_wifi_scan(self):
        self.spawn("wifi-scan", lambda: setattr(
            self, "wifi_cache", device.wifi_scan()))
        return {"reload": True}

    def do_wifi_join(self, ssid, value=""):
        spot = self.hotspot  # one radio: ours has to stop first
        self.stop_hotspot()
        ok, out = device.wifi_connect(ssid, value)
        if not ok:
            if spot:
                self.start_hotspot()
            print(f"wifi: {ssid!r}: {out}", flush=True)
            key = "wifi_" + device.wifi_reason(out)
            text = self.state.t(key)
            if key == "wifi_failed" or "password?" in out:  # to ask for help
                text += f" ({out.splitlines()[-1][:90] if out else '?'})"
            return {"error": True, "retry": key == "wifi_refused",
                    "toast": text}
        self.wifi_cache = device.wifi_scan()
        self.spawn("channels", self.load_channels)
        if not self.state.onboarded:
            return {"goto": "welcome/apps", "toast": f"✓ {ssid}"}
        return {"reload": True, "toast": f"✓ {ssid}"}

    def do_wifi_hidden(self, value):
        return {"goto": "wifi/hidden/"
                + urllib.parse.quote(value.strip(), safe="")}

    def do_wifi_forget(self, ssid):
        device.run(["nmcli", "connection", "delete", "id", ssid])
        self.wifi_cache = device.wifi_scan()
        return {"reload": True}

    def do_bt_scan(self):
        self.spawn("bt-scan", lambda: setattr(
            self, "bt_cache", device.bt_scan()))
        return {"reload": True, "toast": self.state.t("searching")}

    def do_bt_pair(self, mac):
        ok, _ = device.bt_pair(mac)
        self.bt_cache = [{**d, "paired": d["paired"] or (
            ok and d["mac"] == mac)} for d in self.bt_cache]
        return {"reload": True, "error": not ok or None,
                "toast": "✓" if ok else self.state.t("cannot_connect")}

    def do_bt_remove(self, mac):
        device.bt_remove(mac)
        self.bt_cache = [d for d in self.bt_cache if d["mac"] != mac]
        return {"reload": True}

    def do_vpn(self, name, on):
        ok, out = device.run(["nmcli", "connection", "up" if on else "down",
                              "id", name], 40)
        return {"reload": True, "toast": "✓" if ok else out[:120]}

    def do_vpn_import(self, path):
        if path not in [str(p) for p in device.vpn_files()]:
            raise ValueError("path")
        ok, out = device.vpn_import(path)
        return {"reload": True, "toast": "✓" if ok else out[:120]}

    # -- profiles ------------------------------------------------------------------------------
    def do_profile(self, id, value=""):
        target = next(p for p in self.state.profiles if p["id"] == id)
        if self.state.locked and target["id"] != self.state.active and \
                not self.state.unlock(value, minutes=0):
            return {"error": True, "toast": self.state.t("wrong_pin")}
        pin = self.state.secrets.get(f"pin:{id}")
        if pin and id != self.state.active and not check_pin(pin, value):
            return {"error": True, "toast": self.state.t("wrong_pin")}
        self.state.unlocked_until = 0
        self.state.active = id
        self.state.save()
        self.state.end_guest_if_needed()
        return {"home": True, "boot": True}

    def do_unlock(self, value):
        if self.state.unlock(value):
            return {"reload": True}
        return {"error": True, "toast": self.state.t("wrong_pin")}

    def do_more_time(self, value=""):
        pin = self.state.secrets.get("parental")
        if pin and not check_pin(pin, value):
            return {"error": True, "toast": self.state.t("wrong_pin")}
        self.state.grant_time()
        return {"home": True}

    def do_profile_add(self, value, kids=False):
        if not value.strip():
            raise ValueError("name")
        self.state.add_profile(value.strip(), kids)
        need_pin = kids and not self.state.secrets.get("parental")
        return {"goto": "profiles/parental"} if need_pin else {
            "reload": True}

    def do_profile_delete(self, id):
        if id == self.state.active or len(self.state.profiles) < 2:
            raise ValueError("active profile")
        self.state.profiles = [p for p in self.state.profiles
                               if p["id"] != id]
        self.state.set_secret(f"pin:{id}", None)
        self.state.save()
        return {"goto": "profiles", "replace": True}

    def do_pin_set(self, slot, value):
        if not re.fullmatch(r"\d{4,8}", value):
            return {"error": True, "toast": self.state.t("pin_rule")}
        if slot != "parental" and not any(
                f"pin:{p['id']}" == slot for p in self.state.profiles):
            raise ValueError("slot")
        self.state.set_secret(slot, hash_pin(value))
        return {"goto": "profiles", "replace": True, "toast": "✓"}

    def do_pin_clear(self, slot):
        if slot == "parental" or slot.startswith("pin:"):
            self.state.set_secret(slot, None)
        return {"reload": True}

    def do_guest(self):
        self.state.start_guest()
        return {"home": True, "boot": True}

    # -- onboarding ----------------------------------------------------------------------------------
    def do_onboard_language(self, value):
        self.do_set("language", value)
        return {"goto": "welcome/country", "boot": True}

    def do_onboard_country(self, value):
        self.do_set("country", value)
        self.spawn("wifi-first", lambda: (device.wifi_country(value), setattr(
            self, "wifi_cache", device.wifi_scan())))
        zone = self.country_zone(value)
        if zone:
            self.do_set("timezone", zone)
        return {"goto": "welcome/wifi"}

    @staticmethod
    def country_zone(country):
        """Main time zone of a country, from the tz database."""
        try:
            table = Path("/usr/share/zoneinfo/zone.tab").read_text()
        except OSError:
            return ""
        big = {"US": "America/New_York", "CA": "America/Toronto",
               "BR": "America/Sao_Paulo", "AU": "Australia/Sydney",
               "RU": "Europe/Moscow", "MX": "America/Mexico_City",
               "ES": "Europe/Madrid", "PT": "Europe/Lisbon"}
        if country in big:
            return big[country]
        return next((ln.split("\t")[2].strip() for ln in table.splitlines()
                     if ln.startswith(country + "\t")), "")

    def do_onboard_done(self):
        self.state.onboarded = True
        self.state.save()
        # Without another network the phone may be the only remote.
        if self.hotspot and device.network_status():
            self.stop_hotspot()
        return {"home": True, "boot": True}

    def do_onboard_check(self):
        return {**self.do_onboard_done(), "home": False, "goto": "checkup"}

    def do_tour(self):
        return {"goto": "welcome/tour"}

    # -- system -------------------------------------------------------------------------------------------
    def check_update(self, manual=True):
        found = self.ota.check(self.state.settings["updateChannel"])
        if found:
            self.toast(self.state.t("update_available",
                                    version=found["version"]), "update")
        elif manual:
            self.toast(self.state.t("up_to_date"), "check")
        if self.needs_youtube_tool():
            self.update_youtube_tool()

    def update_youtube_tool(self):
        """YouTube changes often: fetch the current official yt-dlp
        (checksum verified) instead of the frozen Debian one."""
        base = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
        sums = content.fetch_text(self.opener, base + "SHA2-256SUMS")
        want = re.search(r"^([0-9a-f]{64})\s+yt-dlp$", sums, re.M).group(1)
        folder = self.state.dir / "bin"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / "yt-dlp"
        if dest.exists() and self.ota.sha256(dest) == want:
            return self.unpack_youtube_tool(dest, want)
        tmp = folder / "yt-dlp.new"
        self.ota._download(base + "yt-dlp", tmp)
        if self.ota.sha256(tmp) != want:
            tmp.unlink()
            raise ValueError("yt-dlp checksum mismatch")
        tmp.chmod(0o755)
        os.replace(tmp, dest)
        self.unpack_youtube_tool(dest, want)

    @staticmethod
    def unpack_youtube_tool(archive, digest):
        """Compiled once here instead of at each start."""
        ready = archive.parent / f"yt-{digest[:16]}"
        if ready.exists():
            return
        tmp = archive.parent / "unpacking"
        shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
        keep = ("youtube", "__init__.py", "common.py", "extractors.py",
                "lazy_extractors.py", "commonmistakes.py", "generic.py",
                "openload.py", "dailymotion.py", "francetv.py")
        lib = tmp / "yt_dlp"
        compile_gently(*(p for p in lib.iterdir() if p.name != "extractor"),
                       *(lib / "extractor" / name for name in keep))
        old = list(archive.parent.glob("yt-*/"))
        tmp.chmod(0o755)
        os.replace(tmp, ready)
        for folder in old:
            shutil.rmtree(folder, ignore_errors=True)

    def do_free_tv(self):
        self.state.data["freeTv"] = not self.state.data.get("freeTv", True)
        self.state.save()
        self.load_channels(False)
        return {"reload": True}

    def do_typing(self, title="", secret=False, digits=False):
        """The TV shows a text field: phones offer their keyboard."""
        self.typing = {"title": str(title)[:120], "secret": bool(secret),
                       "digits": bool(digits), "id": time.time()
                       } if title else None
        if title and self.state.settings["remoteServer"]:
            url = self.remote_url()
            return {"phone": url.split("?")[0],
                    "qr": f"/qr.png?c={self.pair_code}"} if url else {}
        return {}

    def do_sound_test(self):
        def work():
            card, s = self.sound_card(), self.state.settings
            if card:
                device.ready_card(card, s["volume"], s["muted"])
            device.as_user(["mpv", "--no-config", "--no-video",
                            "--no-terminal",
                            *player.tv_sound(card),
                            "av://lavfi:sine=frequency=520:duration=1.5"],
                           timeout=15)
        self.spawn("sound-test", work)
        return {"toast": "♪"}

    def do_ota_check(self):
        self.spawn("update", self.check_update)
        return {"reload": True, "toast": "…"}

    def do_ota_apply(self):
        def work():
            found = self.ota.check(self.state.settings["updateChannel"])
            result = self.ota.apply(found) if found else {"ok": False}
            if not result["ok"]:
                error = result.get("error") or self.state.t("up_to_date")
                if "signature" in error:
                    error = self.state.t("update_refused")
                self.toast(error, "warning")
                return
            device.run(["systemctl", "reboot"])
        self.spawn("ota", work)
        return {"reload": True, "toast": self.state.t("installing")}

    def do_ota_rollback(self):
        result = self.ota.rollback()
        if not result["ok"]:
            return {"error": True, "toast": self.state.t("no_backup")}
        device.run(["systemctl", "reboot"])
        return {}

    def do_restart_ui(self):
        device.run(["systemctl", "restart", "--no-block",
                    "plumetv-shell.service"])
        return {}

    def do_reboot(self):
        device.run(["systemctl", "reboot"])
        return {}

    def do_standby(self):
        """TV off through CEC, Pi stays ready."""
        self.stop_running()
        if self.state.settings["cecSleep"]:
            self.spawn("cec", device.cec_standby)
        self.emit("sleep")
        return {}

    def do_shutdown(self):
        device.run(["systemctl", "poweroff"])
        return {}

    def do_factory_reset(self):
        self.stop_running()
        self.spotify.switch_off()
        for name in ("state.json", "secrets.json", "installed.json",
                     "guide.db", "ideas.json"):
            for end in (".good", ""):  # the second copy first
                (self.state.dir / (name + end)).unlink(missing_ok=True)
        (self.home / moonlight.CONF).unlink(missing_ok=True)
        shutil.rmtree(self.home / "web", ignore_errors=True)
        device.run(["systemctl", "reboot"])
        os.kill(os.getpid(), signal.SIGKILL)  # never save the old state

    def do_backup(self):
        drives = self.drives()
        if not drives:
            return {"error": True, "toast": self.state.t("plug_usb")}
        dest = Path(drives[0]["path"]) / "plumetv-backup.json"
        dest.write_text(json.dumps(self.state.export(), indent=1),
                        encoding="utf-8")
        os.sync()
        return {"toast": f"✓ {dest.name}"}

    def do_restore(self):
        for drive in self.drives():
            source = Path(drive["path"]) / "plumetv-backup.json"
            if source.exists():
                self.state.restore(json.loads(source.read_text("utf-8")))
                self.spawn("channels", self.load_channels)
                return {"home": True, "boot": True, "toast": "✓"}
        return {"error": True, "toast": self.state.t("no_backup")}

    def do_wallpaper(self, id="", url=""):
        s = self.state.settings
        if url:
            if not url.startswith("https://"):
                raise ValueError("url")
            s["wallpaperUrl"] = url
        else:
            s["wallpaper"], s["wallpaperUrl"] = id, ""
        self.state.save()
        return {"reload": True, "boot": True}

    def do_wallpaper_search(self, value):
        return {"goto": "settings/wallpaper/"
                + urllib.parse.quote(value.strip(), safe="")}


def is_lan(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_private or ip.is_loopback or ip.is_link_local
