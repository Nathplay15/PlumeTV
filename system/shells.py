"""Native shells for DRM streaming services (Pi 4/5 only).

PlumeTV provides the remote-first home screen; playback itself stays
in the service's own web player, in the kiosk browser, with the
Widevine L3 module (standard definition). No catalogue API, no stream
extraction, no DRM workaround, and PlumeTV never sees or stores the
account: sign-in happens in the service's own session, kept in the
app's isolated browser profile.

Experimental until proven on a real Pi 4/5: shortcut addresses are the
services' public web pages, which may move; every shortcut falls back
to the service home page inside the service itself.
"""

# app id -> shortcuts: (i18n key, icon, public web address)
SHELLS = {
    "netflix-web": [
        ("home", "home", "https://www.netflix.com/browse"),
        ("continue_watching", "play", "https://www.netflix.com/browse"),
        ("search", "search", "https://www.netflix.com/search"),
        ("favorites", "star", "https://www.netflix.com/browse/my-list"),
        ("profiles", "profile", "https://www.netflix.com/profiles/manage"),
    ],
    "prime-video-web": [
        ("home", "home", "https://www.primevideo.com/"),
        ("search", "search", "https://www.primevideo.com/search"),
        ("favorites", "star", "https://www.primevideo.com/watchlist"),
        ("profiles", "profile", "https://www.primevideo.com/settings"),
    ],
    "disney-plus-web": [
        ("home", "home", "https://www.disneyplus.com/home"),
        ("search", "search", "https://www.disneyplus.com/search"),
        ("favorites", "star", "https://www.disneyplus.com/watchlist"),
        ("profiles", "profile", "https://www.disneyplus.com/account"),
    ],
    "crunchyroll-web": [
        ("home", "home", "https://www.crunchyroll.com/"),
        ("search", "search", "https://www.crunchyroll.com/search"),
        ("favorites", "star", "https://www.crunchyroll.com/watchlist"),
        ("watched", "video", "https://www.crunchyroll.com/history"),
    ],
}

SHELL_IDS = frozenset(SHELLS)


def shortcut_url(app_id, index):
    """Public address of one shortcut, or None when out of range."""
    entries = SHELLS.get(app_id, [])
    try:
        return entries[int(index)][2]
    except (IndexError, TypeError, ValueError):
        return None
