#!/usr/bin/env python3
"""Build catalog/logos/<id>.png and the card colours of every app.

Maintainer tool (not run on the TV). Logos come from public
collections listed in catalog/logos/README.md, checked out locally:

  python3 tools/build_logos.py --tv ../tv-logos --dash ../dashboard-icons \
      --iconify ../icons --simple ../simple-icons \
      --pkg ../deb-icons

catalog/logos/sources.json maps an app id to "<collection>:<name>".
Needs Pillow and CairoSVG.
"""
import argparse
import colorsys
import io
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "catalog" / "logos"
BOX = (360, 200)


def svg(data, width=900):
    import cairosvg
    return Image.open(io.BytesIO(cairosvg.svg2png(
        bytestring=data.encode(), output_width=width)))


def load(ref, args):
    kind, name = ref.split(":", 1)
    if kind == "tv":
        return Image.open(Path(args.tv) / f"{name}.png"), None
    if kind == "da":
        return Image.open(Path(args.dash) / "png" / f"{name}.png"), None
    if kind == "si":
        meta = json.loads(next(Path(args.simple).glob(
            "**/simple-icons.json")).read_text(encoding="utf-8"))
        text = next(Path(args.simple).glob(f"**/icons/{name}.svg")).read_text()
        title = text.split("<title>")[1].split("</title>")[0]
        entries = meta if isinstance(meta, list) else meta["icons"]
        colour = next(e["hex"] for e in entries
                      if e["title"].replace("&", "&amp;") == title)
        r, g, b = (int(colour[i:i + 2], 16) for i in (0, 2, 4))
        ink = "#111" if 0.3 * r + 0.59 * g + 0.11 * b > 165 else "#fff"
        return svg(text.replace("<svg ", f'<svg fill="{ink}" ', 1)), (r, g, b)
    if kind == "pkg":
        path = Path(args.pkg) / name
        return (svg(path.read_text(encoding="utf-8")) if path.suffix == ".svg"
                else Image.open(path)), None
    name, _, brand = name.partition("#")
    data = json.loads(next(p for p in Path(args.iconify).glob("*/icons.json")
                           if json.loads(p.read_text(encoding="utf-8"))
                           ["prefix"] == kind).read_text(encoding="utf-8"))
    icon = data["icons"][name]
    width = icon.get("width", data.get("width", 16))
    height = icon.get("height", data.get("height", 16))
    body = icon["body"].replace("currentColor", "#ffffff")
    return svg('<svg xmlns="http://www.w3.org/2000/svg" '
               'xmlns:xlink="http://www.w3.org/1999/xlink" '
               f'viewBox="{icon.get("left", 0)} {icon.get("top", 0)} '
               f'{width} {height}">{body}</svg>'), (tuple(
                   int(brand[i:i + 2], 16) for i in (0, 2, 4))
                   if brand else None)


# Card colours chosen by hand, closer to the services' own apps.
CHOSEN = {"netflix-web": "#0a0a0c", "youtube-web": "#1b1b20",
          "youtube-lite": "#1b1b20", "youtube-music-web": "#1b1b20",
          "disney-plus-web": "#0a1a4f", "spotify-web": "#101312",
          "prime-video-web": "#f4f5f8", "arte-web": "#22150f"}


def background(img):
    """Card colour that keeps the logo readable and on-brand."""
    small = img.resize((48, 48))
    px = [small.getpixel((x, y)) for x in range(48) for y in range(48)]
    edge = [small.getpixel(p) for p in ((3, 24), (44, 24), (24, 3), (24, 44))]
    solid = sum(p[3] > 240 for p in px) / len(px)
    if solid > .82 and all(p[3] > 240 for p in edge) and \
            max(abs(edge[0][i] - e[i]) for e in edge for i in range(3)) < 40:
        return edge[0][:3]  # app-icon artwork: extend its own background
    ink = [p for p in px if p[3] > 128] or [(255, 255, 255, 255)]
    lum = [(.3 * r + .59 * g + .11 * b) for r, g, b, _ in ink]
    dark = sum(v < 70 for v in lum) / len(ink)
    light = sum(v > 200 for v in lum) / len(ink)
    if dark > .12 and light < .5:
        return (244, 245, 248)
    vivid = [p for p in ink if colorsys.rgb_to_hsv(
        *(c / 255 for c in p[:3]))[1] > .35 and max(p[:3]) > 90]
    if light > .75 and not vivid:
        return (30, 34, 48)
    if vivid:
        r, g, b = (sum(p[i] for p in vivid) / len(vivid) / 255 for i in range(3))
        h, s, _ = colorsys.rgb_to_hsv(r, g, b)
        if h < .06 or h > .94:  # red on dark red looks muddy
            return (21, 22, 29)
        return tuple(round(c * 255) for c in
                     colorsys.hsv_to_rgb(h, min(.75, s), .17))
    return (22, 25, 36)


def main():
    ap = argparse.ArgumentParser()
    for name in ("tv", "dash", "iconify", "simple", "pkg"):
        ap.add_argument(f"--{name}", required=True)
    args = ap.parse_args()
    sources = json.loads((OUT / "sources.json").read_text(encoding="utf-8"))
    colours = {}
    for app_id, ref in sorted(sources.items()):
        img, colour = load(ref, args)
        img = img.convert("RGBA")
        img = img.crop(img.getchannel("A").point(
            lambda a: 255 if a > 12 else 0).getbbox())
        img.thumbnail(BOX, Image.LANCZOS)
        colours[app_id] = "#%02x%02x%02x" % tuple(colour or background(img))
        img.quantize(128, method=Image.Quantize.FASTOCTREE).save(
            OUT / f"{app_id}.png", optimize=True)
    colours.update({k: v for k, v in CHOSEN.items() if k in colours})
    (OUT / "colours.json").write_text(
        json.dumps(colours, indent=1) + "\n", encoding="utf-8")
    print(f"{len(colours)} logos")


if __name__ == "__main__":
    main()
