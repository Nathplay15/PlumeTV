"""Built-in PlumeTV apps. Each one is browse(core, path, query) ->
screen; both front-ends draw the same result."""
import json
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import device, live, shells
from .player import Jellyfin, Plex, PlexAccount, speaks, track_id
from .widgets import act, ask, go, item, row, screen

VIDEO = {".mkv", ".mp4", ".avi", ".mov", ".m4v", ".ts", ".m2ts", ".webm",
         ".mpg", ".mpeg", ".wmv", ".flv"}
AUDIO = {".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wav", ".wma"}
IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
KARAOKE = {".cdg", ".mp4", ".mkv", ".webm"}
CORES = {".nes": "nestopia", ".gb": "gambatte", ".gbc": "gambatte",
         ".gba": "mgba", ".sgb": "mgba", ".vb": "mednafen_vb",
         ".ws": "mednafen_wswan", ".wsc": "mednafen_wswan",
         ".pce": "mednafen_pce_fast", ".nds": "desmume",
         ".cue": "mednafen_psx", ".chd": "mednafen_psx"}
HEAVY_CORES = {"mednafen_psx", "desmume"}


def played(core, app):
    """What this profile played there, to find it again in one press."""
    return [item(e["title"], act("play", **e), id=e["key"],
                 image=e.get("image"), icon="play" if e.get("audio")
                 else "video") for e in core.state.profile.get("played", [])
            if e["app"] == app][:12]


def together(*jobs):
    """Several requests at once; one that fails leaves its row empty."""
    def safely(job):
        try:
            return job()
        except (OSError, ValueError, KeyError, TypeError,
                AttributeError) as exc:
            print(f"row: {exc!r}", file=sys.stderr)
            return exc
    with ThreadPoolExecutor(len(jobs)) as pool:
        done = list(pool.map(safely, jobs))
    if all(isinstance(d, Exception) for d in done):
        raise done[0]
    return [[] if isinstance(d, Exception) else d for d in done]


def quote(value):
    return urllib.parse.quote(str(value), safe="")


# ---- files, music, photos, karaoke, retro ------------------------------
def file_item(core, path, app):
    suffix, name = path.suffix.lower(), path.stem
    if path.is_dir():
        return item(path.name, go(f"app/{app}/dir/{quote(path)}"),
                    icon="folder", id=str(path))
    if suffix in IMAGE:
        return item(name, go(f"app/{app}/show/{quote(path)}"), id=str(path),
                    image=f"/thumb?path={quote(path)}", icon="image")
    if suffix in VIDEO | AUDIO | {".cdg"}:
        sound = suffix in AUDIO
        return item(name, act("play", url=str(path), title=name, app=app,
                              key=str(path), audio=sound),
                    icon="music" if sound else "video", id=str(path),
                    subtitle=suffix[1:].upper())
    return None


def list_dir(core, folder, app, kinds):
    entries = []
    try:
        children = sorted(folder.iterdir(), key=lambda p: (
            not p.is_dir(), p.name.lower()))
    except OSError:
        return []
    for path in children[:600]:
        if path.name.startswith((".", "$", "System Volume")):
            continue
        if path.is_dir() or path.suffix.lower() in kinds:
            made = file_item(core, path, app)
            if made:
                entries.append(made)
    return entries


def files_app(kinds, app, style="list"):
    def browse(core, path, query):
        t = core.state.t
        if path[:1] in (["dir"], ["show"]) and len(path) > 1:
            target = core.media_path(path[1])
            if path[0] == "show":
                return slideshow(core, target.parent, target)
            entries = list_dir(core, target, app, kinds)
            songs = [e for e in entries if e.get("icon") == "music"]
            if songs:
                entries.insert(0, item(t("play_all"), act(
                    "play_dir", path=str(target), app=app), icon="play"))
            pics = [e for e in entries if e.get("icon") == "image"]
            if pics:
                entries.insert(0, item(t("slideshow"), go(
                    f"app/{app}/show/{quote(pics[0]['id'])}"), icon="play"))
            return screen(target.name, [row("", entries, "photo" if pics
                                            else style)], empty=t("no_media"))
        drives = [item(d["label"], go(f"app/{app}/dir/{quote(d['path'])}"),
                       icon="storage", id=d["path"],
                       menu=[item(t("eject"), act("eject", path=d["path"]),
                                  icon="eject")])
                  for d in core.drives()]
        drives += [item(n["name"], go(f"app/{app}/dir/{quote(n['path'])}"),
                        icon="nas", id=n["path"]) for n in core.nas_mounts()]
        plugged = bool(drives)
        local = core.state.dir / "media"
        if local.is_dir() and any(local.iterdir()):
            drives.append(item("PlumeTV", go(
                f"app/{app}/dir/{quote(local)}"), icon="folder"))
        drives.append(item(t("open_network_folder"), go(
            "app/nas-discovery"), icon="nas", id="network"))
        return screen(core.app_name(app), [row("", drives, "wide")],
                      subtitle=None if plugged else t("help_usb"), refresh=4)
    return browse


def slideshow(core, folder, first=None):
    pics = sorted(p for p in folder.iterdir()
                  if p.suffix.lower() in IMAGE
                  and not p.name.startswith("."))[:2000]
    start = pics.index(first) if first in pics else 0
    return {"title": folder.name, "layout": "slideshow", "rows": [],
            "start": start, "images": [
                f"/photo?path={quote(p)}" for p in pics]}


def photo_frame(core, path, query):
    """Random slideshow of every picture on the connected drives."""
    pics = []
    for base in core.media_roots():
        for p in Path(base).rglob("*"):
            if p.suffix.lower() in IMAGE and not p.name.startswith("."):
                pics.append(p)
            if len(pics) >= 3000:
                break
    if not pics:
        return screen(core.app_name("photo-frame"), [],
                      empty=core.state.t("help_usb"), refresh=4)
    random.shuffle(pics)
    return {"title": "", "layout": "slideshow", "rows": [], "start": 0,
            "auto": True, "images": [f"/photo?path={quote(p)}" for p in pics]}


def retro(core, path, query):
    t = core.state.t
    if core.which("retroarch") is None:
        return screen(core.app_name("retrogaming"), [row("", [item(
            t("install"), act("apt_app", id="retrogaming"),
            icon="download", subtitle="RetroArch · ~150 MB")], "wide")])
    games = {}
    for base in core.media_roots():
        for folder in (Path(base) / "roms", Path(base) / "ROMs",
                       Path(base) / "Roms"):
            for p in sorted(folder.rglob("*"))[:3000] if folder.is_dir() \
                    else []:
                engine = CORES.get(p.suffix.lower())
                if not engine or (engine in HEAVY_CORES and core.state.light):
                    continue
                games.setdefault(p.parent.name if p.parent != folder
                                 else p.suffix[1:].upper(), []).append(
                    item(p.stem, act("rom", path=str(p), engine=engine),
                         icon="game", id=str(p)))
        if games:
            break
    return screen(core.app_name("retrogaming"),
                  [row(k, v, "wide") for k, v in games.items()],
                  empty=t("put_roms"), refresh=6)


# ---- live TV app = playlist management -----------------------------------
def iptv(core, path, query):
    t = core.state.t
    lists = [item(p["name"], None, icon="list", subtitle=live.host_of(p["url"]),
                  id=p["url"],
                  menu=[item(t("update"), act("playlist_refresh"),
                             icon="update"),
                        item(t("delete"), act("playlist_remove",
                                              url=p["url"]), icon="trash")])
             for p in core.state.data.get("playlists", [])]
    for entry in lists:
        entry["open"] = {"menu": True}
    add = [item(t("add_playlist"), act(
        "playlist_add", ask(t("playlist_url"), "https://")), icon="plus",
        subtitle="M3U / M3U8")]
    for base in core.media_roots():
        for p in list(Path(base).glob("*.m3u"))[:10] + \
                list(Path(base).glob("*.m3u8"))[:10]:
            add.append(item(p.name, act("playlist_add", value=str(p)),
                            icon="file", subtitle=t("usb_drive")))
    guide = [item(t("guide_url"), act(
        "guide_set", ask("XMLTV", core.state.data.get("guide", ""))),
        icon="clock", subtitle=core.state.data.get("guide") or "auto")]
    free = [item(t("free_channels"), act("free_tv"), icon="live",
                 subtitle=t("free_channels_help"),
                 value=t("on" if core.state.data.get("freeTv", True)
                         else "off"))]
    return screen(core.app_name("iptv"), [
        row("", [item(t("live_tv"), go("live"), icon="live",
                      subtitle=f"{len(core.channels)} · {t('live_tv')}")],
            "wide"), row(t("playlists"), free + lists + add, "wide"),
        row(t("epg"), guide, "wide")])


# ---- Jellyfin ------------------------------------------------------------
def jelly_client(core):
    saved = core.state.secrets.get("jellyfin")
    return Jellyfin(saved["base"], saved["token"], saved["user"],
                    core.opener) if saved else None


def jelly_item(core, client, it):
    ticks = (it.get("UserData") or {}).get("PlaybackPositionTicks", 0)
    run = it.get("RunTimeTicks") or 0
    name = it.get("Name", "")
    if it.get("Type") == "Episode":
        name = (f"{it.get('SeriesName', '')} · "
                f"S{it.get('ParentIndexNumber', 0)}E{it.get('IndexNumber', 0)}"
                f" {name}").strip(" ·")
    common = dict(id=it["Id"], image=client.poster(it), icon="video",
                  subtitle=str(it.get("ProductionYear") or ""))
    if it.get("IsFolder") or it.get("Type") in ("Series", "Season", "BoxSet"):
        return item(name, go(f"app/jellyfin/in/{it['Id']}/{quote(name)}"),
                    **common)
    return item(name, go(f"app/jellyfin/item/{it['Id']}"),
                progress=round(100 * ticks / run) if run and ticks else None,
                **common)


def track_rows(core, it):
    """Language and subtitles, chosen before the film starts."""
    t, streams = core.state.t, it.get("MediaStreams") or []
    used = dict(zip(("Audio", "Subtitle"), core.tracks(it)))
    names = {n["code"]: n["name"] for n in core.languages()}
    of = it.get("SeriesId") or it["Id"]

    def label(s):
        name = next((n for code, n in names.items() if speaks(s, code)),
                    None) or s.get("Title") or s.get("Language") \
            or t("unknown_language")
        return name + (f" · {t('forced')}" if s.get("IsForced") else "")
    rows = []
    for kind, title, icon in (("Audio", "audio_language", "sound"),
                              ("Subtitle", "subtitles", "subtitles")):
        found = [s for s in streams if s.get("Type") == kind]
        if len(found) < (2 if kind == "Audio" else 1):
            continue
        now = used[kind]
        items = [item(label(s), act("track", of=of, kind=kind,
                                    track=track_id(s)), icon=icon,
                      id=f"{kind}{s['Index']}", subtitle=" · ".join(
                          x for x in (s.get("Title") if s.get("Title")
                                      != label(s) else None,
                                      (s.get("Codec") or "").upper()
                                      if kind == "Audio" else "") if x),
                      badge="✓" if now and now["Index"] == s["Index"]
                      else None) for s in found[:20]]
        if kind == "Subtitle":
            items.insert(0, item(t("without"), act(
                "track", of=of, kind=kind, track="none"), icon="stop",
                id="nosub", badge=None if now else "✓"))
        rows.append(row(t(title), items, "wide"))
    return rows


def link_code(core, app, start, poll):
    """A code to accept on a phone. Returns (code, login): the login is
    None until then. A new code replaces an old one after 10 minutes."""
    pin = core.links.get(app)
    if not pin or time.time() - pin["at"] > 600:
        pin = core.links[app] = {**start(), "at": time.time()}
        return pin["code"], None
    try:
        login = poll(pin)
    except urllib.error.HTTPError as exc:
        if exc.code in (400, 404):  # forgotten by the server
            core.links.pop(app, None)
            return pin["code"], None
        raise
    if login:
        core.links.pop(app, None)
        core.state.set_secret(app, login)
    return pin["code"], login


def code_screen(core, title, code, steps, manual):
    t = core.state.t
    return screen(title, [row("", [item(t("sign_in_other"), go(manual),
                                        icon="key")], "wide")],
                  hero={"title": code, "text": steps, "icon": "phone"},
                  refresh=3)


def jelly_code(core, base):
    """Quick Connect for the server at this address."""
    client = Jellyfin(base, opener=core.opener)
    code, login = link_code(
        core, "jellyfin", lambda: {**client.quick_start(), "base": base},
        lambda pin: client.quick_poll(pin["secret"]))
    return None if login else code_screen(
        core, core.app_name("jellyfin"), code, core.state.t("jellyfin_code"),
        "app/jellyfin/login")


def jellyfin(core, path, query):
    t, client = core.state.t, jelly_client(core)
    title = core.app_name("jellyfin")
    if not client and path[:1] == ["code"] and len(path) > 1:
        if (core.links.get("jellyfin") or {}).get("base") != path[1]:
            core.links.pop("jellyfin", None)
        try:
            waiting = jelly_code(core, path[1])
        except (OSError, ValueError, KeyError):
            # Switched off on this server, or gone: ask for a password.
            core.links.pop("jellyfin", None)
            core.drafts["jellyfin"] = {"server": path[1]}
            path = ["login"]
        else:
            if waiting:
                return waiting
            client, path = jelly_client(core), []
    if not client and path[:1] != ["login"]:
        servers = core.jellyfin_servers()
        return screen(title, [row(t("choose_server"), [
            item(s["name"], go("app/jellyfin/code/" + quote(s["base"])),
                 icon="nas", id=s["base"], subtitle=s["base"])
            for s in servers], "list"),
            row("", [item(t("server"), act("app_link", ask(
                t("server"), core.lan_prefix()), app="jellyfin"), icon="edit"),
                item(t("sign_in_other"), go("app/jellyfin/login"),
                     icon="key")], "list")],
            subtitle=None if servers else t("no_server_found"), refresh=8)
    if not client:
        draft = core.drafts.setdefault("jellyfin", {})
        return screen(title, [row(t("sign_in"), [
            item(t("server"), act("draft", ask(t("server"), draft.get(
                "server", core.lan_prefix())), form="jellyfin", field="server"),
                icon="nas", subtitle=draft.get("server") or "192.168.1.10"),
            item(t("user"), act("draft", ask(t("user"), draft.get(
                "user", "")), form="jellyfin", field="user"),
                icon="profile", subtitle=draft.get("user")),
            item(t("password"), act("draft", ask(t("password"), secret=True),
                                    form="jellyfin", field="password"),
                 icon="key", subtitle="●" * len(draft.get("password", ""))),
            item(t("sign_in"), act("jellyfin_login"), icon="check")],
            "list")])
    if path[:1] == ["in"]:
        kids = client.items(path[1])
        return screen(path[2] if len(path) > 2 else title,
                      [row("", [jelly_item(core, client, i) for i in kids],
                           "poster")], empty=t("no_media"))
    if path[:1] == ["item"]:
        it = client.item(path[1])
        pos = (it.get("UserData") or {}).get("PlaybackPositionTicks", 0) \
            // 10_000_000
        length = (it.get("RunTimeTicks") or 0) // 10_000_000
        name = jelly_item(core, client, it)["title"]
        base = dict(url=client.file(it["Id"]), title=name,
                    app="jellyfin", key=f"jellyfin:{it['Id']}",
                    image=client.poster(it))
        buttons = [item(t("play"), act("play", **base), icon="play")]
        if pos > 30:
            buttons.insert(0, item(f"{t('resume')} · {pos // 60} min",
                                   act("play", start=pos, **base),
                                   icon="history"))
        if core.is_installed("offline-downloads"):
            buttons.append(item(t("download"), act(
                "download", url=base["url"], title=name), icon="download"))
        if it.get("SeriesId"):
            follow = client.after(it["SeriesId"], it["Id"])
            if follow:
                buttons.append(item(t("next_episode"), go(
                    f"app/jellyfin/item/{follow['Id']}"), icon="next",
                    id="follow", subtitle=follow.get("Name")))
        facts = " · ".join(str(x) for x in (
            it.get("ProductionYear"), f"{length // 60} min" if length else "",
            it.get("OfficialRating")) if x)
        return screen(name, [row("", buttons, "wide"),
                             *track_rows(core, it)], hero={
            "title": name, "subtitle": facts, "text": it.get("Overview", ""),
            "image": base["image"], "poster": True})
    resume, follow, latest, views = together(
        client.resume, client.next_up, client.latest, client.views)
    begun = {i["Id"] for i in resume}
    rows = [row(t("continue_watching"), [jelly_item(core, client, i)
                                         for i in resume], "poster"),
            row(t("next_episodes"), [jelly_item(core, client, i)
                                     for i in follow
                                     if i["Id"] not in begun], "poster"),
            row(t("recent"), [jelly_item(core, client, i)
                              for i in latest], "poster"),
            row(t("library"), [item(v["Name"], go(
                f"app/jellyfin/in/{v['Id']}/{quote(v['Name'])}"),
                image=client.poster(v), icon="folder", id=v["Id"])
                for v in views], "channel"),
            row(t("system"), [item(t("sign_out"), act(
                "forget", key="jellyfin", confirm=None), icon="lock")],
                "wide")]
    return screen(title, rows)


# ---- Plex ----------------------------------------------------------------
def plex(core, path, query):
    t, saved = core.state.t, core.state.secrets.get("plex")
    title = core.app_name("plex")
    if not saved and path[:1] != ["login"]:
        account = PlexAccount(core.state.device_id, core.opener)
        code, saved = link_code(core, "plex", account.start,
                                lambda pin: account.poll(pin["id"]))
        if not saved:
            return code_screen(core, title, code, t("plex_code"),
                               "app/plex/login")
    if not saved:
        draft = core.drafts.setdefault("plex", {})
        return screen(title, [row(t("sign_in"), [
            item(t("server"), act("draft", ask(t("server"), draft.get(
                "server", "192.168.1.")), form="plex", field="server"),
                icon="nas", subtitle=draft.get("server") or "192.168.1.10"),
            item("X-Plex-Token", act("draft", ask("X-Plex-Token"),
                                     form="plex", field="token"),
                 icon="key", subtitle="●" * len(draft.get("token", ""))),
            item(t("sign_in"), act("plex_login"), icon="check")], "list")])
    client = Plex(saved["base"], saved["token"], core.opener)

    def entry(m):
        name = m.get("title", "")
        if m.get("type") == "episode":
            name = f"{m.get('grandparentTitle', '')} · {name}"
        common = dict(id=str(m.get("ratingKey")), image=client.poster(m),
                      icon="video", subtitle=str(m.get("year") or ""))
        if m.get("type") in ("show", "season", "artist", "album"):
            return item(name, go(f"app/plex/in/{quote(m['key'])}/"
                                 f"{quote(name)}"), **common)
        pos, length = m.get("viewOffset", 0), m.get("duration", 0)
        play = act("play", url=client.stream(
            m, core.state.model, core.state.device_id), title=name, app="plex",
                   key=f"plex:{m.get('ratingKey')}", image=common["image"],
                   start=pos // 1000)
        return item(name, play, progress=round(100 * pos / length)
                    if pos and length else None, **common)
    if path[:1] == ["in"]:
        return screen(path[2] if len(path) > 2 else title,
                      [row("", [entry(m) for m in client.children(path[1])],
                           "poster")], empty=t("no_media"))
    return screen(title, [
        row(t("continue_watching"), [entry(m) for m in client.deck()],
            "poster"),
        row(t("library"), [item(s["title"], go(
            f"app/plex/in/{quote('/library/sections/%s/all' % s['key'])}/"
            f"{quote(s['title'])}"), icon="folder", id=s["key"])
            for s in client.sections()], "wide"),
        row(t("system"), [item(t("sign_out"), act("forget", key="plex"),
                               icon="lock")], "wide")])


# ---- YouTube without a browser --------------------------------------------
def youtube(core, path, query):
    t = core.state.t
    core.tube.warm()
    history = core.state.data.setdefault("yt_history", [])
    rows = [row("", [item(t("search"), act(
        "app_search", ask("YouTube"), app="youtube-lite"), icon="search")], "wide")]
    if path[:1] in (["q"], ["topic"]):
        results = [item(v["title"], act(
            "play", url=f"https://www.youtube.com/watch?v={v['id']}",
            title=v["title"], app="youtube-lite", key=f"yt:{v['id']}",
            image=f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg", yt=True),
            image=f"https://i.ytimg.com/vi/{v['id']}/mqdefault.jpg",
            subtitle=v.get("channel") or "", id=v["id"],
            badge=v.get("length")) for v in core.youtube_search(
                path[1], path[0] == "q")]
        rows.insert(0, row(path[1], results, "video"))
        if not results:
            return screen("YouTube", rows, empty=t("no_results"))
        return screen("YouTube", rows)
    rows += [row(t("watched"), played(core, "youtube-lite"), "video"),
             row(t("past_searches"), [item(h, go(
                 f"app/youtube-lite/q/{quote(h)}"), icon="history")
                 for h in history[:6]], "wide"),
             row(t("ideas"), [item(t(f"topic_{k}"), go(
                 f"app/youtube-lite/topic/{quote(t(f'topic_{k}'))}"),
                 icon=icon, id=k) for k, icon in (
                     ("music", "music"), ("news", "live"),
                     ("cartoons", "star"), ("documentary", "video"),
                     ("cooking", "timer"), ("sport", "game"),
                     ("travel", "globe"), ("comedy", "mic"))], "tile")]
    return screen("YouTube", rows)


# ---- radio, podcasts ------------------------------------------------------
RADIO = "https://de1.api.radio-browser.info/json/stations"


def radio(core, path, query):
    t = core.state.t
    country = core.state.settings["country"] or "FR"
    mine = core.state.profile.get("radios", [])

    def station(play):
        """Hold OK: keep it on the first row, or not any more."""
        args = play["args"]
        kept = any(r["key"] == args["key"] for r in mine)
        return item(args["title"][:60], play, id=args["key"], icon="mic",
                    image=args.get("image"), menu=[item(
                        t("drop_radio" if kept else "keep_radio"),
                        act("radio_keep", station=args), icon="star")])

    def stations(url):
        out = []
        for s in url if isinstance(url, list) else core.http.json(url):
            if not s.get("url_resolved"):
                continue
            key = f"radio:{s['stationuuid']}"
            play = act("play", url=s["url_resolved"], title=s["name"].strip(),
                       app="radio", key=key, audio=True, live=True,
                       image=s.get("favicon"))
            out.append(station(play))
        return out
    top = "?hidebroken=true&order=clickcount&reverse=true&limit=40"
    find = item(t("search"), act("app_search", ask(t("radio_search")),
                                 app="radio"), icon="search")
    if path[:1] == ["q"]:
        return screen(path[1], [row("", stations(
            f"{RADIO}/search{top}&name={quote(path[1])}"), "square")],
            empty=t("no_results"))
    kinds = [("pop", "Pop"), ("rock", "Rock"), ("news", t("topic_news")),
             ("jazz", "Jazz"), ("classical", t("topic_classical"))]
    urls = [f"{RADIO}/bycountrycodeexact/{country}{top}"] + [
        f"{RADIO}/search{top}&countrycode={country}&tag={tag}"
        for tag, _ in kinds]
    # Kept for ten minutes: the way back from a station is immediate.
    found = core.cached(f"radio:{country}", 600, lambda: together(*(
        lambda u=u: core.http.json(u) for u in urls)))
    recent = [station(act("play", **e))
              for e in core.state.profile.get("played", [])
              if e["app"] == "radio"][:12]
    return screen(core.app_name("radio"), [
        row("", [find], "wide"),
        row(t("my_radios"), [station(act("play", **r)) for r in mine],
            "square"),
        row(t("listened"), recent, "square"),
        *(row(name, stations(data), "square") for name, data in zip(
            [core.countries().get(country, country)]
            + [n for _, n in kinds], found))])


ITUNES = "https://itunes.apple.com"


def music(core, path, query):
    t = core.state.t
    if path[:1] in (["dir"], ["show"]):
        return files_app(AUDIO, "music")(core, path, query)

    def shows(data):
        return [item(p["collectionName"], go(
            f"app/music/feed/{quote(p['feedUrl'])}"),
            image=p.get("artworkUrl600"), id=str(p["collectionId"]),
            icon="mic", subtitle=p.get("artistName", ""))
            for p in data.get("results", []) if p.get("feedUrl")]

    def popular():
        """The most followed ones of the country."""
        land = (core.state.settings["country"] or "FR").lower()
        top = core.http.json(f"{ITUNES}/{land}/rss/toppodcasts/limit=20/json",
                             timeout=6)
        ids = [e["id"]["attributes"]["im:id"] for e in top["feed"]["entry"]]
        return core.http.json(f"{ITUNES}/lookup?country={land}"
                              f"&id={','.join(ids)}", timeout=6)
    if path[:1] == ["q"]:
        data = core.http.json(f"{ITUNES}/search?media=podcast"
                              f"&limit=30&term={quote(path[1])}")
        return screen(path[1], [row(t("podcasts"), shows(data), "square")],
                      empty=t("no_results"))
    if path[:1] == ["feed"]:
        title, episodes = core.podcast(path[1])
        return screen(title, [row("", [item(e["title"], act(
            "play", url=e["url"], title=e["title"], app="music", audio=True,
            key=e["url"]), icon="play", subtitle=e["date"], id=e["url"])
            for e in episodes], "list")], empty=t("no_media"))
    base = files_app(AUDIO, "music")(core, [], query)
    try:
        top = shows(core.cached("podcasts", 6 * 3600, popular))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"podcasts: {exc!r}", file=sys.stderr)
        top = []
    base["rows"][0]["title"] = t("topic_music")
    base["rows"] = [r for r in (
        row(t("listened"), played(core, "music"), "list"),
        row(t("podcasts"), [item(t("search"), act(
            "app_search", ask(t("podcasts")), app="music"), icon="search")],
            "wide"),
        row(t("popular_podcasts"), top, "square"), *base["rows"])
        if r["items"]]
    base["refresh"] = 30
    return base


def parse_feed(raw):
    root = ET.fromstring(raw)
    out = []
    for entry in root.iter("item"):
        media = entry.find("enclosure")
        if media is not None and media.get("url"):
            out.append({"title": entry.findtext("title") or "",
                        "url": media.get("url"),
                        "date": (entry.findtext("pubDate") or "")[:16]})
    return root.findtext("channel/title") or "", out[:100]


# ---- weather ----------------------------------------------------------------
def weather_icon(code, night=False):
    if code in (0, 1):
        return "night" if night else "sun"
    if code == 2:
        return "weather"
    if code == 3:
        return "cloud"
    if code in (45, 48):
        return "fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    return "storm" if code >= 95 else "rain"


def weather(core, path, query):
    t, place = core.state.t, core.state.settings["weatherPlace"]
    pick = item(t("city"), act("weather_place", ask(t("city"))),
                icon="search", subtitle=place["name"] if place else None)
    data = core.weather() if place else None
    if not data:
        return screen(core.app_name("meteo"), [row("", [pick], "wide")],
                      empty=t("offline") if place else None)
    cur, day, hour = data["current"], data["daily"], data["hourly"]
    offset = next((i for i, h in enumerate(hour["time"])
                   if h >= cur["time"][:13]), 0)
    hours = [item(hour["time"][i][11:16], None, id=hour["time"][i],
                  icon=weather_icon(hour["weather_code"][i]),
                  subtitle=f"{round(hour['temperature_2m'][i])}°")
             for i in range(offset, min(offset + 24, len(hour["time"])), 2)]
    days = [item(core.day_name(day["time"][i]), None, id=day["time"][i],
                 icon=weather_icon(day["weather_code"][i]),
                 subtitle=f"{round(day['temperature_2m_max'][i])}° / "
                          f"{round(day['temperature_2m_min'][i])}°")
            for i in range(len(day["time"]))]
    return screen(core.app_name("meteo"), [
        row(t("today"), hours, "tile"), row(t("next_days"), days, "tile"),
        row("", [pick], "wide")], hero={
            "title": f"{round(cur['temperature_2m'])}°",
            "subtitle": place["name"],
            "icon": weather_icon(cur["weather_code"], not cur["is_day"])})


# ---- small tools -------------------------------------------------------------
def timer(core, path, query):
    t = core.state.t
    now = time.time()
    running = [item(x["label"], act("timer_cancel", id=x["id"]), icon="timer",
                    subtitle=core.clock_left(x["due"] - now), id=x["id"],
                    badge=t("cancel"))
               for x in core.state.data.get("timers", []) if x["due"] > now]
    presets = [item(f"{m} min", act("timer_add", minutes=m), icon="timer")
               for m in (1, 3, 5, 8, 10, 15, 20, 30, 45, 60)]
    presets.append(item(t("other"), act("timer_add", ask(
        "Minutes", digits=True)), icon="edit"))
    return screen(core.app_name("kitchen-timer"), [
        row(t("running"), running, "wide"), row(t("new"), presets, "tile")],
        refresh=1 if running else None)


def cameras(core, path, query):
    t = core.state.t
    cams = [item(c["name"], act("play", url=c["url"], title=c["name"],
                                app="home-cameras", key=c["url"], live=True),
                 icon="camera", id=c["url"], menu=[item(t("delete"), act(
                     "camera_remove", url=c["url"]), icon="trash")])
            for c in core.state.data.get("cameras", [])]
    return screen(core.app_name("home-cameras"), [row("", cams + [item(
        t("add_camera"), act("camera_add", ask("RTSP / HTTP", "rtsp://")),
        icon="plus")], "wide")], subtitle=None if cams else t(
            "help_cameras"))


def nas(core, path, query):
    t = core.state.t
    title = core.app_name("nas-discovery")
    if path[:1] == ["host"]:
        draft = core.drafts.setdefault("nas", {})
        shares = device.smb_shares(path[1], draft.get("user", ""),
                                   draft.get("password", ""))
        return screen(path[1], [row(t("shared_folders"), [item(s, act(
            "nas_mount", host=path[1], share=s), icon="folder")
            for s in shares], "wide"), row(t("sign_in"), [
                item(t("user"), act("draft", ask(t("user"), draft.get(
                    "user", "")), form="nas", field="user"), icon="profile",
                    subtitle=draft.get("user") or t("guest_mode")),
                item(t("password"), act("draft", ask(
                    t("password"), secret=True), form="nas",
                    field="password"), icon="key",
                    subtitle="●" * len(draft.get("password", "")))], "wide")])
    hosts = [item(h["name"], go(f"app/nas-discovery/host/{quote(h['host'])}"),
                  icon="nas", subtitle=h["host"], id=h["host"])
             for h in device.nas_discover()]
    mounts = [item(m["name"], go(f"app/usb-files/dir/{quote(m['path'])}"),
                   icon="folder", id=m["path"]) for m in core.nas_mounts()]
    return screen(title, [row(t("connected"), mounts, "wide"),
                          row(t("network"), hosts + [item(
                              t("server"), act("nas_open", ask(
                                  t("server"), "192.168.1.")),
                              icon="plus", subtitle=t("other_computer"))],
                              "wide")], subtitle=t("help_nas"))


def downloads(core, path, query):
    t = core.state.t
    busy = [item(d["title"], act("download_cancel", id=d["id"]),
                 icon="download", id=d["id"], badge=t("cancel"),
                 subtitle=f"{d['bytes'] // 1_000_000} MB")
            for d in core.downloads.values()]
    folder = core.state.dir / "media" / "downloads"
    done = [{**file_item(core, p, "offline-downloads"), "menu": [item(
        t("delete"), act("file_delete", confirm=t("delete") + " ?",
                         path=str(p)), icon="trash")],
        "subtitle": f"{p.stat().st_size // 1_000_000} MB"}
        for p in sorted(folder.glob("*.ts"))] if folder.is_dir() else []
    return screen(core.app_name("offline-downloads"), [
        row(t("running"), busy, "wide"), row(t("library"), done, "wide")],
        empty=t("downloads_hint"), refresh=2 if busy else None)


def repair(core, path, query):
    t = core.state.t
    if path[:1] == ["logs"]:
        ok, out = device.run(["journalctl", "-b", "-n", "60", "--no-pager",
                              "-o", "cat", "-u", "plumetv-*"])
        return {"title": t("logs"), "layout": "text", "rows": [],
                "text": out or "—"}
    return screen(core.app_name("repair-mode"), [row("", [
        item(t("restart_ui"), act("restart_ui"), icon="restart",
             subtitle=t("hint_restart_ui")),
        item(t("restart"), act("reboot", confirm=t("restart") + " ?"),
             icon="power"),
        item(t("rollback"), act("ota_rollback", confirm=t("rollback") + " ?"),
             icon="restore", subtitle=t("hint_rollback")),
        item(t("logs"), go("app/repair-mode/logs"), icon="file",
             subtitle=t("hint_logs")),
        item(t("factory_reset"), act("factory_reset", confirm=t(
            "factory_reset") + " ?"), icon="trash",
             subtitle=t("hint_factory_reset"))], "list")])


# ---- AI assistant (own key, official APIs) --------------------------------------
AI = {
    "anthropic": ("Claude", "https://api.anthropic.com/v1/messages",
                  "claude-haiku-5-5", True),
    "openai": ("ChatGPT", "https://api.openai.com/v1/chat/completions",
               "gpt-4o-mini", True),
    "gemini": ("Gemini", "https://generativelanguage.googleapis.com/v1beta/"
               "models", "gemini-2.5-flash", True),
    "mistral": ("Mistral", "https://api.mistral.ai/v1/chat/completions",
                "mistral-small-latest", True),
    "ollama": ("Ollama", "", "llama3.2", False),
}


def ai_request(provider, model, endpoint, key, prompt):
    """(url, headers, body) of the provider's official API."""
    _, url, default, _ = AI[provider]
    model = model or default
    system = ("You are the assistant of a television. Answer briefly, in "
              "the user's language, in plain text without markdown.")
    if provider == "anthropic":
        return url, {"x-api-key": key, "anthropic-version": "2023-06-01"}, {
            "model": model, "max_tokens": 600, "system": system,
            "messages": [{"role": "user", "content": prompt}]}
    if provider == "gemini":
        return f"{url}/{model}:generateContent", {"x-goog-api-key": key}, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}]}
    if provider == "ollama":
        url = endpoint.rstrip("/") + "/v1/chat/completions"
    return url, {"Authorization": f"Bearer {key}"} if key else {}, {
        "model": model, "messages": [{"role": "system", "content": system},
                                     {"role": "user", "content": prompt}]}


def ai_answer(provider, data):
    if provider == "anthropic":
        return "".join(b.get("text", "") for b in data.get("content", []))
    if provider == "gemini":
        return "".join(p.get("text", "") for p in
                       data["candidates"][0]["content"]["parts"])
    return data["choices"][0]["message"]["content"]


def assistant(core, path, query):
    t, s = core.state.t, core.state.settings
    provider = s["aiProvider"]
    title = core.app_name("ai-assistants")
    if provider not in AI:
        return screen(title, [row(t("ai_provider"), [item(
            name, act("set", key="aiProvider", value=pid), icon="robot",
            id=pid) for pid, (name, *_) in AI.items()], "wide")],
            subtitle=t("help_ai_pick"))
    needs_key = AI[provider][3] and not core.state.secrets.get("ai_key")
    needs_host = provider == "ollama" and not s["aiEndpoint"]
    rows = []
    if not needs_key and not needs_host:
        rows.append(row("", [item(t("ask_question"), act(
            "ai_ask", ask(t("ask_question"))), icon="robot")], "wide"))
    if provider == "ollama":
        setup = item(t("server"), act("set", ask(t("server"),
                                                 s["aiEndpoint"] or
                                                 "http://192.168.1.10:11434"),
                                      key="aiEndpoint"), icon="nas",
                     subtitle=s["aiEndpoint"])
    else:
        setup = item(t("ai_api_key"), act("ai_key", ask(
            t("ai_api_key"), secret=True)), icon="key",
            subtitle=None if needs_key else "●●●●")
    rows.append(row(AI[provider][0], [setup, item(t("ai_provider"), act(
        "set", key="aiProvider", value="none"), icon="robot",
        subtitle=AI[provider][0])], "wide"))
    if core.last_answer:
        return screen(title, rows, hero={"title": core.last_answer[0],
                                         "text": core.last_answer[1],
                                         "icon": "robot"})
    return screen(title, rows, subtitle=t("help_ai_key")
                  if needs_key else None)


# ---- family games: memory, tic-tac-toe, quiz -------------------------------------
def games(core, path, query):
    t = core.state.t
    if path[:1] == ["memory"]:
        g = core.games.get("memory")
        if not g:
            deck = ["heart", "star", "sun", "music", "camera", "game",
                    "feather", "globe"] * 2
            random.shuffle(deck)
            g = core.games["memory"] = {"deck": deck, "found": [],
                                        "open": [], "moves": 0}
        seen = set(g["found"]) | set(g["open"])
        won = len(g["found"]) == 16
        return screen("Memory", [row("", [item(
            " ", act("game", game="memory", cell=i), id=f"m{i}",
            icon=g["deck"][i] if i in seen else "plus",
            color="#e54666" if i in seen else "#262b40")
            for i in range(16)], "board"), row("", [item(
                t("restart"), act("game", game="memory", cell=-1),
                icon="restart")], "wide")],
            subtitle=(f"★ {g['moves']}" if won else str(g["moves"])),
            columns=8)
    if path[:1] == ["tictactoe"]:
        g = core.games.setdefault("tictactoe", {"cells": [""] * 9})
        cells = g["cells"]
        result = ttt_winner(cells)
        note = {"X": "★", "O": "✕", "=": "="}.get(result, "")
        return screen(t("tictactoe"), [row("", [item(
            cells[i] or " ", act("game", game="tictactoe", cell=i),
            id=f"t{i}", color={"X": "#0091ff", "O": "#e54666"}.get(
                cells[i], "#262b40")) for i in range(9)], "board"),
            row("", [item(t("restart"), act("game", game="tictactoe",
                                            cell=-1), icon="restart")],
                "wide")], subtitle=note, columns=3)
    return screen(core.app_name("family-games"), [row("", [
        item("Memory", go("app/family-games/memory"), icon="heart"),
        item(t("tictactoe"), go("app/family-games/tictactoe"),
             icon="game")], "wide")])


LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8),
         (0, 4, 8), (2, 4, 6))


def ttt_winner(cells):
    for a, b, c in LINES:
        if cells[a] and cells[a] == cells[b] == cells[c]:
            return cells[a]
    return "=" if all(cells) else ""


def ttt_reply(cells):
    """The TV wins if it can, else blocks, else centre/corner."""
    free = [i for i in range(9) if not cells[i]]
    for mark in ("O", "X"):
        for i in free:
            if ttt_winner(cells[:i] + [mark] + cells[i + 1:]) == mark:
                return i
    best = [i for i in (4, 0, 2, 6, 8) if i in free]
    return best[0] if best and random.random() > .2 else random.choice(free)


def play_game(core, game, cell):
    if cell < 0:
        core.games.pop(game, None)
        return
    if game == "memory":
        g = core.games.get("memory")
        if not g or not 0 <= cell < 16 or cell in g["found"]:
            return
        if len(g["open"]) == 2:
            g["open"] = []
        if cell in g["open"]:
            return
        g["open"].append(cell)
        if len(g["open"]) == 2:
            g["moves"] += 1
            a, b = g["open"]
            if g["deck"][a] == g["deck"][b]:
                g["found"] += [a, b]
                g["open"] = []
    elif game == "tictactoe":
        cells = core.games.setdefault("tictactoe",
                                      {"cells": [""] * 9})["cells"]
        if not 0 <= cell < 9 or cells[cell] or ttt_winner(cells):
            return
        cells[cell] = "X"
        if not ttt_winner(cells):
            cells[ttt_reply(cells)] = "O"


def shell_app(app_id):
    """Native home screen of a DRM service; playback stays in the
    service's own web player (Widevine L3, SD). Experimental."""
    def browse(core, path, query):
        t = core.state.t
        app = core.store.catalog.get(app_id, {})
        items = [item(t(key), act("open", id=app_id, shortcut=n),
                      icon=icon, id=f"{app_id}-{n}")
                 for n, (key, icon, _url) in enumerate(shells.SHELLS[app_id])]
        return screen(app.get("name", app_id),
                      [row("", items, "wide")],
                      hero={"title": app.get("name", app_id),
                            "text": t("shell_note") + " " + t("web_note_drm"),
                            "image": f"/logo/{app_id}.png",
                            "color": app.get("color")},
                      focus=items[0]["id"] if items else None)
    return browse


APPS = {
    "iptv": iptv, "jellyfin": jellyfin, "plex": plex,
    "youtube-lite": youtube, "radio": radio, "music": music,
    "usb-files": files_app(VIDEO | AUDIO | IMAGE, "usb-files"),
    "photos": files_app(IMAGE, "photos", "photo"),
    "karaoke": files_app(KARAOKE, "karaoke"),
    "photo-frame": photo_frame, "meteo": weather, "retrogaming": retro,
    "kitchen-timer": timer, "home-cameras": cameras, "nas-discovery": nas,
    "offline-downloads": downloads, "repair-mode": repair,
    "ai-assistants": assistant, "family-games": games,
    **{app_id: shell_app(app_id) for app_id in shells.SHELLS},
}


def fetch_text(opener, url, limit=30_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": "PlumeTV"})
    with opener(req, timeout=30) as resp:
        return resp.read(limit).decode("utf-8", "replace")


def dump(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


