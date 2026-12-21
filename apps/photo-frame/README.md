# Photo Frame — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/photo-frame.json`](../../catalog/apps/photo-frame.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Slideshow screen with clock (`index.html`, arrows + auto-advance).
- **Roadmap (installed package)**: Photo sources: NAS/SMB/NFS share, USB folder, local folder; EXIF-aware rotation, transitions kept cheap for Pi Zero, schedule (wake/sleep), weather overlay. Distinct from the built-in ambient mode: this is an installable app with its own sources.
