# Whiteboard — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/whiteboard.json`](../../catalog/apps/whiteboard.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Drawing canvas on the TV (`index.html`, mouse/touch, C clears).
- **Roadmap (installed package)**: Phone/tablet pen via a local web page (same stdlib server pattern as the phone remote), stroke sync over LAN only, colors/eraser, save snapshot to USB/NAS. No cloud, no account.
