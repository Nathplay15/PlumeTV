# PlumeTV architecture

## Principle

One project, two image profiles, one shared interface:

```
┌─────────────────────────────────────────────────┐
│  TV interface (shell/)                          │
│  Tiles, store, settings, Wi-Fi wizard, i18n     │
│  Navigation: D-pad + OK + back                  │
├─────────────────────────────────────────────────┤
│  App catalog (catalog/)                         │
│  JSON manifests, filtered by Pi model           │
├─────────────────────────────────────────────────┤
│  Players                                        │
│  mpv / Kodi (hardware decoding), kiosk browser  │
│  (full profile only)                            │
├─────────────────────────────────────────────────┤
│  Slimmed Debian base (pi-gen) + Wayland         │
│  Boots straight into the interface, HDMI-CEC    │
└─────────────────────────────────────────────────┘
```

## Profiles

### Light profile — Pi Zero, Pi Zero 2 W, Pi 3

- 512 MB to 1 GB RAM: **no browser**, simple native interface.
- Video playback via mpv/Kodi with hardware H.264 1080p decoding.
- Native apps only (IPTV, Jellyfin/Plex, lite YouTube, radio…).
- Goal: boot fast and stay smooth on a single core (Pi Zero).

### Full profile — Pi 4, Pi 5

- Rich interface, packaged web apps full screen (Crunchyroll,
  Bilibili…) via a kiosk-mode browser.
- Hardware H.265 4K decoding.
- Netflix/Prime Video possible in standard definition (Widevine L3).

## System base

- **Slimmed Debian 13 (trixie)** built with [pi-gen](https://github.com/RPi-Distro/pi-gen),
  the official Raspberry Pi OS tool. The 32-bit trixie base still
  supports every model, including the original Pi Zero.
- **Wayland** (lightweight compositor such as cage/labwc): the interface
  starts directly, no desktop, no visible window manager.
- **systemd**: interface service with automatic restart, first-boot
  service (language, Wi-Fi/Ethernet, timezone wizard).
- **HDMI-CEC**: the TV remote drives the interface (arrows, OK, back);
  keyboards and USB/Bluetooth remotes work too.
- **Multilingual**: 25 interface languages from day one, RTL included
  (see [i18n.md](i18n.md)).
- **OTA updates**: planned (see roadmap), not yet implemented.

## Lean launcher, downloadable apps

**The built-in launcher stays minimal; optional features are small
apps installed from the catalog and uninstallable.** Karaoke, family
games, whiteboard, home cameras, photo frame and the dozens of
open-source apps in the catalog must never grow the core image that
boots on a Pi Zero.

Size budget:

- Shell code (`shell/app.js` + `lib.js` + CSS + HTML): **~51 KiB
  today, hard budget 250 KiB** (translations and fonts excluded).
  The catalog itself is data (`catalog/index.json`, generated from
  manifests), loaded at runtime — adding apps adds zero launcher code.
- Every manifest declares `size_kb`; the validator rejects a native
  app targeting Pi Zero over **10 MiB** installed. Heavy payloads
  (emulator cores, game packs, media) ship as separate optional
  downloads.
- If a feature is optional for some households, it is a catalog app,
  not a launcher feature. See [downloadable-apps.md](downloadable-apps.md).

## Store

The catalog is a Git repository of JSON manifests (see
[store.md](store.md)). The store reads the catalog, filters by model,
and installs by app type: native, packaged web, or Debian package.
Permissions are declared in the manifest and enforced via systemd
isolation (network, files) where relevant.

## Not done yet

- Real-hardware validation (no Pi has booted PlumeTV yet).
- Complete native IPTV player (manifest and interface exist, player next).
- OTA, effective catalog package signing.
