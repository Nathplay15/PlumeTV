#!/usr/bin/env python3
"""Catalog validator tests (no dependency: just run the file)."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import validate_catalog as vc  # noqa: E402

BASE = {
    "id": "test-app", "name": "Test", "description": "Test application.",
    "type": "native", "models": ["zero", "pi5"],
    "install": {"method": "plumetv-package", "package": "plumetv-test"},
    "permissions": ["network"], "version": "0.1.0", "size_kb": 300,
    "category": "media", "license": "MIT",
    "source": "https://github.com/Nathplay15/PlumeTV",
}


def check(manifest, expect_errors, label):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / f"{manifest.get('id', 'x')}.json"
        p.write_text(json.dumps(manifest), encoding="utf-8")
        errors = vc.validate(p)
    ok = bool(errors) == expect_errors
    print(f"{'OK  ' if ok else 'FAIL'} {label}" + (f" -> {errors}" if errors else ""))
    return ok


def main():
    results = [
        check(BASE, False, "valid native manifest (Pi Zero included)"),
        check({**BASE, "type": "web", "models": ["zero"],
               "install": {"method": "web-app", "url": "https://example.com"}},
              True, "web app on Pi Zero rejected"),
        check({**BASE, "type": "web", "models": ["pi4", "pi5"],
               "install": {"method": "web-app", "url": "https://example.com"}},
              False, "web app on Pi 4/5 accepted"),
        check({k: v for k, v in BASE.items() if k != "models"},
              True, "missing field rejected"),
        check({**BASE, "permissions": ["root"]},
              True, "unknown permission rejected"),
        check({**BASE, "version": "1.0"},
              True, "invalid version rejected"),
        check({k: v for k, v in BASE.items() if k != "size_kb"},
              True, "missing size_kb rejected (lean-launcher budget)"),
        check({**BASE, "size_kb": 99999},
              True, "oversized Pi Zero native app rejected"),
        check({**BASE, "permissions": ["microphone", "bluetooth"]},
              False, "microphone permission accepted"),
        check({**BASE, "category": "pirate-streams"},
              True, "unknown category rejected"),
        check({k: v for k, v in BASE.items() if k != "license"},
              True, "missing license rejected"),
        check({**BASE, "source": "http://example.com"},
              True, "non-https source rejected"),
        check({**BASE, "countries": ["FR", "BE"], "languages": ["fr"]},
              False, "countries/languages accepted"),
        check({**BASE, "countries": ["*"]},
              False, "worldwide countries accepted"),
        check({**BASE, "countries": ["*", "FR"]},
              True, "worldwide mixed with a country rejected"),
        check({**BASE, "countries": ["fr"]},
              True, "lowercase country code rejected"),
        check({**BASE, "countries": ["FRA"]},
              True, "alpha-3 country code rejected"),
        check({**BASE, "languages": ["FR"]},
              True, "uppercase language code rejected"),
        check({**BASE, "type": "web", "models": ["pi4", "pi5"],
               "license": "Proprietary", "category": "media",
               "install": {"method": "web-app", "url": "https://example.com"}},
              True, "proprietary video web app without Widevine note rejected"),
        check({**BASE, "type": "web", "models": ["pi4", "pi5"],
               "license": "Proprietary", "category": "media",
               "description": "Streaming, SD only (Widevine L3).",
               "install": {"method": "web-app", "url": "https://example.com"}},
              False, "proprietary video web app with Widevine note accepted"),
    ]
    real = vc.main()
    results.append(real == 0)
    print("OK   real catalog valid" if real == 0 else "FAIL real catalog")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
