# Phone Notifications — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/phone-notifications.json`](../../catalog/apps/phone-notifications.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Toast demo: corner notification, DND rules, urgent bypass.
- **Roadmap (installed package)**: Android companion (notification listener) + BLE/LAN transport, per-app filters, reply-from-TV for messages.
