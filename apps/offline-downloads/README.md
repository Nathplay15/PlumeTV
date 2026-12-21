# Offline Downloads — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/offline-downloads.json`](../../catalog/apps/offline-downloads.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Download queue demo: add, start, finish, quota eviction of watched items.
- **Roadmap (installed package)**: Jellyfin/Plex API client with resumable transfers, transcode-on-download option, storage picker (SD/USB/NAS), expiry rules per profile.
