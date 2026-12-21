# Changelog

## Unreleased

- Android TV-style feature expansion: Live TV EPG (M3U/XMLTV parsing,
  favorites, catch-up, recording scheduling), profiles with PIN and
  parental control, global search, continue watching, ambient mode,
  night mode, sleep timer.
- Launcher personalization: themes, built-in wallpaper gallery, tile
  size, configurable home rows, free app reordering and pinning.
- Extended settings: display (all resolutions, Hz selection,
  frame-rate matching, honest VRR status), sound with 5-band
  equalizer and presets, network/VPN/proxy, accessibility, system.
- Phone remote server (stdlib-only, key allow-list) with tests.
- Catalog grows to 12 apps (music & podcasts, USB files, photos,
  Retro gaming on all models with per-Pi emulator cores); new bluetooth/cast/recording permissions.
- Interface strings extended to 94 keys in all 25 languages.
- New docs: features, settings, personalization, display.

- Remote/keyboard navigable TV interface prototype
  (home, model-filtered store, settings, language picker).
- Multilingual interface: 25 languages with RTL support
  (Arabic, Hebrew) and CJK coverage, validated in CI.
- App catalog: manifest schema, 8 example apps
  (IPTV, Jellyfin, Plex, YouTube lite, radio, weather,
  Crunchyroll web, Bilibili web), automated validator with tests.
- pi-gen image build skeleton: light (Pi Zero/Pi 3) and full
  (Pi 4/5) profiles, PlumeTV stage, systemd services, Noto fonts.
- GitHub Actions CI: checks + image builds.
- Documentation: architecture, honest compatibility matrix
  (Widevine limits), store, i18n, installation, roadmap.
