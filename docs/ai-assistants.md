# AI assistants — local by default, cloud optional

PlumeTV's assistant is **local by default** (see
[voice-assistant.md](voice-assistant.md)): wake word, recognition,
intents and speech all run on the Pi, no account, nothing leaves
the house. Cloud AI is an **option**, never a requirement.

## Optional providers (bring your own key)

Settings → System → AI assistant provider. Every provider uses its
**official API** with **your own key** — no key is bundled in
PlumeTV or in this repository, and usage is billed by the provider
to you, not hidden in the TV.

| Provider | API | Key needed |
|---|---|---|
| PlumeTV local assistant (default) | on-device | no |
| ChatGPT (OpenAI) | OpenAI API | yes, yours |
| Claude (Anthropic) | Anthropic API | yes, yours |
| Gemini (Google) | Google AI API | yes, yours |
| Mistral | Mistral API (OpenAI-compatible) | yes, yours |
| Ollama (home network) | OpenAI-compatible, LAN | no |
| LM Studio (home network) | OpenAI-compatible, LAN | no |
| Custom endpoint | any OpenAI-compatible HTTPS API | yes, yours |

Ollama/LM Studio are the sweet spot for many homes: a bigger model
on a PC/NAS in the house, still nothing sent to the cloud.

## Privacy rules

- The API key is stored **locally, encrypted** (image: encrypted
  file in the system key store; prototype: separate local store),
  **never** in settings, never in settings exports/sync, never
  logged, never in this repository.
- A cloud provider receives **only your request** plus, **only if
  you enable "Share minimal TV context"**, a minimal context:
  device type, language, profile name and installed app names.
  No history, no files, no channels watched, no keys.
- Consent is off by default and can be turned off any time;
  switching back to "local" stops all cloud calls immediately.
- Voice input still goes through the local recognizer first; only
  the resulting text request is sent, never raw audio.

## Honest limits

- **Alexa**: no free integration. Alexa on third-party TVs requires
  Amazon certification and a partnership; PlumeTV cannot offer it.
- **Google Assistant** (consumer): same situation — no free
  equivalent integration for third-party TV systems. The supported
  Google path is the **Gemini API** above, with your own key.
- **Muse**: no public API is promised; it cannot be integrated
  today. If one opens, it would slot in as another BYOK provider.
- Cloud answers need internet and a provider account; the local
  assistant keeps working offline for TV commands.
- A cloud model can suggest opening apps, but actions on the TV
  (install, settings changes, purchases) always need your
  confirmation on screen.

## Roadmap

- Streaming answers with Piper read-back in the UI language.
- Per-profile provider choice (kids profile: local only by default).
- Tool-calling mapping to the launcher API with on-screen approval.
