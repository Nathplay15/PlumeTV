"""Launcher screens: home, live TV, search, store, settings, profiles,
first-boot wizard. Built-in apps are in content.py."""
import time
import urllib.parse
from datetime import datetime

from . import content, device, ota, spotify
from .state import CHOICES, RANGES
from .widgets import act, ask, fold, go, item, row, screen

WALLPAPERS = ("aurora", "midnight", "ocean", "sunset", "forest", "ember",
              "plum", "mono")
COUNTRIES = ("FR BE CH LU GB IE US CA DE AT ES PT IT NL PL CZ SK HU RO GR "
             "SE NO DK FI TR UA RU IL SA AE EG MA DZ TN ZA NG IN ID MY SG "
             "TH VN PH JP KR CN TW HK AU NZ BR MX AR CL CO").split()
CATEGORY_ICONS = {"media": "video", "music": "music", "games": "game",
                  "web": "web", "utilities": "settings", "home": "home",
                  "photos": "image", "reading": "file",
                  "communication": "profiles", "education": "star",
                  "system": "system"}


def problem(core, text, help="", network=False):
    t = core.state.t
    buttons = [item(t("retry"), {"reload": True}, icon="restart")]
    if network:
        buttons.append(item(t("network"), go("settings/network"),
                            icon="wifi"))
    return screen("", [row("", buttons, "wide")], hero={
        "title": text, "text": help, "icon": "warning"})


def hint(core, key):
    """One line under a setting that its name does not explain."""
    return core.state.strings().get(f"hint_{key}")


def app_item(core, app, menu=True, **kw):
    t = core.state.t
    entry = item(core.app_name(app["id"]), act("open", id=app["id"]),
                 id=app["id"], color=app.get("color"),
                 image=f"/logo/{app['id']}.png", kind="app", **kw)
    if f"install:{app['id']}" in core.jobs:
        entry["badge"] = "…"
    if menu:
        entry["menu"] = [
            item(t("details"), go(f"store/app/{app['id']}"), icon="about"),
            item(t("move_first"), act("move_first", id=app["id"]),
                 icon="sort"),
            item(t("move_left"), act("move", id=app["id"], delta=-1), icon="back"),
            item(t("move_right"), act("move", id=app["id"], delta=1), icon="next")]
    return entry


def channel_item(core, ch, epg):
    t = core.state.t
    slot = epg.get(ch["tvg"], [])
    cur = slot[0] if slot and slot[0]["start"] <= time.time() else None
    fav = f"tv:{ch['id']}" in core.state.profile["favorites"]
    quoted = urllib.parse.quote(ch["id"], safe="")
    return item(ch["name"], act("channel", id=ch["id"]), id=f"tv:{ch['id']}",
                image=ch["logo"], icon="live",
                subtitle=cur["title"] if cur else ch["group"],
                badge="★" if fav else None,
                progress=round(100 * (time.time() - cur["start"]) / max(
                    1, cur["stop"] - cur["start"])) if cur else None,
                menu=[item(t("favorites"), act("favorite", id=ch["id"]),
                           icon="star"),
                      item(t("epg"), go(f"guide/{quoted}"), icon="clock")])


# ---- home ------------------------------------------------------------------
def home(core, parts, query):
    t, p = core.state.t, core.state.profile
    rows = []
    if core.now_playing:
        rows.append(row(t("now_playing"), [item(
            core.now_playing["title"], act("stop"), icon="stop",
            subtitle=t("stop"))], "wide"))
    cont = [item(c["title"], act("play", **{k: c[k] for k in (
        "url", "title", "app", "key", "image", "audio", "yt") if k in c},
        start=c["position"]), image=c["image"], icon="play", id=c["key"],
        progress=round(100 * c["position"] / max(1, c["duration"])),
        subtitle=f"{max(1, (c['duration'] - c['position']) // 60)} min "
                 + t("left"),
        menu=[item(t("delete"), act("forget_position", key=c["key"]),
                   icon="trash")]) for c in p["continue"]]
    big, ideas = core.ideas.rows()
    apps = [app_item(core, a) for a in core.ordered_apps()]
    if not p["kids"] or not core.state.locked:
        apps.append(item(t("store"), go("store"), icon="plus", id="add",
                         color="#2a3048", kind="app"))
    favs = [c for c in core.channels
            if f"tv:{c['id']}" in p["favorites"]]
    epg = core.guide.now_next() if favs else {}
    music = spotify.player_row(core)
    rows += [row(t("for_you"), big, "banner"),
             row(t("apps"), apps, "app"), row("Spotify", music, "wide"),
             row(t("continue_watching"), cont, "video"),
             row(t("favorites"), [channel_item(core, c, epg)
                                  for c in favs], "channel"), *ideas]
    country = core.state.settings["country"]
    if not p["kids"]:
        rows.append(row(t("popular_in_country", country=country or "—"), [
            app_item(core, a, menu=False) for a in popular(core)[:12]], "app"))
    # The applications stay under the finger, whatever is above them.
    return screen("", rows, home=True, focus=apps[0]["id"] if apps else None)


def popular(core):
    """Not installed yet: local apps first, then worldwide ones."""
    country = core.state.settings["country"]
    apps = [a for a in core.store.available(core.state.profile["kids"])
            if not core.is_installed(a["id"])
            and (country in a["countries"] or "*" in a["countries"])]
    return sorted(apps, key=lambda a: (country not in a["countries"],
                                       a["type"] not in ("web", "kodi"),
                                       not a.get("logo"),
                                       a.get("rank", 99), a["name"].lower()))


# ---- live TV ------------------------------------------------------------------
def live_tv(core, parts, query):
    t = core.state.t
    if not core.channels:
        busy = "channels" in core.jobs
        return screen(t("live_tv"), [row("", [item(
            t("add_playlist"), act("playlist_add", ask(
                t("playlist_url"), "https://")), icon="plus",
            subtitle="M3U / M3U8"),
            item("IPTV", go("app/iptv"), icon="settings",
                 subtitle=t("playlists"))], "wide")],
            hero={"title": t("loading") if busy else t("no_channels"),
                  "text": "" if busy else t("no_channels_help"),
                  "icon": "live"}, refresh=3 if busy else None)
    epg = core.guide.now_next()
    favs = core.state.profile["favorites"]
    groups = {}
    for ch in core.channels:
        groups.setdefault(ch["group"] or "TV", []).append(ch)
    rows = [row(t("favorites"), [channel_item(core, c, epg)
                                 for c in core.channels
                                 if f"tv:{c['id']}" in favs], "channel")]
    if len(parts) > 1:
        chosen = groups.get(parts[1], [])
        return screen(parts[1], [row("", [channel_item(core, c, epg)
                                          for c in chosen], "grid")])
    for name, chans in list(groups.items())[:30]:
        shown = [channel_item(core, c, epg) for c in chans[:20]]
        if len(chans) > 20:
            shown.append(item(f"+{len(chans) - 20}", go(
                "live/" + urllib.parse.quote(name, safe="")), icon="next",
                id=f"more:{name}"))
        rows.append(row(name, shown, "channel"))
    recs = [r for r in core.state.data.get("recordings", [])]
    marks = {"planned": "clock", "running": "record", "done": "play",
             "failed": "warning", "missed": "warning"}
    rows.append(row(t("recordings"), [item(
        r["title"], act("play", url=r["file"], title=r["title"],
                        key=r["file"], app="iptv") if r["state"] == "done"
        else act("record_cancel", id=r["id"]), icon=marks[r["state"]],
        id=r["id"], subtitle=datetime.fromtimestamp(r["start"]).strftime(
            "%d/%m %H:%M"),
        menu=[item(t("delete"), act("record_cancel", id=r["id"]),
                   icon="trash")]) for r in recs], "wide"))
    rows.append(row("", [item(t("playlists"), go("app/iptv"),
                              icon="settings")], "wide"))
    return screen(t("live_tv"), rows)


def guide(core, parts, query):
    t, now = core.state.t, int(time.time())
    ch = next(c for c in core.channels if c["id"] == parts[1])
    entries = []
    for p in core.guide.day(ch["tvg"], now - 86400 if ch["catchup"]
                            else now, now + 86400):
        label = datetime.fromtimestamp(p["start"]).strftime("%H:%M")
        common = dict(id=str(p["start"]), subtitle=f"{label} · "
                      f"{(p['stop'] - p['start']) // 60} min")
        if p["stop"] < now:
            url = content.live.catchup_url(ch, p["start"], p["stop"])
            if url:
                entries.append(item(p["title"], act(
                    "play", url=url, title=p["title"], app="iptv",
                    key=f"replay:{ch['id']}:{p['start']}"), icon="history",
                    badge=t("catchup"), **common))
        elif p["start"] <= now:
            entries.append(item(p["title"], act("channel", id=ch["id"]),
                                icon="play", badge=t("live"), **common))
        else:
            entries.append(item(p["title"], act(
                "record", id=ch["id"], start=p["start"], stop=p["stop"],
                title=p["title"]), icon="record", **common))
    return screen(ch["name"], [row(t("epg"), entries, "list")],
                  empty=t("no_guide"))


def programme_item(core, channel, p):
    """A programme of the guide: watched now, or recorded later."""
    start = datetime.fromtimestamp(p["start"])
    now = p["start"] <= time.time()
    return item(p["title"], act("channel", id=channel["id"]) if now else act(
        "record", id=channel["id"], start=p["start"], stop=p["stop"],
        title=p["title"]), icon="play" if now else "record",
        id=f"{channel['id']}:{p['start']}", subtitle=channel["name"] + " · "
        + (core.state.t("live") if now else start.strftime("%d/%m %H:%M")))


# ---- search ---------------------------------------------------------------------
def search(core, parts, query):
    t, text = core.state.t, query.get("q", "").strip()
    out = {"title": t("search"), "layout": "search", "query": text,
           "rows": []}
    if not text:
        return out
    needle = fold(text)
    # Installed first, then names starting with the text.
    apps = sorted((a for a in core.store.available(
        core.state.profile["kids"]) if needle in fold(
            core.app_name(a["id"]) + " " + a["name"])),
        key=lambda a: (not core.is_installed(a["id"]),
                       not fold(a["name"]).startswith(needle), a["name"]))
    chans = [c for c in core.channels if needle in fold(c["name"])]
    epg = core.guide.now_next() if chans else {}
    rows = [row(t("apps"), [app_item(core, a) for a in apps[:20]], "app"),
            row(t("live_tv"), [channel_item(core, c, epg)
                               for c in chans[:20]], "channel")]
    more = False
    if len(text) > 2:
        by_guide = {c["tvg"]: c for c in core.channels if c["tvg"]}
        rows.append(row(t("epg"), [programme_item(core, by_guide[p[
            "channel"]], p) for p in core.guide.find(text)
            if p["channel"] in by_guide], "wide"))
        found, more = core.search_wide(text)
        rows += found
    quoted = urllib.parse.quote(text, safe="")
    rows.append(row(t("search_in"), [item(
        core.app_name(a), go(f"app/{a}/q/{quoted}"), icon=i, id=f"in:{a}")
        for a, i in (("youtube-lite", "video"), ("radio", "mic"),
                     ("music", "music")) if core.is_installed(a)] + [item(
            core.app_name(a["id"]), act("open", id=a["id"], search=text),
            icon="search", id=f"in:{a['id']}") for a in core.ordered_apps()
            if a["install"].get("search")], "wide"))
    if more:  # the interface asks again in a moment
        out["more"] = True
    out["rows"] = [r for r in rows if r["items"]]
    return out


# ---- store --------------------------------------------------------------------------
def store(core, parts, query):
    t = core.state.t
    if core.state.locked:
        return locked(core)
    if parts[1:2] == ["app"]:
        return store_app(core, *parts[2:4])
    apps = core.store.available(core.state.profile["kids"])
    if len(parts) > 1:
        chosen = [a for a in apps if a["category"] == parts[1]
                  or parts[1] == "all"]
        chosen.sort(key=lambda a: (not a.get("logo"), a["name"].lower()))
        title = t("all_apps") if parts[1] == "all" else t(f"cat_{parts[1]}")
        return screen(title, [row("", [app_item(core, a, menu=False)
                                       for a in chosen], "appgrid")])
    country = core.state.settings["country"]
    local = [a for a in popular(core) if country in a["countries"]]
    world = [a for a in popular(core) if country not in a["countries"]]
    cats = sorted({a["category"] for a in apps})
    rows = [row(t("popular_in_country", country=country or "—"),
                [app_item(core, a, menu=False) for a in local[:20]], "app"),
            row(t("popular"), [app_item(core, a, menu=False) for a in
                               world[:24]], "app"),
            row(t("categories"), [item(t("all_apps"), go("store/all"),
                                       icon="store", subtitle=str(len(apps)))]
                + [item(t(f"cat_{c}"), go(f"store/{c}"),
                        icon=CATEGORY_ICONS.get(c, "list"), id=c,
                        subtitle=str(sum(a["category"] == c for a in apps)))
                   for c in cats], "wide"),
            row(t("installed"), [app_item(core, a) for a in
                                 core.ordered_apps()], "app")]
    return screen(t("store"), rows, subtitle=t(
        "store_count", count=len(apps), model=core.boot_model()))


def remote_style(app):
    install = app["install"]
    if app["type"] == "web":
        return "tv" if install.get("tv") else "web"
    if app["type"] == "kodi":
        return "keys"
    return "game" if app["category"] == "games" else \
        install.get("input", "pointer")


def remote_help(core, app):
    """How this app is driven, in plain words."""
    t, style = core.state.t, remote_style(app)
    lines = {"tv": ["help_keys", "help_back"],
             "web": ["help_web", "help_ok", "help_video", "help_menu",
                     "help_back", "help_board"],
             "pointer": ["help_pointer", "help_ok2", "help_menu", "help_back",
                         "help_phone"],
             "keys": ["help_keys", "help_menu", "help_back", "help_phone"],
             "game": ["help_game", "help_menu", "help_back"]}[style]
    # Some programs keep Menu for themselves.
    if app["type"] == "kodi" or \
            "menu" in (app["install"].get("remote") or {}):
        lines.remove("help_menu")
    return "\n".join("•  " + t(k) for k in lines)


def store_app(core, app_id, page=""):
    t, app = core.state.t, core.store.catalog[app_id]
    here = core.is_installed(app_id)
    if page == "remote":
        return screen("", [row("", [item(
            t("open"), act("open", id=app_id) if here else
            go(f"store/app/{app_id}"), icon="play")], "wide")], hero={
            "title": t("with_remote"), "subtitle": core.app_name(app_id),
            "text": remote_help(core, app), "image": f"/logo/{app_id}.png",
            "color": app.get("color")})
    busy = f"install:{app_id}" in core.jobs
    install = app["install"]
    buttons = []
    if busy:
        buttons.append(item(t("installing"), None, icon="download"))
    elif here:
        needs_url = install.get("ask_url")
        saved = core.state.data.get("urls", {}).get(app_id, "")
        if not needs_url or saved:
            buttons.append(item(t("open"), act("open", id=app_id),
                                icon="play"))
        if needs_url:
            buttons.append(item(t("server"), act("app_url", ask(
                t("server"), saved or install.get("example", "")), id=app_id),
                icon="link", subtitle=saved))
        account = install.get("account")
        if account:
            known = core.state.secrets.get(f"app:{app_id}", {})
            name = known.get(account["user"], "")
            buttons += [item(t("account_mail"), act("app_account", ask(
                t("account_mail"), name), id=app_id, field="user"),
                icon="profile", subtitle=name),
                item(t("password"), act("app_account", ask(
                    t("password"), secret=True), id=app_id, field="password"),
                    icon="key", subtitle="●" * len(known.get(
                        account["password"], "")))]
        elif app["type"] == "kodi":
            buttons.append(item(t("app_settings"), act(
                "open", id=app_id, settings=True), icon="settings"))
        if app["type"] == "web":
            buttons.append(item(t("clear_data"), act(
                "clear_data", confirm=t("clear_data") + " ?", id=app_id),
                icon="restore"))
        buttons.append(item(t("uninstall"), act(
            "uninstall", confirm=t("uninstall") + " ?", id=app_id),
            icon="trash"))
    elif core.state.model not in app["models"]:
        buttons.append(item(t("not_supported"), None, icon="warning"))
    else:
        size = max(1, round(app["size_kb"] / 1024))
        buttons.append(item(t("install"), act("install", id=app_id),
                            icon="download", subtitle=f"~{size} MB"))
    if app["type"] != "native":
        buttons.append(item(t("with_remote"), go(
            f"store/app/{app_id}/remote"), icon="about"))
    facts = " · ".join([t(f"cat_{app['category']}"), "" if app["type"] == "web"
                        else app["license"],
                        ", ".join(t(f"perm_{p}") for p in app["permissions"]
                                  if p != "none")])
    return screen(core.app_name(app_id), [row("", buttons, "wide")], hero={
        "title": core.app_name(app_id), "subtitle": facts.strip(" ·"),
        "text": describe(core, app), "image": f"/logo/{app_id}.png",
        "color": app.get("color")}, refresh=2 if busy else None)


def describe(core, app):
    """Web services share one translated text; the others have a
    description in English and French."""
    t = core.state.t
    if app["type"] == "web":
        return t("web_note") + (" " + t("web_note_drm") if app["drm"]
                                else "")
    if app["type"] == "kodi":
        notes = ["kodi_note"]
        if app["install"].get("account"):
            notes.append("kodi_note_account")
        if app["install"].get("sd"):
            notes.append("web_note_drm")
        return " ".join(t(n) for n in notes)
    extra = core.descriptions().get(core.state.settings["language"], {})
    return extra.get(app["id"], app["description"])


# ---- settings ----------------------------------------------------------------------------
def control(core, key, label, icon=None, fmt=None):
    """Toggle, choice or range row bound to a setting."""
    s, t = core.state.settings, core.state.t
    value = s[key]
    if isinstance(value, bool):
        return item(label, act("toggle", key=key), icon=icon, id=key,
                    subtitle=hint(core, key),
                    value=t("on") if value else t("off"),
                    control={"type": "toggle", "on": value})
    fmt = fmt or (lambda v: str(v))
    if key in RANGES:
        lo, hi, step = RANGES[key]
        return item(label, None, icon=icon, id=key, value=fmt(value),
                    subtitle=hint(core, key), control={"type": "range", "key": key, "value": value,
                             "min": lo, "max": hi, "step": step})
    return item(label, None, icon=icon, id=key, value=fmt(value),
                subtitle=hint(core, key), control={"type": "choice", "key": key, "value": value,
                         "options": [{"value": o, "label": fmt(o)}
                                     for o in CHOICES[key]]})


def choice(core, key, label, options, icon=None):
    value = core.state.settings[key]
    shown = dict(options).get(value, value)
    return item(label, None, icon=icon, id=key, value=str(shown),
                subtitle=hint(core, key), control={"type": "choice", "key": key, "value": value,
                         "options": [{"value": v, "label": lab}
                                     for v, lab in options]})


def settings(core, parts, query):
    t, s = core.state.t, core.state.settings
    if core.state.locked:
        return locked(core)
    section = parts[1] if len(parts) > 1 else ""
    minutes = lambda v: f"{v} min" if v else t("off")  # noqa: E731
    word = lambda v: t(f"opt_{v}")  # noqa: E731
    if not section:
        links = device.network_status()
        net = links[0]["name"] if links else t("offline")
        cards = [("network", "wifi", "network", net),
                 ("display", "display", "display", None),
                 ("sound", "sound", "sound", f"{s['volume']} %"),
                 ("personalize", "personalize", "personalize", None),
                 ("devices", "bluetooth", "controllers", None),
                 ("profiles", "profiles", "profiles",
                  core.state.profile["name"]),
                 ("accessibility", "accessibility", "accessibility", None),
                 ("language", "language", "language", t("_name")),
                 ("system", "system", "system", None),
                 ("updates", "update", "updates",
                  core.ota.current_version()),
                 ("about", "about", "about", None)]
        return screen(t("settings"), [row("", [item(
            t(label), go("profiles" if sid == "profiles"
                         else f"settings/{sid}"), icon=icon, id=sid,
            subtitle=sub) for sid, icon, label, sub in cards], "settings")])
    if section == "network":
        return network(core)
    if section == "wallpaper":
        return wallpapers(core, parts)
    if section == "language":
        langs = core.languages()
        return screen(t("language"), [row("", [item(
            n["name"], act("set", key="language", value=n["code"]),
            id=n["code"], badge="✓" if n["code"] == s["language"] else None,
            icon="language") for n in langs], "tile")])
    if section == "country":
        return screen(t("country"), [row("", [item(
            country_name(core, c), act("set", key="country", value=c), id=c,
            badge="✓" if c == s["country"] else None, subtitle=c)
            for c in COUNTRIES], "tile")])
    if section == "timezone":
        return timezones(core, parts)
    if section == "display":
        core.modes_cache = device.display_modes()
        options = [("auto", "Auto")] + [(m, m) for m in core.modes_cache]
        rows = [choice(core, "resolution", t("resolution"), options,
                       "display"),
                control(core, "overscan", t("overscan"), "display",
                        lambda v: f"{v} %"),
                *([control(core, "videoPlayer", t("video_player"), "video",
                           lambda v: {"auto": "Auto", "vlc": "VLC"}.get(v, v))]
                  if core.vlc_ready() else []),
                control(core, "nextEpisode", t("auto_next"), "next"),
                control(core, "nightMode", t("night_mode"), "night", word),
                control(core, "cecWake", t("cec_wake"), "power"),
                control(core, "cecSleep", t("cec_sleep"), "sleep")]
    elif section == "sound":
        sinks = [("auto", "Auto")] + [(k["name"], k["label"])
                                      for k in device.audio_sinks()]
        rows = [control(core, "volume", t("volume"), "sound",
                        lambda v: f"{v} %"),
                control(core, "muted", t("mute"), "mute"),
                choice(core, "audioOutput", t("audio_output"), sinks,
                       "sound"),
                item(t("checkup"), go("checkup"), icon="play",
                     subtitle=t("hint_checkup")),
                control(core, "eqPreset", t("equalizer"), "music", word),
                control(core, "audioDelayMs", t("audio_delay"), "clock",
                        lambda v: f"{v} ms"),
                control(core, "passthrough", t("passthrough"), "sound")]
    elif section == "personalize":
        rows = [control(core, "theme", t("theme"), "personalize", word),
                item(t("wallpaper_gallery"), go("settings/wallpaper"),
                     icon="image"),
                control(core, "homeIdeas", t("home_ideas"), "star"),
                control(core, "showClock", t("show_clock"), "clock"),
                control(core, "timeFormat", t("time_format"), "clock"),
                control(core, "showWeather", t("show_weather"), "weather"),
                item(t("city"), act("weather_place", ask(t("city"))),
                     icon="weather", value=(s["weatherPlace"] or {}).get(
                         "name", "—")),
                control(core, "screensaverMin", t("screensaver"), "sleep",
                        minutes)]
    elif section == "devices":
        return devices(core)
    elif section == "accessibility":
        rows = [control(core, "uiZoom", t("ui_zoom"), "search",
                        lambda v: f"{v} %"),
                control(core, "highContrast", t("high_contrast"),
                        "accessibility"),
                control(core, "reduceMotion", t("reduce_motion"),
                        "accessibility"),
                control(core, "subtitles", t("subtitles"), "subtitles"),
                control(core, "subtitleSize", t("subtitle_size"),
                        "subtitles", word),
                control(core, "subtitleColor", t("subtitle_color"),
                        "subtitles", word)]
    elif section == "system":
        used, total = device.disk_usage(core.state.dir)
        rows = [item(t("checkup"), go("checkup"), icon="check",
                     subtitle=t("hint_checkup")),
                item(t("country"), go("settings/country"), icon="country",
                     value=country_name(core, s["country"])),
                item(t("timezone"), go("settings/timezone"), icon="clock",
                     value=s["timezone"] or "UTC"),
                control(core, "sleepTimerMin", t("sleep_timer"), "sleep",
                        minutes),
                control(core, "castReceiver", t("cast_receiver"), "cast"),
                control(core, "guestSessionMin", t("guest_session"), "guest",
                        minutes),
                item(t("storage"), None, icon="storage", value=(
                    f"{used / 1e9:.1f} / {total / 1e9:.1f} GB")),
                item(t("backup_settings"), act("backup"), icon="storage",
                     value="USB"),
                item(t("import_settings"), act("restore", confirm=t(
                    "import_settings") + " ?"), icon="restore", value="USB"),
                item(t("replay_tour"), act("tour"), icon="star"),
                item(t("report"), go("report"), icon="qr",
                     subtitle=t("hint_report")),
                item(t("app_repair_mode"), go("app/repair-mode"),
                     icon="restore", subtitle=t("hint_repair")),
                item(t("restart"), act("reboot", confirm=t("restart") + " ?"),
                     icon="restart"),
                item(t("shutdown"), act("shutdown", confirm=t(
                    "shutdown") + " ?"), icon="power")]
    elif section == "updates":
        found = core.ota.load_state().get("available")
        rows = [item(t("current_version", version=core.ota.current_version()),
                     None, icon="about", id="version",
                     subtitle=t("updates_signed") if ota.public_keys(
                         core.ota.pubkey) else None)]
        if found:
            rows.append(item(t("update_available", version=found["version"]),
                             act("ota_apply", confirm=t("install") + " ?"),
                             icon="download", id="apply",
                             value=t("install")))
        rows += [item(t("check_updates"), act("ota_check"), icon="update",
                      value="…" if "update" in core.jobs else None),
                 item(t("upgrade_now"), act("upgrade_now"), icon="download",
                      id="upgrade", subtitle=core.provision_error or
                      t("hint_upgrade"), value="…" if "upgrade" in core.jobs
                      or "provision" in core.jobs else None),
                 control(core, "autoUpdates", t("auto_updates"), "update"),
                 control(core, "updateChannel", t("update_channel"), "list",
                         word)]
    else:
        section = "about"
        rows = [item(core.boot_model(), None, icon="system", id="model"),
                item(t("current_version", version=core.ota.current_version()),
                     None, icon="about", id="version"),
                item(device.lan_address() or t("offline"), None, icon="wifi",
                     id="ip"),
                item(t("licenses"), go("settings/licenses"), icon="file")] \
            if parts[1] != "licenses" else []
        if not rows:
            return {"title": t("licenses"), "layout": "text", "rows": [],
                    "text": (core.state.root / "catalog/logos/README.md")
                    .read_text(encoding="utf-8")}
    title = {"devices": "controllers"}.get(section, section)
    return screen(t(title), [row("", rows, "list")],
                  refresh=3 if section == "updates" and core.jobs else None)


def checkup(core, parts, query):
    """Sound and picture, one question at a time."""
    t = core.state.t
    step = parts[1] if len(parts) > 1 else "sound"
    if step == "sound":
        outputs = core.check_outputs()
        n = min(int(parts[2]) if len(parts) > 2 else 0, len(outputs) - 1)
        names = {"auto": t("tv_output")} | {
            k["name"]: k["label"] for k in device.audio_sinks()}
        more = f"checkup/sound/{n + 1}" if n + 1 < len(outputs) \
            else "checkup/help"
        return screen("", [row("", [
            item(t("check_play"), act("check_sound", output=outputs[n]),
                 icon="play", id="play"),
            item(t("check_heard"), act("check_heard", output=outputs[n]),
                 icon="check", id="yes"),
            item(t("check_silent"), go(more), icon="mute", id="no")],
            "wide")], hero={
                "title": t("check_sound_q"), "icon": "sound",
                "subtitle": f"{n + 1}/{len(outputs)} · {names[outputs[n]]}",
                "text": t("check_sound_help")})
    if step == "picture":
        return screen("", [row("", [
            item(t("check_film"), act("check_picture"), icon="play",
                 id="play"),
            item(t("check_seen"), act("check_seen"), icon="check", id="yes"),
            item(t("check_black"), act("check_black"), icon="display",
                 id="no")], "wide")], hero={
                "title": t("check_picture_q"), "icon": "video",
                "text": t("check_picture_help")})
    good = step == "done"
    return screen("", [row("", [
        item(t("home"), go("home"), icon="home"),
        *([] if good else [
            item(t("check_again"), go("checkup"), icon="restart"),
            item(t("report"), go("report"), icon="qr", id="report",
                 subtitle=t("hint_report"))])], "wide")], hero={
            "title": t("check_done" if good else "check_failed"),
            "icon": "check" if good else "warning",
            "text": "" if good else t("check_failed_help")})


def report(core, parts, query):
    """The health of the box, read on a phone."""
    t, made = core.state.t, core.report
    usb = item(t("save_usb"), act("report_usb"), icon="storage", id="usb")
    if core.state.locked:
        return locked(core)
    if not made.alive or not made.text:
        core.spawn("report", made.make)
        return screen("", [], hero={"title": t("report"), "icon": "clock",
                                    "text": t("loading")}, refresh=1)
    url, again = made.url, item(t("report_again"), act("report"),
                                icon="restart", id="again")
    if not url:
        return screen("", [row("", [usb, again], "wide")], hero={
            "title": t("report"), "icon": "wifi", "text": t("report_usb")})
    return screen("", [row("", [again, usb], "wide")], hero={
        "title": t("report"), "plain": True, "poster": True,
        "image": f"/qr-page.png?name=report&v={made.token}",
        "text": f"{t('report_text')}\n{url.replace('http://', '')}"})


def network(core):
    t = core.state.t
    links = device.network_status()
    wired = [item("Ethernet", None, icon="ethernet", value="✓", id="eth")
             for link in links if link["type"] == "ethernet"]
    vpns = [item(v["name"], act("vpn", name=v["name"], on=not v["on"]),
                 icon="vpn", value=t("on") if v["on"] else t("off"))
            for v in device.vpn_list()]
    vpns += [item(p.name, act("vpn_import", path=str(p)), icon="plus",
                  id=str(p), value=t("import"))
             for p in device.vpn_files()]
    return screen(t("network"), [
        row("", wired, "list"), wifi_row(core),
        row("VPN", vpns, "list"),
        row("DNS", [control(core, "dns", "DNS", "globe")], "list")],
        refresh=2 if "wifi-scan" in core.jobs or "wifi-first" in core.jobs
        else None)


def wifi_row(core):
    t = core.state.t
    busy = "wifi-scan" in core.jobs or "wifi-first" in core.jobs
    nets = []
    for n in core.wifi_cache[:25]:
        if n["active"]:
            nets.append(item(n["ssid"], None, icon="wifi", value="✓",
                             id=n["ssid"], menu=[item(t("forget"), act(
                                 "wifi_forget", ssid=n["ssid"]),
                                 icon="trash")]))
            nets[-1]["open"] = {"menu": True}
        else:
            nets.append(item(n["ssid"], act("wifi_join", ask(
                f"{t('wifi_password')} · {n['ssid']}", secret=True, show=True)
                if n["secure"] else None, ssid=n["ssid"]), icon="wifi",
                id=n["ssid"], subtitle=t("secured")
                if n["secure"] else None, value=f"{n['signal']} %"))
    nets.append(item(t("searching") if busy else t("wifi_scan"),
                     act("wifi_scan"), icon="search", id="scan"))
    nets.append(item(t("hidden_network"), act("wifi_hidden", ask("SSID")),
                     icon="plus", id="hidden"))
    return row("Wi-Fi", nets, "list")


def wifi_hidden(core, parts, query):
    ssid = parts[2]
    t = core.state.t
    return screen(ssid, [row("", [item(t("wifi_password"), act(
        "wifi_join", ask(t("wifi_password"), secret=True, show=True),
        ssid=ssid),
        icon="key")], "list")])


def devices(core):
    t = core.state.t
    pads = core.inputs.devices() if core.inputs else []
    url = core.remote_url()
    bt = [item(d["name"], act("bt_remove" if d["paired"] else "bt_pair",
                              confirm=t("forget") + " ?" if d["paired"]
                              else None, mac=d["mac"]), icon="bluetooth",
               id=d["mac"], value="✓" if d["paired"] else None)
          for d in core.bt_cache]
    busy = "bt-scan" in core.jobs
    bt.append(item(t("searching") if busy else t("pair_bluetooth"),
                   act("bt_scan"), icon="search", id="scan",
                   subtitle=t("pair_bluetooth_desc")))
    return screen(t("controllers"), [
        row(t("phone_remote"), [
            control(core, "remoteServer", t("phone_remote"), "phone"),
            item(t("scan_qr"), go("remote"), icon="qr",
                 value=url.split("?")[0].replace("http://", ""))], "list"),
        row("Bluetooth", bt, "list"),
        row(t("gamepad"), [
            control(core, "gamepad", t("gamepad"), "game"),
            control(core, "buttonLayout", t("button_layout"), "game",
                    lambda v: t(f"opt_{v}")),
            control(core, "stickDeadzone", t("stick_deadzone"), "game",
                    lambda v: f"{v} %")], "list"),
        row(t("detected_devices"), [item(p, None, icon="check")
                                    for p in pads], "list")],
        refresh=2 if busy else None)


def remote(core, parts, query):
    t = core.state.t
    url = core.remote_url()
    if not url:
        return problem(core, t("offline"))
    return screen(t("phone_remote"), [], hero={
        "title": t("scan_qr"), "text": f"{url.split('?')[0]}\n"
        f"{t('code')} : {core.pair_code}", "image": "/qr.png",
        "poster": True, "plain": True})


def wallpapers(core, parts):
    t, s = core.state.t, core.state.settings
    built = [item(w.capitalize(), act("wallpaper", id=w), id=w,
                  image=f"/wallpaper/{w}.jpg",
                  badge="✓" if s["wallpaper"] == w and not s["wallpaperUrl"]
                  else None) for w in WALLPAPERS]
    rows = [row("PlumeTV", built, "video")]
    if len(parts) > 2:
        data = core.cached(f"wp:{parts[2]}", 3600, lambda: core.http.json(
            "https://api.openverse.org/v1/images/?license_type=all&size=large"
            "&page_size=20&aspect_ratio=wide&q="
            + urllib.parse.quote(parts[2])))
        rows.insert(0, row(parts[2], [item(
            r.get("title") or "", act("wallpaper", url=r["url"]), id=r["id"],
            image=r.get("thumbnail"),
            subtitle=f"{r.get('creator') or ''} · "
                     f"{(r.get('license') or '').upper()}")
            for r in data.get("results", [])
            if r.get("url", "").startswith("https://")], "video"))
    rows.append(row("Openverse", [item(t("online_wallpapers"), act(
        "wallpaper_search", ask(t("online_wallpapers"), "mountain")),
        icon="search")], "wide"))
    return screen(t("wallpaper_gallery"), rows)


def timezones(core, parts):
    t = core.state.t
    try:
        with open("/usr/share/zoneinfo/zone.tab", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        zones = sorted(ln.split("\t")[2] for ln in lines
                       if ln and ln[0] != "#")
    except OSError:
        zones = ["UTC", "Europe/Paris", "America/New_York"]
    areas = sorted({z.split("/")[0] for z in zones})
    if len(parts) < 3:
        return screen(t("timezone"), [row("", [item(
            a, go(f"settings/timezone/{a}"), icon="globe")
            for a in areas], "tile")])
    return screen(parts[2], [row("", [item(
        z.split("/", 1)[-1].replace("_", " "), act(
            "set", key="timezone", value=z), id=z, icon="clock",
        badge="✓" if z == core.state.settings["timezone"] else None)
        for z in zones if z.startswith(parts[2] + "/")], "tile")])


# ---- profiles -------------------------------------------------------------------------------
def locked(core):
    t = core.state.t
    return screen("", [row("", [item(t("enter_pin"), act(
        "unlock", ask(t("enter_pin"), secret=True, digits=True)),
        icon="unlock")], "wide")], hero={
            "title": t("parental_locked"), "icon": "lock"})


def profiles(core, parts, query):
    t, state = core.state.t, core.state
    if parts[1:2] == ["parental"]:
        return screen(t("parental_pin"), [row("", [item(
            t("choose_pin"), act("pin_set", ask(t("choose_pin"), secret=True,
                                                digits=True),
                                 slot="parental"), icon="lock"),
            item(t("later"), go("profiles"), icon="next")], "wide")], hero={
                "title": t("parental_pin"), "text": t("parental_help"),
                "icon": "lock"})
    if parts[1:2] == ["edit"]:
        p = next(x for x in state.profiles if x["id"] == parts[2])
        if state.locked:
            return locked(core)
        has = f"pin:{p['id']}" in state.secrets
        return screen(p["name"], [row("", [
            item(t("choose_pin"), act("pin_set", ask(
                t("choose_pin"), secret=True, digits=True),
                slot=f"pin:{p['id']}"), icon="lock"),
            item(t("remove_pin"), act("pin_clear", slot=f"pin:{p['id']}"),
                 icon="unlock") if has else item("", None),
            item(t("delete"), act("profile_delete", confirm=t(
                "delete") + " ?", id=p["id"]), icon="trash") if p["id"] != state.active
            and not p["guest"] else item("", None)], "wide")])
    cards = []
    for p in state.profiles:
        pin = f"pin:{p['id']}" in state.secrets
        gate = p["id"] != state.active and (pin or state.locked)
        cards.append(item(p["name"], act("profile", ask(
            t("enter_pin"), secret=True, digits=True) if gate else None,
            id=p["id"]), id=p["id"], icon="kids" if p["kids"] else
            "guest" if p["guest"] else "profile",
            badge="✓" if p["id"] == state.active else "PIN" if pin else None,
            color={True: "#f5a524"}.get(p["kids"], "#5b6ee1"),
            menu=[item(t("edit"), go(f"profiles/edit/{p['id']}"),
                       icon="edit")]))
    kids = [] if state.locked or not any(
        p["kids"] for p in state.profiles) else [
        control(core, "kidsMinutes", t("kids_minutes"), "timer",
                lambda v: f"{v} min" if v else t("off")),
        control(core, "kidsBedtime", t("kids_bedtime"), "sleep",
                lambda v: t("off") if v == "off" else v)]
    extra = [] if state.locked else [
        item(t("add_profile"), act("profile_add", ask(t("add_profile"))),
             icon="plus"),
        item(t("kids_profile"), act("profile_add", ask(t("kids_profile")),
                                    kids=True), icon="kids"),
        item(t("guest_mode"), act("guest"), icon="guest",
             subtitle=f"{state.settings['guestSessionMin']} min"),
        item(t("parental_pin"), go("profiles/parental"), icon="lock",
             subtitle=t("on") if "parental" in state.secrets else t("off"))]
    return screen(t("profiles_hint"), [row("", cards, "square"),
                                       row("", extra, "wide"),
                                       *([row("", kids, "list")]
                                         if kids else [])])


# ---- first boot -----------------------------------------------------------------------------
def country_name(core, code):
    return core.countries().get(code, code or "—")


def welcome(core, parts, query):
    t = core.state.t
    step = parts[1] if len(parts) > 1 else "language"
    steps = ["language", "country", "wifi", "apps", "tour"]
    meta = {"wizard": True, "step": steps.index(step), "steps": len(steps)}
    nxt = {"language": "country", "country": "wifi", "wifi": "apps",
           "apps": "tour"}.get(step)
    if not core.state.onboarded and \
            core.state.data.get("start") != f"welcome/{step}":
        # A cut in the middle of the set-up continues where it was.
        core.state.data["start"] = f"welcome/{step}"
        core.state.save()
    if step == "language" and core.waiting_for_remote():
        meta["refresh"] = 2
        spot = core.hotspot
        if spot:
            meta["hero"] = {"title": t("no_remote"), "plain": True,
                            "poster": True, "image": "/qr-wifi.png",
                            "text": "\n".join([
                                f"1. {t('join_wifi')} {spot['ssid']}",
                                f"{t('password')} : {spot['password']}",
                                f"2. {t('open_page')} "
                                + core.remote_url().split("?")[0],
                                t("bt_remote_hint")])}
        elif core.contact_at > time.time() + 100 and core.remote_url():
            meta["hero"] = {"title": t("no_remote"), "plain": True,
                            "poster": True, "image": "/qr.png",
                            "text": f"{t('scan_qr')}\n"
                            f"{t('code')} : {core.pair_code}\n"
                            + t("bt_remote_hint")}
        else:
            meta["subtitle"] = t("use_tv_remote")
    elif step != "language" and core.last_phone and core.remote_url():
        # The phone changes network: say where to find the box again.
        meta["subtitle"] = (f"{t('phone_remote')} : "
                            f"{core.remote_url().split('?')[0]}"
                            f" · {t('code')} : {core.pair_code}")
    later = row("", [item(t("next") if step in ("wifi", "apps")
                          else t("later"), go(f"welcome/{nxt}"),
                          icon="next", id="next")], "wide")
    if step == "language":
        current = core.state.settings["language"]
        langs = sorted(core.languages(), key=lambda n: (
            n["code"] not in ("en", "fr", "es", "de"), n["name"]))
        return screen(t("welcome"), [row(t("language"), [item(
            n["name"], act("onboard_language", value=n["code"]),
            id=n["code"], badge="✓" if n["code"] == current else None)
            for n in langs], "tile")], focus=current, **meta)
    if step == "country":
        lang = core.state.settings["language"].upper()
        first = {"EN": "GB", "JA": "JP", "KO": "KR", "ZH": "CN", "UK": "UA",
                 "CS": "CZ", "DA": "DK", "SV": "SE", "EL": "GR", "HE": "IL",
                 "AR": "SA", "HI": "IN", "VI": "VN"}.get(lang, lang)
        order = sorted(COUNTRIES, key=lambda c: c != first)
        return screen(t("ob_country_q"), [row("", [item(
            country_name(core, c), act("onboard_country", value=c), id=c)
            for c in order], "tile")], **meta)
    if step == "wifi":
        links = device.network_status()
        if not core.wifi_cache and "wifi-first" not in core.jobs and \
                "wifi-scan" not in core.jobs and not links:
            core.do_wifi_scan()
        done = [item(x["name"], None, icon="check", value="✓",
                     id=f"link:{x['name']}") for x in links]
        return screen(t("ob_wifi_q"), [row("", done, "list"), later
                                       if links else row("", [], "wide"),
                                       wifi_row(core), row("", [], "wide")
                                       if links else later],
                      refresh=2, **meta)
    if step == "apps":
        picks = [a for a in popular(core) if a.get("logo")][:16]
        return screen(t("ob_apps_q"), [row("", [{**app_item(
            core, a, menu=False), "open": act("install", id=a["id"])}
            for a in picks], "appgrid"), later], **meta)
    cards = [("home", "tour_home"), ("search", "tour_search"),
             ("store", "tour_store"), ("settings", "tour_settings"),
             ("phone", "tour_remote")]
    return screen(t("app_ready"), [row("", [item(
        *(t(key).split(":", 1) + [None])[:1], None, icon=icon, id=key,
        subtitle=t(key).split(":", 1)[-1].strip())
        for icon, key in cards], "square"), row("", [item(
            t("start"), act("onboard_done"), icon="play", id="start"),
            item(t("checkup"), act("onboard_check"), icon="sound",
                 id="check")], "wide")], focus="start", **meta)


def app(core, parts, query):
    if core.state.profile["kids"] and core.state.locked and parts[1] in (
            "repair-mode", "ai-assistants"):
        return locked(core)
    return content.APPS[parts[1]](core, parts[2:], query)


ROUTES = {"home": home, "live": live_tv, "guide": guide, "search": search,
          "store": store, "settings": settings, "profiles": profiles,
          "remote": remote, "report": report, "welcome": welcome, "checkup": checkup, "app": app,
          "wifi": wifi_hidden}


def time_over(core, why):
    t = core.state.t
    pin = core.state.secrets.get("parental")
    return screen(t(f"time_{why}"), [row("", [
        item(t("more_time"), act("more_time", ask(
            t("enter_pin"), secret=True, digits=True) if pin else None),
            icon="timer", id="more"),
        item(t("profiles"), go("profiles"), icon="profile", id="profiles"),
        item(t("standby"), act("standby"), icon="power", id="standby")],
        "wide")], hero={"title": t(f"time_{why}"),
                        "text": t("time_over_text"), "icon": "sleep"},
        refresh=30)


def render(core, parts, query):
    why = core.state.time_over
    if why and parts[0] not in ("profiles", "settings", "remote", "welcome",
                                    "checkup", "report"):
        return time_over(core, why)
    result = ROUTES[parts[0]](core, parts, query)
    for r in result.get("rows", []):
        r["items"] = [i for i in r["items"] if i.get("title")]
    return result
