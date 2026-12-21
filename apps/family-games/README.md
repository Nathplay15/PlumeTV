# Family Games — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/family-games.json`](../../catalog/apps/family-games.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: zero, zero2, pi3, pi4, pi5.
- **Prototype in this folder**: Playable remote-driven quiz (`index.html`, arrows + OK, score).
- **Roadmap (installed package)**: More game packs as separate small downloads (trivia themes, memory, dice, board games), phone-as-buzzer over the local network, per-profile scores. Question packs are data files, not launcher code.
