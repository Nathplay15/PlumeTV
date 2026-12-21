# First boot — made for complete beginners

Goal: Fire Stick level. Someone who has never touched a Raspberry
Pi should reach the home screen in about a minute, with a remote
only, no account, no terminal, no technical step imposed.

## The flow

Every screen asks **one question**, in **big text**, with **Back**
always possible and **"Later" always visible**. Choosing Later
keeps sensible defaults and moves on — nothing is mandatory.

1. **Language** — the 25 system languages in their own names,
   picked first so everything after is readable. RTL languages
   (Arabic, Hebrew) flip the interface immediately.
2. **Country** — auto-detected from locale/timezone, one tap to
   confirm or change. Country only orders store recommendations
   ("popular in your country" first); every app stays downloadable
   from every country.
3. **Wi-Fi** — connect now or later (Ethernet just works). The
   password is typed on the virtual keyboard in the chosen
   language, dictated with the microphone button, or typed from
   the phone via the QR code (phone remote). Association itself is
   the image's NetworkManager backend.
4. **Profile (optional)** — "Just me" (single default profile,
   zero friction forever), "The whole family", kids profile with a
   PIN set right there, or guest mode. Profiles are an option,
   never a wall: one profile by default, no login screen.
5. **Popular apps** — the popular apps of the chosen country,
   compatible with the Pi model, tick to install, or Later. Sizes
   are shown before installing; nothing installs itself.
6. **Guided tour** — five short cards (home, search, store,
   settings, phone remote), skippable at any point, replayable
   any time from Settings → System → Replay the guided tour.
7. **Home.**

## Rules

- No mandatory account, ever. No email, no password for PlumeTV
  itself.
- Back works on every screen; nothing is a dead end.
- "Later" is always visible and always safe.
- The whole flow is navigable by remote, gamepad, keyboard, mouse
  and phone remote.
- All strings exist in the 25 system languages.
- Kids PIN and guest session are set up here in seconds, and can
  be changed later in Settings.

## Honest status

The shell flow, step logic and tour are implemented and tested
(`onboardingNext`, `TOUR_CARDS`). The Wi-Fi association backend
(NetworkManager), QR pairing display and real app installation are
image-backend work on the roadmap; the prototype collects the
input and keeps the flow intact.
