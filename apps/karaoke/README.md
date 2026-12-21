# Karaoke — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/karaoke.json`](../../catalog/apps/karaoke.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero2, pi3, pi4, pi5 (not the original Pi Zero: Bluetooth microphone mixing needs a quad-core CPU).
- **Prototype in this folder**: Timed-lyrics screen (`index.html`, original demo lines, OK to start).
- **Roadmap (installed package)**: Audio playback (mpv) with .lrc parsing, song library from USB/NAS, Bluetooth/USB microphone capture and low-latency mixing (PipeWire on full profile, ALSA on light), pitch/echo effects, scoring. No songs included — users bring their own files.
