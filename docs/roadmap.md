# PlumeTV roadmap

## Done

- [x] Remote/keyboard navigable TV interface prototype
- [x] Multilingual interface: 25 languages, RTL, language picker
- [x] App catalog: schema, example manifests, validation
- [x] pi-gen image build skeleton (light/full profiles)
- [x] CI: catalog validation, syntax checks, image builds
- [x] Honest limits documentation (Widevine, Pi Zero)

## Next steps

1. **Real-hardware validation** — Pi Zero first (project requirement),
   then Pi 3, 4, 5: boot, smoothness, hardware decoding, HDMI-CEC.
2. **Native IPTV player** — M3U playlists, EPG guide, remote zapping.
3. **Lightweight Jellyfin/Plex clients** — direct-play H.264, resume.
4. **Complete first-boot wizard** — language, Wi-Fi, timezone.
5. **Working store** — real installs from the catalog, permission
   isolation, package signing.
6. **More languages** — community translations, per-app localization.
7. **OTA updates** — system and apps, with rollback.
8. **First public release** — signed images, release notes,
   compatibility matrix verified on every model.

## Out of scope (by design)

- Netflix/Prime Video in HD/4K: impossible without Widevine L1 certification.
- Android / Play Store: PlumeTV is a Linux system, not an Android TV port.
- DRM circumvention: never.
