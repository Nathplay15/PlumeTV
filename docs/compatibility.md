# Compatibility matrix

This page states what works, what half-works, and what will not work —
by Raspberry Pi model and by service. It is authoritative: if the README
or the store promise anything else, that is a bug to report.

## Hardware

| Model | Profile | RAM | Hardware decoding | Network |
|---|---|---|---|---|
| Pi Zero / Zero W | Light | 512 MB | H.264 1080p | Wi-Fi (W) / USB adapter |
| Pi Zero 2 W | Light | 512 MB | H.264 1080p | Wi-Fi |
| Pi 3 B / B+ | Light | 1 GB | H.264 1080p | Wi-Fi + Ethernet |
| Pi 4 | Full | 2–8 GB | H.264 + H.265 4K | Wi-Fi + Gigabit Ethernet |
| Pi 5 | Full | 4–16 GB | H.265 4K (no hardware H.264) | Wi-Fi + Gigabit Ethernet |

Notes:

- The Pi 5 has no hardware H.264 decoder; it decodes in software, which
  is fine for 1080p given its CPU power.
- On Pi Zero, anything needing a full browser (Chromium) is out of
  reach: 512 MB of RAM is not enough.

## Services

| Service | Pi Zero / 3 (light) | Pi 4 / 5 (full) | Notes |
|---|---|---|---|
| IPTV (M3U + EPG) | ✅ | ✅ | Native app, hardware decoding |
| Jellyfin | ✅ | ✅ | Direct-play H.264 or server transcoding on Pi Zero |
| Plex | ✅ | ✅ | Same as Jellyfin |
| YouTube | ✅ lite player | ✅ | No browser on the light profile |
| Radio / podcasts / weather | ✅ | ✅ | Lightweight native apps |
| Crunchyroll | ❌ | ✅ web | DRM + browser: impossible on Pi Zero |
| Bilibili | ❌ | ✅ web | Full-screen web app, Pi 4/5 |
| Netflix | ❌ | ⚠️ SD only | Widevine level 3, no certification |
| Prime Video | ❌ | ⚠️ SD only | Same as Netflix |

## Why Netflix/Prime will never be HD here

Those platforms reserve HD/4K for certified devices with Widevine
level 1 (hardware DRM). A Raspberry Pi, whatever system it runs, stays
at level 3: standard definition at best, and only where a full browser
can run (Pi 4/5). PlumeTV will not circumvent those protections.

## Validation status

| Component | Tested locally | Tested on a real Pi |
|---|---|---|
| TV interface (navigation, i18n) | ✅ | ❌ not yet |
| Catalog + manifests | ✅ automated validation | — |
| Build scripts | ✅ syntax + shellcheck in CI | ❌ image not flashed |
| Hardware decoding, HDMI-CEC | — | ❌ not yet |
