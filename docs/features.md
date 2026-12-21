# PlumeTV features — implemented vs roadmap

Goal: everything Android TV offers, adapted to a Pi Zero-first Linux
system, with honest limits. "Implemented" means working in the shell
prototype today and covered by tests where logic is involved; the
image backends behind some settings are listed separately.

## Implemented in the shell (tested logic in `shell/lib.js`)

- **Live TV / EPG**: M3U playlist parsing (groups, logos, catch-up
  attributes), XMLTV guide parsing, now/next with progress, favorites
  (F key), recent channels, catch-up/replay URL building, recording
  scheduling (R key, stored list).
- **Profiles & parental control**: multiple profiles, kids profile
  (web apps hidden, optional app allow-list, max rating), PIN pad with
  hashed PIN, profile switcher in the header.
- **Global search**: one search across IPTV channels, Jellyfin/Plex
  library items and apps, accent-insensitive, with the virtual
  keyboard below.
- **Virtual keyboard**: remote/gamepad-first text entry for search,
  Wi-Fi, PINs and web apps in **all 25 interface languages** —
  AZERTY/QWERTZ, Cyrillic, Arabic/Hebrew RTL, Greek, Devanagari,
  Thai, kana, hangul jamo, pinyin with candidates — long-press
  accents, symbols, emoji, fast language switching, microphone
  dictation key (local whisper.cpp/Vosk, never cloud) and typing
  from the phone remote. Layouts/logic unit-tested; full CJK IME
  dictionaries are downloadable data packs (roadmap). See
  [input.md](input.md).
- **Continue watching / resume**, recent apps, favorites row.
- **Ambient mode / screensaver**: idle clock + date, configurable
  delay, night mode (auto/on/off, dimmed warm filter), sleep timer.
- **Settings, Android TV-style**: display, sound, network,
  accessibility, system, language — all persisted, remote-adjustable
  with Left/Right. See [settings.md](settings.md).
- **Equalizer**: 5 bands (60 Hz–14 kHz), presets (flat, movie, music,
  voice, night, bass), per-band gain −12…+12 dB, backend config
  generated for PipeWire (full) / ALSA + mpv (light).
- **Launcher personalization**: themes, wallpaper gallery, tile size,
  clock/weather toggles, configurable home rows, app pinning and
  **free reordering** (Fire TV-style). See
  [personalization.md](personalization.md).
- **Display**: resolution and refresh-rate (Hz) selection from the
  detected HDMI mode list, frame-rate matching, HDR toggle, overscan,
  HDMI-CEC wake/sleep/volume toggles. See [display.md](display.md).
- **Gamepads, keyboard, mouse**: full shell navigation with Xbox
  (360 wired/dongle, One/Series USB/Bluetooth), DualShock 4,
  DualSense, Nintendo Pro Controller/Joy-Con, 8BitDo, arcade
  sticks/hitboxes and generic HID pads — D-pad/stick, A confirm,
  B back, X context, Y search, bumpers switch sections, triggers
  page — plus type-to-search keyboard and optional mouse pointer.
  Settings → Controllers & devices: detected list, pairing guide,
  button test, vibration test, deadzone, A/B layout preset. Pure
  mapping/identification logic in `lib.js`, unit-tested. See
  [input.md](input.md).
- **Phone remote**: `tools/remote_server.py`, a stdlib-only local web
  server with a strict key allow-list; the shell polls queued keys.
- **Backup**: settings/profiles/favorites export as JSON (PIN hashes
  excluded). Import is roadmap.
- **First-boot wizard**: language first, then settings; full guided
  Wi-Fi/timezone/profile flow is roadmap.
- **Proprietary web apps runtime**: one shared kiosk web engine
  (Chromium, WPE WebKit under evaluation) for every service — never
  one Electron per app — with a separate browser profile per
  service and injected remote mapping (D-pad focus, OK, Back,
  play/pause/seek). Kodi + InputStream Adaptive/Widevine CDM is the
  lighter native alternative where a maintained add-on exists;
  those add-ons are unofficial and fragile, SD only, and there is
  no official open-source Netflix app. See
  [store.md](store.md#lightweight-runtime-for-proprietary-web-apps).
- **Catalog**: **261 apps** in 11 categories (media, music, games,
  web, utilities, home, photos, reading, communication, education,
  system), filterable by category (C key) and country (G key) in the
  store, each with license, official source, permissions, estimated
  size, countries and languages. 185 are proprietary streaming/music
  web apps (Pi 4/5 only, Widevine L3 = SD stated per manifest) from
  151 countries; "Popular in your country" recommends local apps
  first, "All countries" always lists everything — PlumeTV never
  geo-blocks downloads, services may geo-restrict their own
  playback by IP/account (documented, never circumvented). PlumeTV's
  own apps (IPTV, Jellyfin/Plex clients, YouTube lite, radio, music,
  USB files, photos, weather, Retro, karaoke, family games,
  whiteboard, home cameras, photo frame) sit next to well-known
  open-source projects integrated as Debian/web packages (Kodi, mpv,
  VLC, RetroArch, Moonlight, Chiaki, Navidrome, Home Assistant
  dashboard, Firefox/Chromium, Syncthing, AdGuard Home, Pi-hole,
  Immich, Kavita…). The validator rejects web apps on the light
  profile and oversized Pi Zero native apps. Lean-launcher principle:
  optional features are downloadable apps, never launcher bloat —
  see [downloadable-apps.md](downloadable-apps.md).

## Roadmap (needs hardware or a real backend — technical plan)

- **Recording backend**: capture the selected stream with ffmpeg to
  USB/NAS storage, EPG-driven timers, disk-space guard. Scheduling UI
  and storage format already exist.
- **Cast receivers**: DLNA renderer (gmediarender/upmpdcli) on both
  profiles; AirPlay via shairport-sync (audio) and UxPlay (video,
  full profile only — too heavy for Pi Zero); Miracast sink as the
  Screen Mirror app (Pi 3+). **Google Cast**: an official Chromecast
  receiver is impossible (proprietary protocol, Google certification
  and device keys), so the catalog carries an explicitly
  *experimental* unofficial receiver app (shanocast-style, Pi 3/4/5)
  with variable sender compatibility and no DRM playback — never
  promised as a real Chromecast. DLNA/AirPlay/Miracast are the solid
  paths. Toggle exists.
- **Downloadable extras** (prototypes + tested logic, backends
  roadmap): offline Jellyfin downloads with quota eviction,
  multi-PlumeTV sync (last-writer-wins, LAN/NAS, no cloud), local
  voice assistant (openWakeWord + whisper.cpp/Vosk + deterministic
  intents + Piper; Pi Zero push-to-talk only — see
  [voice-assistant.md](voice-assistant.md)), SMB/NFS NAS discovery,
  auto-erasing guest mode, phone notifications with DND, kitchen
  timers/reminders, Miracast screen mirror, experimental cast
  receiver, repair mode with OTA A/B rollback decision logic. See
  [downloadable-apps.md](downloadable-apps.md).
- **Bluetooth pairing backend**: BlueZ scan/agent wiring behind the
  guided pairing UI (headphones/gamepads/keyboards/mice); audio
  routing through PipeWire (full) / ALSA (light). Toggle and UI
  exist. xpadneo/xone DKMS drivers on the full profile are a
  documented post-install step (see [input.md](input.md)).
- **OTA updates**: signed image/app updates with A/B rollback
  (RAUC-style), update channel setting. Menu entry exists.
- **VPN/proxy backends**: WireGuard/OpenVPN client config import,
  per-app or system-wide; DNS choice already in settings.
- **Wallpaper online search**: Openverse/Wikimedia Commons API search
  with a size-capped local cache (see personalization.md).
- **Voice remote / assistant**: push-to-talk search first; no
  always-listening on Pi Zero.
- **Android apps (optional, Pi 4/5 only)**: an Android APK does not
  run natively on Linux/Pi, so Android-only apps (for example a
  "Media Hub" APK — exact app still to be identified, nothing is
  promised) are **not** catalog entries. The honest optional path is
  **Waydroid** as a heavy system add-on on Pi 4/5 only: too heavy for
  Pi Zero/3, Widevine L3 (SD) for DRM video, some apps refuse to run
  without Google certification. Roadmap, not a catalog app.
- **Real app installs** from the catalog with permission isolation
  and signed packages; per-app cache/permissions screens.
- **Import** of settings backup, multi-room sync of profiles.

## Explicitly not planned

- A StrataOS status companion app (decided against).
- Netflix/Prime Video/Crunchyroll on Pi Zero, HD/4K DRM streaming
  anywhere: Widevine limits, see [compatibility.md](compatibility.md).
- DRM circumvention of any kind.
