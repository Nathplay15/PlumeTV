#!/usr/bin/env python3
"""Validate PlumeTV catalog manifests.

Checks, with no external dependency:
- valid JSON and required fields present;
- unique, well-formed ids;
- type/model coherence: a "web" app can never target Pi Zero or Pi 3
  (no browser on the light profile);
- install method coherent with the type;
- known permissions;
- countries/languages (optional, retrocompatible): ISO 3166-1 alpha-2
  country codes, or ["*"] alone for worldwide; ISO 639 language codes.
  Countries only drive store recommendations ("Popular in your
  country") — PlumeTV never geo-blocks a download; a service may
  geo-restrict its own playback by IP/account, which is documented in
  each proprietary web manifest (Widevine L3 = SD must be stated);
- lean-launcher size budget: every app declares its estimated
  installed size (size_kb), and a native app targeting Pi Zero must
  stay within MAX_ZERO_NATIVE_KB — optional features ship as small
  downloadable catalog apps, never by growing the built-in launcher.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS_DIR = ROOT / "catalog" / "apps"

REMOTE = {"up", "down", "left", "right", "ok", "back", "menu", "play",
          "search", "pageup", "pagedown"}
MODELS = {"zero", "zero2", "pi3", "pi4", "pi5"}
LIGHT_MODELS = {"zero", "zero2", "pi3"}
TYPES = {"native", "web", "debian", "kodi"}
PERMISSIONS = {"network", "files", "bluetooth", "cast", "recording", "microphone", "none"}
METHOD_BY_TYPE = {"native": "plumetv-package", "web": "web-app", "debian": "apt",
                  "kodi": "kodi"}
CATEGORIES = {"media", "music", "games", "web", "utilities", "home",
              "photos", "reading", "communication", "education", "system"}
REQUIRED = ["id", "name", "description", "type", "models", "install", "permissions",
            "version", "size_kb", "category", "license", "source"]
# Lean-launcher budget: a downloadable native app that runs on Pi Zero
# (512 MB RAM, small SD cards) stays under 10 MiB installed. Heavier
# payloads (emulator cores, media) are separate optional downloads.
MAX_ZERO_NATIVE_KB = 10240


def validate(path: Path) -> list[str]:
    errors = []
    try:
        m = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"{path.name}: invalid JSON ({e})"]

    for field in REQUIRED:
        if field not in m:
            errors.append(f"{path.name}: missing field '{field}'")
    if errors:
        return errors

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", m["id"]):
        errors.append(f"{path.name}: invalid id '{m['id']}'")
    if path.stem != m["id"]:
        errors.append(f"{path.name}: filename must be '{m['id']}.json'")
    if m["type"] not in TYPES:
        errors.append(f"{path.name}: unknown type '{m['type']}'")
    models = set(m["models"])
    if not models or not models <= MODELS:
        errors.append(f"{path.name}: invalid models {sorted(models - MODELS)}")
    install = m["install"]
    if install.get("launch", "gui") not in ("gui", "terminal"):
        errors.append(f"{path.name}: unknown install.launch")
    if install.get("input", "pointer") not in ("pointer", "keys"):
        errors.append(f"{path.name}: unknown install.input")
    search = install.get("search", "https://{q}")
    if not search.startswith("https://") or search.count("{q}") != 1:
        errors.append(f"{path.name}: install.search needs https and one {{q}}")
    source = install.get("source")
    if source and not (ROOT / f"system/files/{source}.sources").is_file():
        errors.append(f"{path.name}: unknown install.source {source}")
    for name, keys in (install.get("remote") or {}).items():
        if name not in REMOTE or not re.fullmatch(
                r"((ctrl|alt|shift)\+)*[a-z0-9]+", keys):
            errors.append(f"{path.name}: bad install.remote {name}={keys}")
    if m["type"] == "web" and models & LIGHT_MODELS:
        errors.append(
            f"{path.name}: a web app cannot target the light profile "
            f"({sorted(models & LIGHT_MODELS)}) — no browser on Pi Zero/Pi 3"
        )
    method = m["install"].get("method")
    if m["type"] in METHOD_BY_TYPE and method != METHOD_BY_TYPE[m["type"]]:
        errors.append(f"{path.name}: method '{method}' incoherent with type '{m['type']}'")
    if method == "web-app" and not str(m["install"].get("url", "")).startswith("https://"):
        errors.append(f"{path.name}: a web app requires an https URL")
    if method == "kodi":
        if not re.fullmatch(r"plugin\.(video|audio)\.[a-z0-9._-]+",
                            install.get("addon", "")):
            errors.append(f"{path.name}: bad install.addon")
        if not re.fullmatch(r"[\w./?=&-]*", install.get("page", "")):
            errors.append(f"{path.name}: bad install.page")
        if "sign_in" in install and not all(
                re.fullmatch(r"[\w./?=&-]+", x) for x in install["sign_in"]):
            errors.append(f"{path.name}: bad install.sign_in")
        for got in install.get("archives", []):
            if not (got.get("url", "").startswith("https://") and
                    re.fullmatch(r"[0-9a-f]{64}", got.get("sha256", ""))):
                errors.append(f"{path.name}: install.archives needs https "
                              "addresses and their sha256")
        if "account" in install and \
                set(install["account"]) != {"user", "password"}:
            errors.append(f"{path.name}: install.account needs the settings "
                          "for user and password")
        if models & {"zero", "zero2"}:
            errors.append(f"{path.name}: Kodi needs a Pi 3 or more")
    if method in ("plumetv-package", "apt") and not m["install"].get("package"):
        errors.append(f"{path.name}: missing install.package field")
    unknown = set(m["permissions"]) - PERMISSIONS
    if unknown:
        errors.append(f"{path.name}: unknown permissions {sorted(unknown)}")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", m["version"]):
        errors.append(f"{path.name}: invalid version '{m['version']}'")
    if m["category"] not in CATEGORIES:
        errors.append(f"{path.name}: unknown category '{m['category']}'")
    if not str(m["license"]).strip():
        errors.append(f"{path.name}: license (SPDX id) is required")
    if not str(m["source"]).startswith("https://"):
        errors.append(f"{path.name}: source must be the official https project page")
    countries = m.get("countries", ["*"])
    if (not isinstance(countries, list) or not countries
            or len(set(countries)) != len(countries)
            or any(not isinstance(c, str) or
                   (c != "*" and not re.fullmatch(r"[A-Z]{2}", c))
                   for c in countries)
            or ("*" in countries and len(countries) > 1)):
        errors.append(
            f"{path.name}: countries must be unique ISO alpha-2 codes, "
            'or ["*"] alone for worldwide')
    languages = m.get("languages", [])
    if (not isinstance(languages, list)
            or len(set(languages)) != len(languages)
            or any(not isinstance(l, str) or
                   not re.fullmatch(r"[a-z]{2,3}", l) for l in languages)):
        errors.append(
            f"{path.name}: languages must be unique ISO 639 codes")
    if (m["type"] == "web" and m["license"] == "Proprietary"
            and m["category"] in ("media", "web")
            and "Widevine" not in m["description"]):
        errors.append(
            f"{path.name}: proprietary video web app must state its "
            "Widevine/SD limit honestly in the description")
    size = m["size_kb"]
    if not isinstance(size, int) or isinstance(size, bool) or size < 1:
        errors.append(f"{path.name}: size_kb must be a positive integer")
    elif m["type"] == "native" and "zero" in models and size > MAX_ZERO_NATIVE_KB:
        errors.append(
            f"{path.name}: {size} KiB exceeds the Pi Zero catalog budget "
            f"({MAX_ZERO_NATIVE_KB} KiB) — split heavy payloads into "
            "separate optional downloads"
        )
    return errors


def main() -> int:
    files = sorted(APPS_DIR.glob("*.json"))
    if not files:
        print("No manifest found in catalog/apps/", file=sys.stderr)
        return 1
    all_errors: list[str] = []
    seen: set[str] = set()
    for f in files:
        all_errors += validate(f)
        try:
            app_id = json.loads(f.read_text(encoding="utf-8"))["id"]
            if app_id in seen:
                all_errors.append(f"{f.name}: duplicate id '{app_id}'")
            seen.add(app_id)
        except Exception:
            pass
    # The generated index the shell loads must match the manifests.
    index_path = ROOT / "catalog" / "index.json"
    try:
        from build_catalog_index import build
        if json.loads(index_path.read_text(encoding="utf-8")) != build():
            all_errors.append(
                "catalog/index.json is stale — run "
                "python3 tools/build_catalog_index.py")
    except Exception:
        all_errors.append(
            "catalog/index.json missing/unreadable — run "
            "python3 tools/build_catalog_index.py")
    if all_errors:
        print("Invalid catalog:")
        for e in all_errors:
            print(f"  - {e}")
        return 1
    print(f"Catalog valid: {len(files)} apps.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
