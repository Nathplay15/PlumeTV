#!/usr/bin/env python3
"""Validate PlumeTV catalog manifests.

Checks, with no external dependency:
- valid JSON and required fields present;
- unique, well-formed ids;
- type/model coherence: a "web" app can never target Pi Zero or Pi 3
  (no browser on the light profile);
- install method coherent with the type;
- known permissions.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS_DIR = ROOT / "catalog" / "apps"

MODELS = {"zero", "zero2", "pi3", "pi4", "pi5"}
LIGHT_MODELS = {"zero", "zero2", "pi3"}
TYPES = {"native", "web", "debian"}
PERMISSIONS = {"network", "files", "bluetooth", "cast", "recording", "none"}
METHOD_BY_TYPE = {"native": "plumetv-package", "web": "web-app", "debian": "apt"}
REQUIRED = ["id", "name", "description", "type", "models", "install", "permissions", "version"]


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
    if method in ("plumetv-package", "apt") and not m["install"].get("package"):
        errors.append(f"{path.name}: missing install.package field")
    unknown = set(m["permissions"]) - PERMISSIONS
    if unknown:
        errors.append(f"{path.name}: unknown permissions {sorted(unknown)}")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", m["version"]):
        errors.append(f"{path.name}: invalid version '{m['version']}'")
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
    if all_errors:
        print("Invalid catalog:")
        for e in all_errors:
            print(f"  - {e}")
        return 1
    print(f"Catalog valid: {len(files)} apps.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
