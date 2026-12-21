# PlumeTV 🪶📺

**A lightweight Linux TV system, Android TV-style, for Raspberry Pi — from Pi Zero to Pi 5.**

PlumeTV turns a Raspberry Pi plugged into a TV into a simple TV box:
boots straight into a full-screen interface driven by the remote
(HDMI-CEC or keyboard), first-boot setup wizard for Wi-Fi, a built-in
app store, and hardware-decoded video playback. The interface speaks
**25 languages** out of the box, including RTL (Arabic, Hebrew) and CJK.

The name says it: **light as a feather** (*plume* in French). The Pi Zero
is not an afterthought — it is the founding requirement: if it runs on a
Pi Zero (512 MB RAM), it runs anywhere.

> ⚠️ **Project status: prototype under construction.** The interface, app
> catalog and image build chain are in place and tested locally. SD images
> have **not yet been validated on real hardware** (Pi Zero, 3, 4, 5).
> Do not flash PlumeTV onto your main box's SD card yet.

## Two profiles, one project

| | **Light profile** | **Full profile** |
|---|---|---|
| Models | Pi Zero, Pi Zero 2 W, Pi 3 | Pi 4, Pi 5 |
| Interface | Native, ultra-light, no browser | Rich, full-screen web apps |
| IPTV (M3U + EPG guide) | ✅ | ✅ |
| Jellyfin / Plex | ✅ direct play or server transcoding | ✅ |
| YouTube | ✅ lite player | ✅ |
| Crunchyroll / Bilibili (web) | ❌ | ✅ |
| Netflix / Prime Video | ❌ | ⚠️ standard definition only |

## What PlumeTV will never do (and why)

Honest up front, rather than discovered after installing:

- **Netflix, Prime Video and Crunchyroll will not work on Pi Zero.**
  Those services require a full browser with Widevine DRM; Chromium alone
  exceeds a Pi Zero's memory (512 MB). This is a platform lock, not a
  technical choice.
- **On Pi 4/5, Netflix and Prime Video stay in standard definition**
  (Widevine level 3, no Google certification). For HD/4K on those
  services, use the TV's own app or a certified box.
- The Pi Zero hardware-decodes **H.264 1080p**, not H.265/HEVC.
  For Jellyfin/Plex, the server must send H.264 or transcode.

The full matrix, model by model and service by service, is in
[docs/compatibility.md](docs/compatibility.md).

## Features (Android TV-style, Pi Zero-first)

- **Live TV with EPG guide**: M3U + XMLTV, now/next, favorites,
  catch-up/replay, recording scheduling.
- **Profiles & parental control**: kids profile, PIN, app allow-list.
- **Global search** across channels, Jellyfin/Plex and apps, with an
  on-screen keyboard; continue watching and recents on the home rows.
- **Personalization**: themes, wallpaper gallery, tile size,
  clock/weather, configurable rows, **free app reordering and pinning**
  (Fire TV-style).
- **Display**: all EDID resolutions, refresh-rate (Hz) selection,
  automatic frame-rate matching (24/25/50/60), HDR, overscan,
  HDMI-CEC; VRR status documented honestly in
  [docs/display.md](docs/display.md).
- **Sound**: output selection, passthrough, audio delay and a
  **5-band equalizer** with presets (PipeWire / ALSA backends).
- **System**: ambient/screensaver mode, night mode, sleep timer,
  phone remote (local web page), cast receiver toggle, settings
  backup, accessibility (subtitles, zoom, contrast).
- **Catalog**: **251 apps** — PlumeTV's own (IPTV, Jellyfin/Plex,
  YouTube lite, karaoke, family games, whiteboard, home cameras,
  photo frame, retro gaming…), well-known open-source projects
  (Kodi, mpv, VLC, RetroArch, Moonlight, Chiaki, Navidrome, Home
  Assistant, Firefox, Syncthing, AdGuard Home, Immich, Kavita…) and
  **185 proprietary streaming/music services as web apps** (Pi 4/5
  only, Widevine L3 = SD stated per app) from **151 countries**:
  France TV/TF1+/M6+/Arte/Canal+/Molotov/ADN, BBC iPlayer, ZDF/ARD,
  RTVE, RaiPlay, SVT/NRK/Yle/DR, Abema/TVer/U-NEXT, Wavve/TVING,
  iQIYI/Youku/Tencent, JioHotstar/SonyLIV/ZEE5, Globoplay, Crave,
  ABC iview/Stan, Netflix/Disney+/Max/Spotify and many more. The
  store recommends "Popular in your country" but **never geo-blocks
  downloads** — every app is downloadable from every country (some
  services geo-restrict their own playback). Optional features are
  downloadable apps; the launcher stays lean.

Full matrix of what works today vs what is roadmap (cast, Bluetooth,
OTA, recording backend): [docs/features.md](docs/features.md).

## App store

PlumeTV ships its own store, fed by a **Git catalog**
(the [`catalog/`](catalog/) folder in this repository):

- every app is described by a **JSON manifest**: name, icon, description,
  compatible Pi models, install method, declared permissions;
- three app types: **lightweight native** (Pi Zero included),
  **packaged web** (Pi 4/5), **Debian packages**;
- the store filters automatically by your Pi model;
- the community proposes new apps via pull request, reviewed before
  publishing. See [docs/store.md](docs/store.md) and
  [CONTRIBUTING.md](CONTRIBUTING.md).

## Languages

The interface is multilingual from day one: translation files in
[`shell/i18n/`](shell/i18n/), language choice at first boot and in
Settings, RTL support for Arabic/Hebrew, and Noto fonts covering
non-Latin scripts including CJK. Currently 25 languages: English,
French, Spanish, German, Italian, Portuguese, Dutch, Polish, Russian,
Ukrainian, Turkish, Arabic, Simplified Chinese, Japanese, Korean,
Hindi, Swedish, Danish, Finnish, Czech, Greek, Hebrew, Indonesian,
Vietnamese and Thai. Adding a language is one JSON file — see
[docs/i18n.md](docs/i18n.md).

## Repository layout

```
plumetv/
├── shell/          TV interface (remote/keyboard navigable prototype + i18n)
├── catalog/        App catalog (JSON manifests + schema)
├── image/          SD image build (pi-gen, light/full profiles)
├── systemd/        System services (interface, first boot)
├── tools/          Catalog validation and dev tools
├── scripts/        Check and dev-install scripts
├── docs/           Architecture, compatibility, store, i18n, install
└── .github/        CI: checks + image builds per profile
```

## Try the interface prototype

No heavy install: a static HTTP server is enough.

```bash
cd shell
python3 -m http.server 8080
# Open http://localhost:8080            (Pi Zero profile, English)
#      http://localhost:8080/?model=pi5&lang=fr
```

Navigation: **arrow keys** to move, **Enter** to open, **Esc** to go
back — exactly the remote-control model (D-pad + OK + back).

## Build an SD image

See [docs/installation.md](docs/installation.md). In short: images are
built with [pi-gen](https://github.com/RPi-Distro/pi-gen) (slimmed
Debian base), one profile per model family, and GitHub Actions CI
produces images on every release.

## Roadmap

See [docs/roadmap.md](docs/roadmap.md). Next steps: real-hardware
validation (Pi Zero first), native IPTV player, complete first-boot
wizard, OTA updates.

## License

MIT — see [LICENSE](LICENSE).
