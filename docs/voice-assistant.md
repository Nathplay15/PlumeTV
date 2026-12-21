# Local voice assistant — 100% on-device, no cloud

PlumeTV's voice assistant is a **command assistant**, not a
conversational LLM: it understands TV intents reliably and acts on
them through the launcher's internal API. Nothing is ever sent to a
cloud — no audio, no transcripts, no account. That is the honest
trade: on a small Pi, a dependable command grammar beats a slow,
hallucinating chatbot.

## Stack (all open source, all local)

| Stage | Component | Role |
|---|---|---|
| Wake word | **openWakeWord** | Always-on keyword spotting where the CPU allows it; custom wake word trainable |
| Speech recognition | **whisper.cpp** or **Vosk** | Offline transcription, per-language models as optional downloads |
| Intent engine | PlumeTV deterministic grammar (`parseVoiceCommand` in `shell/lib.js`, tested) | Maps text to intents: open app, search, play, volume, timer, pause, home, back — extended against the launcher API |
| Launcher API | Internal | Installed apps + 251-app catalog, live channels/EPG, settings, profiles, search, timers — the assistant sees exactly what the shell sees |
| Speech synthesis | **Piper** | Local neural TTS replies ("Timer set for 12 minutes"), per-language voices as optional downloads |

## Per model

| Model | Activation | Recognition | Notes |
|---|---|---|---|
| Pi Zero / Zero W | **Push-to-talk only** (remote/gamepad button), no always-on wake word | Tiny grammar / Vosk small where feasible, simple commands | Single core, 512 MB: wake-word listening would eat the budget; push-to-talk keeps idle at ~zero |
| Pi Zero 2 W / Pi 3 | openWakeWord optional | **Vosk small model** | Quad-core; good command accuracy, modest vocabulary |
| Pi 4 | openWakeWord | **whisper.cpp tiny/base** | Comfortable real-time transcription |
| Pi 5 | openWakeWord | **whisper.cpp base/small** | Best accuracy; an optional small local LLM can rephrase free-form requests into intents — still on-device, still optional |

## Resource profile

- **Idle**: near-zero CPU when not listening; openWakeWord listening
  is a small constant cost on quad-core models and is off by default
  on the light profile.
- **Transcription**: a short CPU peak (whisper/Vosk) per command,
  then back to idle. Models are separate optional downloads, never
  in the core image, so the launcher stays lean.
- **Privacy**: microphone audio is processed in RAM on the Pi and
  discarded; the microphone permission is declared by the catalog
  app, and push-to-talk is the default everywhere.

## What it can do (intent surface)

Open/launch any installed or catalog app, search across IPTV
channels, Jellyfin/Plex and apps, play/pause, volume, set kitchen
timers and reminders, switch profiles, change common settings
(subtitles, night mode, sleep timer), ask what's on a channel (EPG
now/next). Replies are spoken with Piper and shown on screen.

## Honest limits

- Not a conversational assistant on small Pis: no general knowledge,
  no chit-chat, no web answers. Its intelligence is TV-intent
  understanding, executed deterministically — which is why it is
  reliable.
- Recognition quality depends on the model size the Pi can run and
  on microphone placement; a Bluetooth/USB mic or the phone remote
  beats a far-field mic across the room.
- Languages follow the available whisper/Vosk/Piper models; the
  25-language interface does not imply 25 voice languages on day
  one. Models ship as per-language optional downloads.
- Nothing here is hardware-tested yet: wake-word false-accept rate,
  transcription latency and CPU peaks must be measured per model.
