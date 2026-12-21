# Home Cameras — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/home-cameras.json`](../../catalog/apps/home-cameras.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero (1 stream), zero2/pi3 (1–2 streams), pi4/pi5 (multi-camera grid).
- **Prototype in this folder**: Camera grid layout (`index.html`); streams need the native player, browsers cannot play RTSP.
- **Roadmap (installed package)**: RTSP/ONVIF discovery and config, hardware-decoded tiles (mpv), motion-event popups, credentials stored locally only, optional recording to NAS. Sub-streams preferred on light models to protect the decoder.
