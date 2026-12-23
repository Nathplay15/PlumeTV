#!/usr/bin/env python3
"""Validate PlumeTV interface translations.

Every language in shell/i18n/ must have exactly the same keys as
English, keep its {placeholders}, and be listed in
index.json. No external dependency.
"""
import json
import re
import sys
from pathlib import Path

I18N = Path(__file__).resolve().parent.parent / "shell" / "i18n"


def main() -> int:
    en = json.loads((I18N / "en.json").read_text(encoding="utf-8"))
    index = json.loads((I18N / "index.json").read_text(encoding="utf-8"))
    listed = {entry["code"] for entry in index["languages"]}
    partial = {entry["code"] for entry in index["languages"]
               if entry.get("partial")}
    errors = [f"{code} must stay complete" for code in
              ("en", "fr", "es", "de", "it", "pt") if code in partial]
    files = {p.stem for p in I18N.glob("*.json")} - {"index"}
    if files != listed:
        errors.append(f"index.json mismatch: files={sorted(files)} listed={sorted(listed)}")
    for code in sorted(files):
        data = json.loads((I18N / f"{code}.json").read_text(encoding="utf-8"))
        if code in partial:
            # Community locale in progress: subset of en keys, the
            # shell falls back to English per missing key.
            extra = set(data) - set(en)
            if extra:
                errors.append(f"{code}.json: extra keys {sorted(extra)}")
            if "_name" not in data or "home" not in data:
                errors.append(f"{code}.json: partial locale needs _name+home")
        elif set(data) != set(en):
            errors.append(
                f"{code}.json: keys differ from en "
                f"(missing={sorted(set(en) - set(data))}, extra={sorted(set(data) - set(en))})"
            )
            continue
        for key, value in en.items():
            if key not in data:
                continue
            if isinstance(value, str):
                for placeholder in re.findall(r"\{\w+\}", value):
                    if placeholder not in data[key]:
                        errors.append(f"{code}.json: '{key}' lost placeholder {placeholder}")
            if isinstance(data[key], str) and not data[key].strip():
                errors.append(f"{code}.json: '{key}' is empty")
    if errors:
        print("Invalid translations:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"Translations valid: {len(files)} languages "
          f"({len(partial)} partial), {len(en)} keys in en.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
