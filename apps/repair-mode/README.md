# Repair Mode & OTA Rollback — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/repair-mode.json`](../../catalog/apps/repair-mode.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Boot-health demo: healthy keeps the slot, repeated failures roll back.
- **Roadmap (installed package)**: A/B partitions with bootloader fallback (RAUC-style), signed OTA bundles, health checks (shell, display, network optional), recovery screen.
