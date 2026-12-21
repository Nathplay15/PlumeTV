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

- **Slimmed Debian** built with [pi-gen](https://github.com/RPi-Distro/pi-gen),
  the official Raspberry Pi OS tool.
- **Wayland** (lightweight compositor such as cage/labwc): the interface
  starts directly, no desktop, no visible window manager.
- **systemd**: interface service with automatic restart, first-boot
  service (language, Wi-Fi/Ethernet, timezone wizard).
- **HDMI-CEC**: the TV remote drives the interface (arrows, OK, back);
  keyboards and USB/Bluetooth remotes work too.
- **Multilingual**: 25 interface languages from day one, RTL included
  (see [i18n.md](i18n.md)).
- **OTA updates**: planned (see roadmap), not yet implemented.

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
