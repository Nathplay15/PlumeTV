#!/usr/bin/env python3
"""Generate catalog/index.json from the app manifests.

The shell loads this single index instead of embedding the whole
catalog in the launcher code — the catalog can grow to hundreds of
apps while the built-in interface stays lean. Run after adding or
editing a manifest; tools/validate_catalog.py checks it is fresh.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPS_DIR = ROOT / "catalog" / "apps"
INDEX = ROOT / "catalog" / "index.json"
FIELDS = ["id", "name", "icon", "type", "models", "category",
          "size_kb", "license", "description", "countries", "languages"]
DEFAULTS = {"countries": ["*"], "languages": []}


def build() -> dict:
    apps = []
    for f in sorted(APPS_DIR.glob("*.json")):
        m = json.loads(f.read_text(encoding="utf-8"))
        apps.append({k: m.get(k, DEFAULTS.get(k)) for k in FIELDS})
    apps.sort(key=lambda a: (a["category"], a["name"].lower()))
    return {"apps": apps}


def main() -> int:
    INDEX.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n",
                     encoding="utf-8")
    print(f"Catalog index written: {len(build()['apps'])} apps.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
