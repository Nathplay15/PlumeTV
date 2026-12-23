#!/usr/bin/env python3
"""Generate catalog/index.json from the app manifests.

The core loads this single index. Run after adding or
editing a manifest; tools/validate_catalog.py checks it is fresh.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS_DIR = ROOT / "catalog" / "apps"
INDEX = ROOT / "catalog" / "index.json"
LOGOS = ROOT / "catalog" / "logos"
FIELDS = ["id", "name", "type", "models", "category", "install",
          "permissions", "version", "size_kb", "license", "description",
          "countries", "languages"]
DEFAULTS = {"countries": ["*"], "languages": []}
# Order of the "Popular" rows after the ones of the user's country.
RANKED = ["youtube-web", "netflix-web", "prime-video-web", "disney-plus-web",
          "spotify-web", "max-web", "hbo-max-web", "apple-tv-web",
          "paramount-plus-web", "crunchyroll-web", "twitch-web", "dazn-web",
          "deezer-web", "plex", "kodi", "retrogaming", "mubi-web",
          "youtube-music-web", "tidal-web", "kitchen-timer", "photo-frame"]


def build() -> dict:
    apps = []
    colours = json.loads((LOGOS / "colours.json").read_text("utf-8"))
    for f in sorted(APPS_DIR.glob("*.json")):
        m = json.loads(f.read_text(encoding="utf-8"))
        app = {k: m.get(k, DEFAULTS.get(k)) for k in FIELDS}
        # Services that need the Widevine module, installed on demand.
        app["drm"] = m["type"] == "web" and m["license"] == "Proprietary" \
            and m["category"] in ("media", "web", "music")
        app["color"] = colours.get(m["id"], "#1e2230")
        app["logo"] = (LOGOS / f"{m['id']}.png").exists()
        if m["id"] in RANKED:
            app["rank"] = RANKED.index(m["id"])
        apps.append(app)
    apps.sort(key=lambda a: (a["category"], a["name"].lower()))
    return {"apps": apps}


def main() -> int:
    INDEX.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n",
                     encoding="utf-8")
    print(f"Catalog index written: {len(build()['apps'])} apps.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
