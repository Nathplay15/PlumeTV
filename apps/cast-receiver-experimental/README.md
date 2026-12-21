# Cast Receiver (experimental) — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/cast-receiver-experimental.json`](../../catalog/apps/cast-receiver-experimental.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: pi3, pi4, pi5.
- **Prototype in this folder**: Status screen with the honest limits up front, receiver name, sender hints.
- **Roadmap (installed package)**: Evaluate shanocast/Chromecast-receiver forks per release, mDNS _googlecast advertisement, media pipeline into mpv; keep the experimental label until sender compatibility is measured on hardware.
