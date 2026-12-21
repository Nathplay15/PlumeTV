# PlumeTV roadmap

## Done

- [x] Remote/keyboard navigable TV interface (home rows, Live TV,
      search, store, settings, profiles)
- [x] Multilingual interface: 25 languages, 147 keys, RTL, picker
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
- [x] App catalog: schema, 262 manifests in 11 categories, license +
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
   real EDID mode lists and frame-rate switching.
2. **Native IPTV player** — hardware-decoded playback, zapping,
   recording backend (ffmpeg capture to USB/NAS).
3. **Lightweight Jellyfin/Plex clients** — direct-play H.264, resume.
4. **Complete first-boot wizard** — language, Wi-Fi, timezone, profile.
5. **Working store** — real installs, permission isolation, signing,
   per-app cache/permissions screens.
6. **Cast receivers** — DLNA both profiles, AirPlay (UxPlay full
   only), Miracast sink (Pi 3+); experimental unofficial Google
   Cast-style receiver measured per sender app (never an official
   Chromecast, no DRM).
7. **Bluetooth pairing backend** — BlueZ scan/agent behind the
   guided UI; xpadneo/xone DKMS on the full profile; press-to-bind
   remapping screen. Hardware validation of the pad matrix.
8. **Wallpaper online search** — Openverse/Wikimedia, capped cache.
9. **OTA updates + repair mode** — signed, A/B rollback with
   boot-health checks and automatic return to the previous slot,
   system and apps. Extras backends: offline-download transfers,
   sync transport, voice stack (openWakeWord/whisper/Vosk/Piper),
   NAS discovery (Avahi), phone-notification companion.
10. **Settings import**, VPN client backends, voice search.
11. **More languages** — community translations, per-app localization.
12. **Optional Android layer (Waydroid, Pi 4/5 only)** — heavy system
    add-on for Android-only APKs; never on Pi Zero/3, Widevine L3 SD.
    No specific APK (e.g. "Media Hub") is promised until identified.
13. **First public release** — signed images, release notes,
    compatibility matrix verified on every model.

## Out of scope (by design)

- Netflix/Prime Video in HD/4K: impossible without Widevine L1.
- Netflix/Prime/Crunchyroll on Pi Zero: no browser, no Widevine.
- VRR until the vc4 driver and HDMI hardware allow it (display.md).
- Android / Play Store: PlumeTV is Linux, not an Android TV port.
- A StrataOS status companion app.
- DRM circumvention: never.
