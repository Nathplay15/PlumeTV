"""Extras backends: cast receivers, Bluetooth, wallpapers online,
settings import, VPN, voice search, offline/sync/NAS/notifications.

Pure logic + command builders, unit-tested. Daemons themselves
(gmediarender, shairport-sync, UxPlay, BlueZ) run as systemd units
from the image; sender/phone behaviour needs real-hardware tests.
"""
import json
import re
import urllib.parse

# ---- Cast receivers -------------------------------------------------
# DLNA (gmediarender) and AirPlay audio (shairport-sync) run on every
# model including Pi Zero; AirPlay video (UxPlay) is full-profile;
# Miracast sink needs Wi-Fi Direct (Pi 3+). Official Google Cast is
# impossible (proprietary protocol + certification): the catalog app
# stays experimental/unofficial, never a Chromecast, no DRM.

def cast_commands(model, name="PlumeTV"):
    cmds = {
        "dlna": ["gmediarender", "-f", name, "--gstout-audiosink=alsasink"],
        "airplay_audio": ["shairport-sync", "-a", name],
    }
    if model in ("pi4", "pi5"):
        cmds["airplay_video"] = ["uxplay", "-n", name, "-nh"]
    if model not in ("zero", "zero2"):
        cmds["miracast"] = ["miracle-sinkctl", "run"]
    return cmds


# ---- Bluetooth (BlueZ) ----------------------------------------------
_BT_LINE = re.compile(r"^Device ([0-9A-Fa-f:]{17}) (.+)$")


def parse_bluetooth_devices(text):
    """Parse `bluetoothctl devices` / scan output."""
    devices = []
    for line in (text or "").splitlines():
        m = _BT_LINE.match(line.strip())
        if m:
            devices.append({"mac": m.group(1).upper(),
                            "name": m.group(2).strip()})
    return devices


def bluetooth_pair_commands(mac):
    if not re.fullmatch(r"[0-9A-Fa-f:]{17}", mac or ""):
        raise ValueError("bad Bluetooth MAC")
    return [["bluetoothctl", "pair", mac],
            ["bluetoothctl", "trust", mac],
            ["bluetoothctl", "connect", mac]]


# ---- Wallpapers online (Openverse, free licenses) -------------------

def openverse_search_url(query, page_size=24):
    params = urllib.parse.urlencode({
        "q": query, "license_type": "all", "size": "large",
        "page_size": page_size})
    return f"https://api.openverse.org/v1/images/?{params}"


def parse_openverse(data):
    out = []
    for item in (data or {}).get("results", []):
        url = item.get("url")
        if url and (item.get("width") or 0) >= 1280:
            out.append({"id": item.get("id"), "title": item.get("title"),
                        "url": url, "license": item.get("license"),
                        "creator": item.get("creator")})
    return out


def wallpaper_cache_evictions(entries, cap_mb=50):
    """entries: [{id, size_mb, last_used}] oldest first out."""
    total = sum(e["size_mb"] for e in entries)
    evict = []
    for entry in sorted(entries, key=lambda e: e["last_used"]):
        if total <= cap_mb:
            break
        evict.append(entry["id"])
        total -= entry["size_mb"]
    return evict


# ---- Settings import -------------------------------------------------

def import_settings(payload, defaults):
    """Merge an exported backup over defaults, same-type keys only,
    secrets never imported (AI key lives outside settings)."""
    if isinstance(payload, (str, bytes)):
        payload = json.loads(payload)
    saved = (payload or {}).get("settings", payload) or {}
    merged = dict(defaults)
    imported, skipped = [], []
    for key, value in saved.items():
        if key in defaults and isinstance(value, type(defaults[key])):
            merged[key] = value
            imported.append(key)
        else:
            skipped.append(key)
    return {"settings": merged, "imported": imported, "skipped": skipped}


# ---- VPN -------------------------------------------------------------

def validate_wireguard_config(text):
    errors = []
    if "[Interface]" not in text:
        errors.append("missing [Interface]")
    if "PrivateKey" not in text:
        errors.append("missing PrivateKey")
    if "[Peer]" not in text or "PublicKey" not in text:
        errors.append("missing [Peer] PublicKey")
    if "Endpoint" not in text:
        errors.append("missing Endpoint")
    return errors


def vpn_command(kind, config_path, action="up"):
    if kind == "wireguard":
        return ["wg-quick", action, config_path]
    if kind == "openvpn":
        if action == "up":
            return ["openvpn", "--config", config_path, "--daemon"]
        return ["pkill", "-f", f"openvpn.*{config_path}"]
    raise ValueError(f"unknown VPN kind {kind}")


# ---- Voice search ----------------------------------------------------
# Local stack (openWakeWord + whisper.cpp/Vosk + Piper) produces a
# transcript; this maps it to a shell search. No cloud involved.

_SEARCH_PREFIXES = ("search for ", "search ", "find ", "recherche ",
                    "cherche ", "trouve ", "busca ", "suche ")


def voice_search_query(transcript):
    text = " ".join((transcript or "").strip().lower().split())
    for prefix in _SEARCH_PREFIXES:
        if text.startswith(prefix):
            return text[len(prefix):].strip()
    return text


# ---- Offline downloads / sync / NAS / notifications ------------------

def offline_download_plan(items, quota_gb):
    """items: [{id, size_gb, watched}] -> keep list within quota,
    watched evicted first (mirrors shell offlineEvictions)."""
    total = sum(i["size_gb"] for i in items)
    keep = list(items)
    for item in sorted(items, key=lambda i: (not i.get("watched"),)):
        if total <= quota_gb:
            break
        keep.remove(item)
        total -= item["size_gb"]
    return {"keep": [i["id"] for i in keep], "total_gb": total}


def sync_merge(local, remote):
    """Last-writer-wins with tombstones (mirrors shell mergeSyncEntries)."""
    merged = {}
    for entry in list(local) + list(remote):
        key = entry["key"]
        if key not in merged or entry["updated"] > merged[key]["updated"]:
            merged[key] = entry
    return [e for e in merged.values() if not e.get("deleted")]


def parse_avahi_browse(text):
    """Parse `avahi-browse -rtp` output into NAS services."""
    services = []
    kinds = {"_smb._tcp": "smb", "_nfs._tcp": "nfs",
             "_afpovertcp._tcp": "afp", "_webdav._tcp": "webdav"}
    for line in (text or "").splitlines():
        parts = line.split(";")
        if len(parts) >= 9 and parts[0] == "=":
            kind = kinds.get(parts[4])
            if kind:
                services.append({"kind": kind, "name": parts[3],
                                 "host": parts[6], "port": int(parts[8])})
    return services


def notification_allowed(enabled, dnd, hour):
    if not enabled or dnd == "always":
        return False
    if dnd == "night" and (hour >= 22 or hour < 7):
        return False
    return True
