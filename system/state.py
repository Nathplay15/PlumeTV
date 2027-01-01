"""Persistent state, settings and translations of PlumeTV.

One JSON file written atomically. Secrets (tokens, PIN hashes, API
keys) live in a separate 0600 file and never leave in a backup.
"""
import copy
import hashlib
import hmac
import json
import os
import secrets as _secrets
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = {
    "zero": "Raspberry Pi Zero", "zero2": "Raspberry Pi Zero 2 W",
    "pi3": "Raspberry Pi 3", "pi4": "Raspberry Pi 4",
    "pi5": "Raspberry Pi 5",
}
LIGHT = ("zero", "zero2", "pi3")

DEFAULT_SETTINGS = {
    "language": "en", "country": "", "timezone": "",
    # picture
    "resolution": "auto", "overscan": 0, "nightMode": "off",
    "cecWake": True, "cecSleep": True,
    # sound
    "volume": 70, "muted": False, "audioOutput": "auto",
    "videoPlayer": "auto", "nextEpisode": True,
    "passthrough": False, "audioDelayMs": 0, "eqPreset": "flat",
    # accessibility
    "subtitles": True, "subtitleSize": "medium", "subtitleColor": "white",
    "highContrast": False, "reduceMotion": False, "uiZoom": 100,
    # personalisation
    "theme": "midnight", "wallpaper": "aurora", "wallpaperUrl": "",
    "homeIdeas": True,
    "showClock": True, "showWeather": True, "timeFormat": "24h",
    # system
    "screensaverMin": 10, "sleepTimerMin": 0, "remoteServer": True,
    "castReceiver": False, "gamepad": True, "buttonLayout": "standard",
    "stickDeadzone": 35, "guestSessionMin": 120,
    "kidsMinutes": 0, "kidsBedtime": "off", "dns": "auto",
    "updateChannel": "stable", "autoUpdates": True,
    "aiProvider": "none", "aiModel": "", "aiEndpoint": "",
    "weatherPlace": None,
}
CHOICES = {
    "nightMode": ["off", "auto", "on"], "timeFormat": ["24h", "12h"],
    "eqPreset": ["flat", "movie", "music", "voice", "night", "bass"],
    "subtitleSize": ["small", "medium", "large", "xlarge"],
    "subtitleColor": ["white", "yellow", "cyan", "green"],
    "buttonLayout": ["standard", "swap-ab"],
    "theme": ["midnight", "ocean", "sunset", "forest", "mono"],
    "updateChannel": ["stable", "prerelease"],
    "screensaverMin": [0, 5, 10, 15, 30],
    "sleepTimerMin": [0, 15, 30, 60, 90, 120],
    "kidsMinutes": [0, 30, 45, 60, 90, 120, 180, 240],
    "kidsBedtime": ["off", "19:00", "19:30", "20:00", "20:30", "21:00",
                    "21:30", "22:00", "22:30"],
    "guestSessionMin": [30, 60, 120, 240, 480],
    "videoPlayer": ["auto", "vlc", "mpv"],
    "dns": ["auto", "1.1.1.1", "9.9.9.9"],
}
RANGES = {"overscan": (0, 10, 1), "volume": (0, 100, 5),
          "audioDelayMs": (-500, 500, 25), "stickDeadzone": (5, 80, 5),
          "uiZoom": (80, 130, 10)}


def coerce(key, value):
    """Return a valid value for a setting, or raise ValueError."""
    if key not in DEFAULT_SETTINGS:
        raise ValueError(f"unknown setting {key}")
    if key in CHOICES:
        for option in CHOICES[key]:
            if str(option) == str(value):
                return option
        raise ValueError(f"bad value for {key}")
    if key in RANGES:
        lo, hi, _ = RANGES[key]
        return max(lo, min(hi, int(value)))
    default = DEFAULT_SETTINGS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(f"bad value for {key}")
        return value
    if isinstance(default, str):
        return str(value)[:500]
    return value


def detect_model(compatible=None):
    """Raspberry Pi family from the device tree."""
    if os.environ.get("PLUMETV_MODEL") in MODELS:
        return os.environ["PLUMETV_MODEL"]
    if compatible is None:
        try:
            compatible = Path("/proc/device-tree/compatible").read_bytes(
            ).decode(errors="replace")
        except OSError:
            compatible = ""
    for token, model in (("model-zero-2", "zero2"), ("bcm2712", "pi5"),
                         ("bcm2711", "pi4"), ("bcm2837", "pi3"),
                         ("bcm2835", "zero")):
        if token in compatible:
            return model
    if "bcm2836" in compatible:
        return "pi3"
    # Unknown board: 1 GB or less behaves like the light profile.
    try:
        kb = int(Path("/proc/meminfo").read_text().split()[1])
    except (OSError, ValueError, IndexError):
        kb = 0
    return "pi4" if kb > 1_500_000 else "pi3"


def write_json(path, data, mode=0o644):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def read_json(path, fallback):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def read_kept(path, mode=0o644):
    """Settings and accounts, with a second copy: a worn SD card or a
    plug pulled at the wrong time must not empty the box."""
    path = Path(path)
    spare = path.with_name(path.name + ".good")
    data = read_json(path, None)
    if isinstance(data, dict):
        if data and data != read_json(spare, None):
            write_json(spare, data, mode)
        return data
    data = read_json(spare, {})
    if data:
        print(f"{path.name}: unreadable, second copy used", flush=True)
    return data if isinstance(data, dict) else {}


def hash_pin(pin, salt=None):
    salt = salt or _secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(),
                                 50_000).hex()
    return f"{salt}${digest}"


def check_pin(stored, pin):
    if not stored:
        return True
    salt = stored.split("$")[0]
    return hmac.compare_digest(hash_pin(str(pin or ""), salt), stored)


def new_profile(pid, name, kids=False, guest=False):
    return {"id": pid, "name": name, "kids": kids, "guest": guest,
            "favorites": [], "recents": [], "continue": [],
            "order": [], "expires": 0}


class State:
    def __init__(self, data_dir="/var/lib/plumetv", root=ROOT, model=None):
        self.dir = Path(data_dir)
        self.root = Path(root)
        self.lock = threading.RLock()
        self.model = model or detect_model()
        self.light = self.model in LIGHT
        saved = read_kept(self.dir / "state.json")
        self.settings = copy.deepcopy(DEFAULT_SETTINGS)
        for key, value in (saved.get("settings") or {}).items():
            try:
                self.settings[key] = coerce(key, value)
            except (ValueError, TypeError):
                pass
        self.profiles = saved.get("profiles") or [
            new_profile("main", "PlumeTV")]
        self.active = saved.get("active", self.profiles[0]["id"])
        self.data = saved.get("data") or {}
        self.onboarded = bool(saved.get("onboarded"))
        self.secrets = read_kept(self.dir / "secrets.json", 0o600)
        self.unlocked_until = 0
        self._strings = {}
        self.end_guest_if_needed(force=True)

    @property
    def device_id(self):
        """Random name of this box for media servers."""
        if not self.data.get("device"):
            self.data["device"] = "plumetv-" + os.urandom(8).hex()
            self.save()
        return self.data["device"]

    # -- persistence ------------------------------------------------
    def save(self):
        with self.lock:
            write_json(self.dir / "state.json", {
                "settings": self.settings, "profiles": self.profiles,
                "active": self.active, "data": self.data,
                "onboarded": self.onboarded})

    def set_secret(self, key, value):
        with self.lock:
            if value:
                self.secrets[key] = value
            else:
                self.secrets.pop(key, None)
            write_json(self.dir / "secrets.json", self.secrets, 0o600)

    # -- profiles ---------------------------------------------------
        if not value:  # signed out: not in the second copy either
            (self.dir / "secrets.json.good").unlink(missing_ok=True)

    @property
    def profile(self):
        return next((p for p in self.profiles if p["id"] == self.active),
                    self.profiles[0])

    @property
    def locked(self):
        """Kids profile with a parental PIN: settings, store and
        profile switching need the PIN."""
        return bool(self.profile["kids"] and self.secrets.get("parental")
                    and time.time() > self.unlocked_until)

    # -- children: daily time and bedtime --------------------------------
    def screen_time(self):
        """Minutes used today, and minutes added by a parent."""
        today = time.strftime("%Y-%m-%d")
        data = self.data.get("screenTime")
        if not data or data["day"] != today:
            data = self.data["screenTime"] = {"day": today, "used": {},
                                              "extra": {}, "until": {}}
        return data

    def add_screen_time(self, minutes):
        used = self.screen_time()["used"]
        used[self.active] = used.get(self.active, 0) + minutes
        self.save()

    def grant_time(self, minutes=30):
        data = self.screen_time()
        used = data["used"].get(self.active, 0)
        limit = self.settings["kidsMinutes"]
        # Counted from now, however far over the limit we are.
        data["extra"][self.active] = max(0, used - limit) + minutes
        data["until"][self.active] = time.time() + minutes * 60
        self.save()

    @property
    def time_over(self):
        """None, "limit" or "bedtime" for the current child."""
        if not self.profile["kids"] or (self.secrets.get("parental")
                                        and not self.locked):
            return None
        data, limit = self.screen_time(), self.settings["kidsMinutes"]
        if data["until"].get(self.active, 0) > time.time():
            return None
        bed, now = self.settings["kidsBedtime"], time.strftime("%H:%M")
        if bed != "off" and (now >= bed or now < "06:00"):
            return "bedtime"
        if limit and data["used"].get(self.active, 0) >= limit + \
                data["extra"].get(self.active, 0):
            return "limit"
        return None

    def unlock(self, pin, minutes=5):
        if not check_pin(self.secrets.get("parental"), pin):
            return False
        self.unlocked_until = time.time() + minutes * 60
        return True

    def add_profile(self, name, kids=False):
        taken = {p["id"] for p in self.profiles}
        n = 1
        while f"p{n}" in taken:
            n += 1
        profile = new_profile(f"p{n}", name[:40], kids)
        self.profiles.append(profile)
        self.save()
        return profile

    def start_guest(self):
        self.profiles = [p for p in self.profiles if not p["guest"]]
        guest = new_profile("guest", self.t("guest_mode"), guest=True)
        guest["expires"] = time.time() + self.settings["guestSessionMin"] * 60
        self.profiles.append(guest)
        self.active = "guest"
        self.save()

    def end_guest_if_needed(self, force=False):
        guest = next((p for p in self.profiles if p.get("guest")), None)
        if not guest or (not force and guest["expires"] > time.time()
                         and self.active == "guest"):
            return False
        self.profiles = [p for p in self.profiles if not p.get("guest")]
        if self.active == "guest":
            self.active = self.profiles[0]["id"]
        self.save()
        return True

    def push_recent(self, app_id):
        recents = [r for r in self.profile["recents"] if r != app_id]
        self.profile["recents"] = [app_id, *recents][:12]
        self.save()

    def push_played(self, entry):
        """The last ones of each app, for its first page."""
        old = [p for p in self.profile.get("played", [])
               if p["key"] != entry["key"]]
        mine = [p for p in old if p["app"] == entry["app"]][:11]
        self.profile["played"] = [entry, *mine, *(
            p for p in old if p["app"] != entry["app"])]
        self.save()

    def remember_position(self, entry, position, duration):
        """Continue watching: kept between 1 and 95 % of the video."""
        items = [i for i in self.profile["continue"]
                 if i["key"] != entry["key"]]
        if duration and position > 30 and position < duration * .95:
            items.insert(0, {**entry, "position": int(position),
                             "duration": int(duration)})
        self.profile["continue"] = items[:20]
        self.save()

    def toggle_favorite(self, key):
        favs = self.profile["favorites"]
        if key in favs:
            favs.remove(key)
        else:
            favs.append(key)
        self.save()
        return key in favs

    # -- translations -----------------------------------------------
    def strings(self, lang=None):
        lang = lang or self.settings["language"]
        if lang not in self._strings:
            base = read_json(self.root / "shell/i18n/en.json", {})
            other = read_json(self.root / f"shell/i18n/{lang}.json", {})
            self._strings = {lang: {**base, **other}}
        return self._strings[lang]

    def t(self, key, **values):
        text = self.strings().get(key, key)
        for name, value in values.items():
            text = text.replace("{%s}" % name, str(value))
        return text

    # -- backup -----------------------------------------------------
    def export(self):
        return {"plumetv": 1, "settings": self.settings,
                "profiles": [p for p in self.profiles if not p["guest"]],
                "playlists": self.data.get("playlists", [])}

    def restore(self, payload):
        if not isinstance(payload, dict) or "settings" not in payload:
            raise ValueError("not a PlumeTV backup")
        for key, value in payload["settings"].items():
            try:
                self.settings[key] = coerce(key, value)
            except (ValueError, TypeError):
                pass
        profiles = [
            {**new_profile(p["id"], str(p["name"])[:40]),
             **{k: p[k] for k in new_profile("", "") if k in p}}
            for p in payload.get("profiles", [])
            if isinstance(p, dict) and p.get("id") and p.get("name")]
        if profiles:
            self.profiles = profiles
            self.active = profiles[0]["id"]
        if isinstance(payload.get("playlists"), list):
            self.data["playlists"] = payload["playlists"]
        self.save()
