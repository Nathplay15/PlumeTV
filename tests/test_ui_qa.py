#!/usr/bin/env python3
"""UI QA guards: no clipped text, TV safe area, visible focus,
long translations and RTL stay intact. See docs/ui-qa.md."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
css = (ROOT / "shell" / "styles.css").read_text()
app = (ROOT / "shell" / "app.js").read_text()
failures = []


def check(name, ok):
    print(("OK   " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


check("TV safe area variables drive body padding",
      "--safe-x" in css and "padding: var(--safe-y) var(--safe-x)" in css)
check("overscan setting applied from JS",
      'setProperty("--safe-x"' in app and "settings.overscan" in app)
check("no horizontal overflow", "overflow-x: hidden" in css)
check("fluid type scale for 720p..4K", "clamp(14px" in css)
check("tile name/desc ellipsis truncation",
      "-webkit-line-clamp: 2" in css and "-webkit-line-clamp: 3" in css)
check("long text expands on focus",
      ".tile:focus .desc" in css and "-webkit-line-clamp: 8" in css)
check("focus always visible (outline, not none)",
      "outline: 3px solid" in css and "outline: none" not in css)
check("focus scrolled into safe area + never lost",
      "scrollIntoView" in app and "activeElement === document.body" in app)
check("grids shrink instead of clipping on narrow/zoomed screens",
      "minmax(min(220px, 100%), 1fr)" in css)
check("RTL-safe logical properties",
      "margin-inline-start" in css and "text-align: start" in css
      and "margin-left" not in css and "margin-right" not in css)
check("reduced motion respected", "prefers-reduced-motion" in css)
check("search box truncates instead of overflowing",
      "text-overflow: ellipsis" in css)

# Long translations (de/ru/fi) and RTL (ar/he): every key present,
# no empty strings, longest string stays sane for TV layout.
for lang in ("de", "ru", "fi", "ar", "he"):
    data = json.loads((ROOT / "shell" / "i18n" / f"{lang}.json").read_text())
    strings = [v for k, v in data.items() if not k.startswith("_")]
    check(f"{lang}: {len(strings)} strings, none empty, longest "
          f"{max(len(s) for s in strings)} chars",
          all(s.strip() for s in strings)
          and max(len(s) for s in strings) < 220)
    if lang in ("ar", "he"):
        check(f"{lang}: RTL flag set", data.get("_rtl") is True)

# No fixed pixel widths that would clip at 720p.
wide = [int(w) for w in re.findall(r"(?:^|[^-])width:\s*(\d+)px", css)]
check(f"no fixed width > 720px (found {wide})",
      all(w <= 720 for w in wide))

if failures:
    print(f"\n{len(failures)} UI QA check(s) failed")
    sys.exit(1)
print("\nUI QA guards passed.")
