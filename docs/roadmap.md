# PlumeTV roadmap

## Done

- [x] Remote/keyboard navigable TV interface (home rows, Live TV,
      search, store, settings, profiles)
- [x] Multilingual interface: 25 full languages + 4 partial community locales, 158 keys, RTL, picker
- [x] Virtual keyboard in all 25 languages (layouts, long-press
  accents, emoji, language switching, dictation key, phone typing)
- [x] Gamepad/keyboard/mouse navigation (Xbox, PlayStation, Nintendo,
  8BitDo, arcade/hitbox, generic HID), Controllers settings with
  pairing guide, button/vibration test, deadzone, A/B layout preset;
  input packages, udev rules, SDL gamecontrollerdb in the image
  (see docs/input.md)
- [x] Live TV logic: M3U/XMLTV parsing, EPG now/next, favorites,
      catch-up URLs, recording scheduling
- [x] Profiles, PIN, parental control (kids profile, allow-list)
- [x] Global search, continue watching, recents
- [x] Launcher personalization: themes, wallpaper gallery, tile
      size, configurable rows, free app reorder + pinning
- [x] Extended settings: display (resolutions, Hz, frame-rate
      matching), sound with 5-band equalizer, network, accessibility,
      system (ambient, night mode, sleep timer, backup export)
- [x] Phone remote server with key allow-list
- [x] App catalog: schema, 263 manifests in 11 categories, license +
      official source + size + countries/languages per app, validation
      (web apps blocked on the light profile, Pi Zero size budget,
      Widevine note required on proprietary video web apps), generated
      index loaded by the store with category + country filters,
      "Popular in your country" recommendations, no geo-blocking
- [x] Downloadable-app prototypes: karaoke, family games, whiteboard,
      home cameras, photo frame (outside the shell)
- [x] pi-gen image build skeleton (light/full profiles)
- [x] CI: catalog + i18n validation, tests, syntax, image builds
- [x] Honest limits documentation (Widevine, Pi Zero, VRR)

## Next steps

1. **Real-hardware validation** — Pi Zero first (project requirement),
   then Pi 3, 4, 5: boot, smoothness, hardware decoding, HDMI-CEC,
   real EDID mode lists and frame-rate switching. Everything below
   is implemented and unit-tested, but none of it is proven on a
   real Pi yet.
2. ~~Native IPTV player~~ — done in code: `system/player.py`
   (mpv hardware decode per model, IPC zapping, ffmpeg stream-copy
   recording). Hardware decode/zapping latency to validate (1).
3. ~~Lightweight Jellyfin/Plex clients~~ — done in code:
   `system/player.py` (auth, resume/on-deck, direct play,
   transcode profile for Pi Zero/3). Real servers to validate (1).
4. ~~Complete first-boot wizard~~ — done: language, country, Wi-Fi,
   timezone, profile, popular apps, guided tour (docs/first-boot.md).
   Wi-Fi association backend on the image remains (1).
5. ~~Working store~~ — done in code: `system/store.py` (web tile +
   isolated profile, bundled native apps, apt installs, recorded
   permissions, cache size/clear, uninstall). Permission isolation
   enforcement (sandboxing) remains.
6. ~~Cast receivers~~ — DLNA (gmediarender) + AirPlay audio
   (shairport-sync) as systemd units on every model, AirPlay video
   (UxPlay) attempted on the full profile, Miracast command builder
   Pi 3+. Sender compatibility to validate (1); official Google
   Cast stays impossible (experimental app only, no DRM).
7. ~~Bluetooth pairing backend~~ — BlueZ in the image, pairing
   command builders + device parsing in `system/extras.py`, guided
   UI. xpadneo/xone DKMS post-install (full), press-to-bind screen
   and pad matrix validation remain (1).
8. ~~Wallpaper online search~~ — Openverse search + capped cache
   in the shell (50 MB budget, oldest evicted).
9. ~~OTA updates + repair mode~~ — done in code: GitHub Releases
   channel (stable/prerelease), mandatory checksum, signature when
   a pubkey is installed, backup + atomic swap + rollback, boot
   health with automatic restore, daily timer, Settings screen
   (docs/ota.md). Remaining: signing-key ceremony, release
   workflow bundle upload (web UI), A/B partitions, extras daemon
   wiring (offline/sync/voice/NAS/notifications logic is tested in
   `system/extras.py`; transports need hardware).
10. ~~Settings import, VPN, voice search~~ — import in Settings,
    WireGuard/OpenVPN config validation + commands and packages in
    the image, voice-search transcript mapping (local stack).
11. **More languages** — 25 full + 4 partial community locales
    (ms/ro/hu/no, English fallback per key); community completion
    and per-app localization remain.
12. **Optional Android layer (Waydroid, Pi 4/5 only)** — catalog
    entry added (heavy, Widevine L3 SD, never Pi Zero/3); real
    Waydroid integration/validation remains (1). No specific APK
    (e.g. "Media Hub") is promised until identified.
13. **First public release** — signed images + OTA bundle, release
    notes, compatibility matrix verified on every model. Blocked
    on (1) and the signing key.

## Out of scope (by design)

- Netflix/Prime Video in HD/4K: impossible without Widevine L1.
- Netflix/Prime/Crunchyroll on Pi Zero: no browser, no Widevine.
- VRR until the vc4 driver and HDMI hardware allow it (display.md).
- Android / Play Store: PlumeTV is Linux, not an Android TV port.
- A StrataOS status companion app.
- DRM circumvention: never.
