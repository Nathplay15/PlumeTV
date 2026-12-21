# Voice Assistant (local) — PlumeTV downloadable app

Catalog manifest: [`catalog/apps/voice-assistant.json`](../../catalog/apps/voice-assistant.json).
This app is **not** part of the built-in launcher: it installs from the
PlumeTV store and can be uninstalled, keeping the core lean
(see the lean-launcher principle in
[docs/architecture.md](../../docs/architecture.md)).

- **Models**: all — Pi Zero push-to-talk only (simple commands, no always-on wake word), Zero 2/Pi 3 Vosk small, Pi 4 whisper tiny/base, Pi 5 whisper base/small + optional small local LLM.
- **Prototype in this folder**: Command parser demo: type a command (EN/FR), see the parsed intent.
- **Roadmap (installed package)**: full local stack — openWakeWord (quad-core), whisper.cpp/Vosk recognition, deterministic intent engine on the launcher API, Piper TTS; per-language models as optional downloads. See [docs/voice-assistant.md](../../docs/voice-assistant.md). No cloud, idle near-zero, CPU peak only while transcribing.
