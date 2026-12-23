#!/usr/bin/env python3
"""Writes system/keymaps.json, the letters printed on the keyboards of
each country, from the X keyboard data and `ckbcomp` (Debian packages
xkb-data and console-setup).

  python3 tools/build_keymaps.py [root of a Debian system]
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/")
LAYOUTS = ("us", "fr", "be", "ch", "de", "es", "it", "pt", "gb", "se", "no",
           "dk", "fi", "pl", "cz", "sk", "hu", "ro", "tr", "br")
DEAD = {"circumflex": "^", "diaeresis": "¨", "grave": "`", "acute": "´",
        "tilde": "~", "caron": "ˇ", "cedilla": "¸", "ogonek": "˛",
        "abovering": "°", "breve": "˘", "abovedot": "˙",
        "doubleacute": "˝"}
CODES = [*range(2, 14), *range(16, 28), *range(30, 42), 43, *range(44, 54),
         86, 89]


def char(name):
    name = name.lstrip("+")
    if name.startswith("U+"):
        return chr(int(name[2:], 16))
    return DEAD.get(name.removeprefix("dead_"), " ")


def layout(name):
    text = subprocess.run(
        ["perl", ROOT / "usr/bin/ckbcomp",
         f"-I{ROOT / 'usr/share/X11/xkb'}", name],
        capture_output=True, text=True, check=True).stdout
    keys = {int(n): "".join(map(char, names.split()[:4]))
            for n, names in re.findall(r"(?m)^keycode +(\d+) = (.*)", text)}
    return {str(n): keys[n] for n in CODES if keys.get(n, "").strip()}


maps = {name: layout(name) for name in LAYOUTS}
out = Path(__file__).resolve().parent.parent / "system/keymaps.json"
out.write_text("{\n" + ",\n".join(
    f' "{name}": {json.dumps(keys, ensure_ascii=False)}'
    for name, keys in maps.items()) + "\n}\n")
print(f"{len(maps)} layouts, {out.stat().st_size} bytes")
