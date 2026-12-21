# PlumeTV Sync — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/plumetv-sync.json`](../../catalog/apps/plumetv-sync.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Merge demo: two TVs edit settings, newest value wins per key.
- **Roadmap (installed package)**: LAN peer discovery (mDNS) + shared-folder transport, pairing code between TVs, encrypted payload, conflict log screen.
