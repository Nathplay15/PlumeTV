#!/usr/bin/env python3
"""Paint the built-in wallpapers (original artwork, no download).

Layered ridges in the haze under a graded sky. Needs numpy and
Pillow, only on the developer's machine: the JPEGs are committed.
"""
from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "shell" / "wallpaper"
W, H = 1920, 1080
# name: sky top, sky horizon, nearest ridge, glow colour, glow x, seed, kind
SCENES = {
    "aurora": ("#050914", "#16304a", "#04070f", "#4be3b0", .62, 4, "aurora"),
    "midnight": ("#070a1c", "#33406f", "#05060f", "#c9d4ff", .74, 11, "ridge"),
    "ocean": ("#06182b", "#2f7f96", "#031019", "#d8f6ff", .3, 7, "sea"),
    "sunset": ("#1c1333", "#e0714f", "#120a18", "#ffd9a0", .55, 21, "ridge"),
    "forest": ("#0c1c1a", "#7fa08a", "#050e0b", "#f0ffd8", .35, 32, "trees"),
    "ember": ("#160a0a", "#a63f22", "#0c0505", "#ffb070", .68, 45, "ridge"),
    "plum": ("#150b24", "#8a4f93", "#0c0614", "#ffd0ee", .42, 53, "ridge"),
    "mono": ("#0c0d10", "#5c626d", "#07080a", "#ffffff", .5, 61, "ridge"),
}


def rgb(text):
    return np.array([int(text[i:i + 2], 16) for i in (1, 3, 5)], float) / 255


def noise(rng, size, start, octaves=8, fall=.5):
    """1-D fractal noise in [-1, 1]."""
    out, amp, total = np.zeros(size), 1.0, 0.0
    x = np.arange(size) / size
    for octave in range(octaves):
        knots = start * 2 ** octave
        pts = rng.uniform(-1, 1, knots + 2)
        pos = x * knots
        i = pos.astype(int)
        f = pos - i
        f = f * f * (3 - 2 * f) if octave < 3 else f
        out += amp * (pts[i] * (1 - f) + pts[i + 1] * f)
        total += amp
        amp *= fall
    return out / total


def paint(top, horizon, near, glow, gx, seed, kind):
    rng = np.random.default_rng(seed)
    top, horizon, near, glow = map(rgb, (top, horizon, near, glow))
    y, x = np.mgrid[0:H, 0:W]
    v = np.clip(y / (H * .72), 0, 1)[..., None] ** 1.5
    img = top * (1 - v) + horizon * v
    d = np.hypot((x - gx * W) / W, (y - H * .60) / W)
    img += glow * (np.exp(-(d / .20) ** 2) * .30
                   + np.exp(-(d / .55) ** 2) * .14)[..., None]
    stars = rng.random((H, W)) > .99955
    img[stars] += (rng.random(stars.sum()) * .7)[:, None] * (
        1 - v[stars]) ** 2
    if kind == "aurora":
        for n in range(4):
            line = H * (.36 + .07 * n) + noise(rng, W, 3, 4) * H * .20
            up = line[None, :] - y
            curtain = np.where(up > 0, np.exp(-up / (H * .17)), np.exp(
                up / 14))
            rays = .62 + .38 * noise(rng, W, 60, 3)[None, :]
            tint = glow if n % 2 else rgb("#5b8cff")
            img += (curtain * rays * .26)[..., None] * tint
    if kind == "sea":
        level = int(H * .60)
        depth = np.clip((y - level) / (H - level), 0, 1)[..., None]
        water = horizon * .75 * (1 - depth) + near * depth
        shimmer = np.stack([noise(rng, W, 26, 4) for _ in range(H - level)])
        path = np.exp(-(((x[level:] - gx * W) / (60 + 300 * depth[level:, :, 0]
                                                 )) ** 2))
        water[level:] += (path * np.clip(shimmer, 0, 1) * 1.0
                          * (1 - depth[level:, :, 0]))[..., None] * glow
        water[level:] += (shimmer * .018)[..., None]
        img = np.where((y >= level)[..., None], water, img)
        layers, base, step = 2, .585, .0
    else:
        layers, base, step = 6, .60, .070
    for n in range(layers):
        near_ness = (n + 1) / layers
        rough = (.045 if kind == "sea" else .06 + .10 * near_ness)
        line = H * (base + step * n) - noise(
            rng, W, 3 + n, 9, .52) * H * rough
        if kind == "sea":
            line = np.minimum(line + H * .03 * n, H * .601)
            keep = y < H * .601
        else:
            keep = True
        if kind == "trees" and n >= 2:
            ground = line.copy()
            count = 260 - n * 26
            for cx in rng.uniform(0, W, count):
                tall = rng.uniform(.5, 1) * H * (.03 + .035 * n)
                reach = np.abs(np.arange(W) - cx)
                cone = ground[int(cx)] - tall + reach * 3.4 + (
                    np.arange(W) % 7) * 1.2
                line = np.where(reach < tall / 3.2, np.minimum(line, cone),
                                line)
        tint = horizon * (1 - near_ness) ** .9 * .82 + near * near_ness ** .7
        soft = np.clip(y - line[None, :], 0, 1)[..., None] * (
            keep[..., None] if keep is not True else 1)
        below = np.clip((y - line[None, :]) / (H * .16), 0, 1)[..., None]
        haze = tint + horizon * .16 * below * (1 - near_ness)
        img = img * (1 - soft) + haze * soft
    img *= (1 - .30 * np.clip(np.hypot((x / W - .5) * 1.1, y / H - .5) - .3,
                              0, 1))[..., None]
    img += rng.normal(0, .006, (H, W, 1))  # dither: no banding on a TV
    return Image.fromarray((np.clip(img, 0, 1) * 255).astype("uint8"))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, scene in SCENES.items():
        paint(*scene).save(OUT / f"{name}.jpg", quality=84, optimize=True,
                           progressive=False)
        print(name)
