# Guest Mode — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/guest-mode.json`](../../catalog/apps/guest-mode.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Session demo: countdown to auto-erase, guest history stays in-session.
- **Roadmap (installed package)**: Shell integration: guest entry on the profile screen, per-app data isolation, optional PIN to exit early.
