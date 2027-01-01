"""What to watch tonight: new films of the home servers, next episodes,
free programmes of Arte, videos close to those already seen.

Asked in the background and kept on the card: the home screen is never
held back by a service, and is full from the first picture on."""
import json
import re
import sys
import time
import urllib.parse

from . import content
from .state import read_json, write_json
from .widgets import act, item, row

LIFE = 4 * 3600
ARTE = "https://api.arte.tv/api"
ARTE_LANGUAGES = ("fr", "de", "en", "es", "pl", "it", "ro")
# Rows of its home page that are not programmes to watch.
ARTE_SKIP = re.compile(r"teaser|banner|newsletter|genres|favorites|resume|"
                       r"playlists|podcast|radio|vod|boutique", re.I)


def fit(image):
    """The address of a picture of Arte has a hole for its size."""
    return image.replace("__SIZE__", "620x350").split("?")[0]


def parse_arte(text):
    """Videos of a page of Arte, mixed from its rows. One of these rows
    may have failed on their side: the others are still good."""
    text = re.sub(r"(?m)^\d{3} - .*$", "null", text)
    rows = []
    for zone in json.loads(text).get("zones") or []:
        name = f"{zone.get('code')} {zone.get('title')}"
        if ARTE_SKIP.search(name):
            continue
        found = [v for v in (zone.get("content") or {}).get("data") or []
                 if not (v.get("kind") or {}).get("isCollection")
                 and re.fullmatch(r"\d{6}-\d{3}-[A-Z]", v.get("programId")
                                  or "") and v.get("duration")]
        if found:
            rows.append(found)
    out, seen = [], set()
    for n in range(12):
        for zone in rows:
            if n < len(zone) and zone[n]["programId"] not in seen:
                seen.add(zone[n]["programId"])
                out.append(zone[n])
    return out


def arte_item(video, language):
    title = video.get("title") or ""
    if video.get("subtitle"):
        title += f" · {video['subtitle']}"
    image = fit((video.get("mainImage") or {}).get("url") or "")
    return item(title, act(
        "play", url=f"https://www.arte.tv/{language}/videos/"
        f"{video['programId']}/", title=title, app="arte", image=image,
        key=f"arte:{language}:{video['programId']}"), image=image,
        id=f"arte:{video['programId']}", icon="video",
        subtitle=f"Arte · {max(1, video['duration'] // 60)} min",
        note=video.get("teaserText") or video.get("shortDescription") or "")


def arte(core):
    language = core.state.settings["language"]
    if language not in ARTE_LANGUAGES:
        return []
    text = content.fetch_text(
        core.opener, f"{ARTE}/emac/v4/{language}/web/pages/HOME/", 5_000_000)
    # An evening: not the short clips.
    return [arte_item(v, language) for v in parse_arte(text)
            if v["duration"] > 900][:20]


def arte_stream(core, key):
    """Address of the film, asked when it starts: it does not last."""
    _, language, video = key.split(":")
    data = core.http.json(f"{ARTE}/player/v2/config/{language}/{video}")
    streams = data["data"]["attributes"]["streams"]
    return next(s["url"] for s in streams
                if s["url"].startswith("https://") and ".m3u8" in s["url"])


def library(core, app):
    """(next episodes, new films that were not seen)."""
    client = content.server_client(core, app)
    if not client:
        return [], []
    begun = {c["key"] for c in core.state.profile["continue"]}

    def entry(it):
        made = content.media_item(core, client, it)
        made["note"] = it.get("Overview") or ""
        made["wide"] = client.backdrop(it)
        return made
    follow = [entry(i) for i in (
        client.next_up() if app == "jellyfin" else client.deck())
        if f"{app}:{i['Id']}" not in begun]
    fresh = [entry(i) for i in client.latest()
             if not (i.get("UserData") or {}).get("Played")
             and f"{app}:{i['Id']}" not in begun]
    return follow, fresh


def youtube(core):
    """Close to the last videos, without an account."""
    seen = [p for p in core.state.profile.get("played", [])
            if p.get("yt")][:3]
    if not seen or not core.is_installed("youtube-lite"):
        return "", []
    known = {p["key"] for p in core.state.profile.get("played", [])}
    like = seen[int(time.time() // 86400) % len(seen)]
    found = core.youtube_search(like["title"][:80], remember=False)
    return like["title"], [i for i in (content.video_item(v) for v in found)
                           if f"yt:{i['id']}" not in known]


class Ideas:
    def __init__(self, core):
        self.core = core
        self.file = core.state.dir / "ideas.json"
        self.kept = read_json(self.file, {})
        self.tried = 0

    @property
    def mine(self):
        """For who is watching, in the language of the box."""
        s = self.core.state
        return f"{s.active}:{s.settings['language']}"

    def stale(self):
        return self.core.state.settings["homeIdeas"] and \
            not self.core.state.profile["kids"] and \
            time.time() - self.tried > 600 and \
            time.time() - self.kept.get(self.mine, {}).get("at", 0) > LIFE

    def forget(self):
        """Another account or language: ask again soon."""
        self.tried = 0
        self.kept.pop(self.mine, None)

    def refresh(self):
        self.tried = time.time()
        core, who = self.core, self.mine
        out = {"at": time.time()}
        for name, make in (
                ("jellyfin", lambda c: library(c, "jellyfin")),
                ("plex_films", lambda c: library(c, "plex")),
                ("arte", arte), ("youtube", youtube)):
            try:
                out[name] = make(core)
            except (OSError, ValueError, KeyError, TypeError,
                    AttributeError) as exc:
                print(f"ideas {name}: {exc!r}", file=sys.stderr)
                # Yesterday's are better than none.
                out[name] = self.kept.get(who, {}).get(name)
        if who == self.mine:
            self.kept[who] = out
            for old in list(self.kept)[:-6]:
                del self.kept[old]
            write_json(self.file, self.kept, 0o600)

    def rows(self):
        """(big cards, rows) for the home screen; asks nobody."""
        core, t = self.core, self.core.state.t
        if not core.state.settings["homeIdeas"] or \
                core.state.profile["kids"]:
            return [], []
        kept = self.kept.get(self.mine, {})
        follow, fresh = kept.get("jellyfin") or ([], [])
        like, videos = kept.get("youtube") or ("", [])
        later, films = kept.get("plex_films") or ([], [])
        free = kept.get("arte") or []
        big, shown, n = [], set(), 0
        sources = [s for s in (follow, later, fresh, films, free, videos) if s]
        while sources and len(big) < 7 and n < 3:
            for source in sources:
                if n < len(source) and len(big) < 7 and \
                        source[n]["id"] not in shown:
                    shown.add(source[n]["id"])
                    big.append(self.large(source[n]))
            n += 1

        def rest(items):
            """Each one once, in the first row that has it."""
            left = [i for i in items if i["id"] not in shown]
            shown.update(i["id"] for i in left)
            return left
        rows = [row(t("next_episodes"), rest([*follow, *later]), "poster"),
                row(f"{t('recent')} · Jellyfin", rest(fresh), "poster"),
                row(f"{t('recent')} · Plex", rest(films), "poster"),
                row(t("free_arte"), rest(free), "video"),
                row(t("because_seen", title=like[:48]), rest(videos),
                    "video")]
        return big, rows

    @staticmethod
    def large(entry):
        return {**entry, "image": entry.get("wide") or entry.get("image"),
                "subtitle": entry.get("subtitle", "")}


def finder(core, text):
    """Everywhere at once. [(name, job)], each job gives one row."""
    t, quoted = core.state.t, urllib.parse.quote(text, safe="")
    kids = core.state.profile["kids"]
    jobs = []
    jelly = content.jelly_client(core)
    if jelly:
        jobs.append(("jellyfin", lambda: row("Jellyfin", [
            content.media_item(core, jelly, i) for i in jelly.search(text)],
            "poster")))
    home = content.plex_client(core)
    if home:
        jobs.append(("plex", lambda: row("Plex", [
            content.media_item(core, home, m) for m in home.search(text)],
            "poster")))
    if kids:
        return jobs
    if core.is_installed("youtube-lite"):
        jobs.append(("youtube", lambda: row("YouTube", [
            content.video_item(v) for v in core.youtube_search(
                text, remember=False)[:12]], "video")))
    language = core.state.settings["language"]
    if language in ARTE_LANGUAGES:
        jobs.append(("arte", lambda: row("Arte", [
            arte_item(v, language) for v in parse_arte(content.fetch_text(
                core.opener, f"{ARTE}/emac/v4/{language}/web/pages/SEARCH/"
                f"?query={quoted}", 5_000_000))[:12]], "video")))
    if core.is_installed("radio"):
        jobs.append(("radio", lambda: row(core.app_name("radio"), [
            i for r in content.radio(core, ["q", text], {})["rows"]
            for i in r["items"]][:12], "square")))
    if core.is_installed("music"):
        jobs.append(("podcasts", lambda: row(t("podcasts"), [
            i for r in content.music(core, ["q", text], {})["rows"]
            for i in r["items"]][:12], "square")))
    return jobs

