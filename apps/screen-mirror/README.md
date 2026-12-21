# Screen Mirror (Miracast) — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/screen-mirror.json`](../../catalog/apps/screen-mirror.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: pi3, pi4, pi5.
- **Prototype in this folder**: Status screen: receiver name, connection steps, honest latency note.
- **Roadmap (installed package)**: Miracast sink backend (wpa_supplicant P2P + RTSP + hardware decode), PIN pairing, per-device allow-list.
