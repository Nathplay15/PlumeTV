# Downloadable apps — optional features stay out of the launcher

PlumeTV's rule: **the built-in launcher stays lean; optional features
are small apps you install from the catalog and can uninstall.**
Karaoke night, family quiz, whiteboard, home cameras and photo frame
are exactly that kind of feature — delightful for some households,
dead weight for others, and none of them belongs in the core image
that has to boot fast on a Pi Zero.

## The five apps

| App | Models | Permissions | Est. size | Prototype today | Roadmap |
|---|---|---|---|---|---|
| [Karaoke](../apps/karaoke/README.md) | Zero 2, Pi 3/4/5 | files, bluetooth, microphone | 700 KiB | Timed-lyrics screen | mpv playback + .lrc library, BT/USB mic mixing, effects |
| [Family Games](../apps/family-games/README.md) | all, Pi Zero included | none | 350 KiB | Playable remote quiz | Game/question packs as data downloads, phone buzzer |
| [Whiteboard](../apps/whiteboard/README.md) | all | network | 300 KiB | TV drawing canvas | Phone-as-pen over LAN, snapshot save |
| [Home Cameras](../apps/home-cameras/README.md) | all (1 stream on Zero, grid on Pi 4/5) | network | 500 KiB | Camera grid layout | RTSP/ONVIF config, hardware-decoded tiles |
| [Photo Frame](../apps/photo-frame/README.md) | all | files, network | 300 KiB | Slideshow + clock | NAS/SMB/USB sources, schedule, weather |

Prototypes live in [`apps/`](../apps/) — one tiny self-contained page
per app (about 1 KiB each), remote-navigable, deliberately **outside**
`shell/` so the launcher does not grow by a single byte when an app is
added to the catalog. The installed packages will be native
(`plumetv-package`) builds of the same screens plus their backends.

Honest model notes:

- **Karaoke excludes the original Pi Zero**: lyrics + playback would
  fit, but Bluetooth microphone capture and low-latency mixing on a
  single-core 512 MB board would stutter. Zero 2 and up are quad-core.
- **Home Cameras on Pi Zero is one stream**: the hardware decoder is
  the limit, not the app. Pi 4/5 get the multi-camera grid.
- No content is bundled: no songs, no ROMs, no camera credentials —
  users bring their own, stored locally.

The same rule scales to the whole catalog: **251 apps** today
(PlumeTV's own plus integrated open-source projects such as Kodi,
RetroArch, Moonlight, Chiaki, Navidrome, Home Assistant, Firefox,
Syncthing, AdGuard Home, Immich and Kavita), each a manifest with
license, official source and size — the launcher code does not grow
when the catalog does. Android APKs are excluded on purpose: they do
not run natively on Linux/Pi (Waydroid on Pi 4/5 is an optional
roadmap add-on, see [features.md](features.md)).

## Size budget (enforced)

Every catalog manifest now declares `size_kb` (estimated installed
size). The validator (`tools/validate_catalog.py`, run in CI) rejects
a native app targeting Pi Zero over **10 MiB**; heavier payloads
(emulator cores, game packs, media) must ship as separate optional
downloads. The store shows the size before installation, like the
permissions. See [store.md](store.md) and the lean-launcher principle
in [architecture.md](architecture.md).
