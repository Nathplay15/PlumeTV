# Architecture

```
 phone ──8090──┐                 ┌─ Pi 4/5: labwc → Chromium → shell/app.js
 remotes, pads ┤                 │
 (CEC, BT, USB)├─ core.py (root) ┤ 127.0.0.1:8080, JSON
               │  settings, apps │
 internet ─────┘  network, OTA   └─ Pi Zero/Zero 2/3: native_ui.py (SDL on KMS)
                        │ /run/plumetv/session.sock
                        └─ session.py (user plumetv): starts mpv and apps
```

One core, two interfaces. The core describes every screen as JSON
(`system/screens.py`, `system/content.py`, vocabulary in
`system/widgets.py`); an interface only draws it and sends back
actions. A new screen therefore works on every Pi at once.

| File | Role |
|---|---|
| `system/core.py` | the service: events, jobs, launching, recording |
| `system/actions.py` | everything a button can do (`do_*`) |
| `system/device.py` | NetworkManager, BlueZ, PipeWire, CEC, drives |
| `system/inputs.py` | every remote and pad becomes one virtual keyboard |
| `system/live.py`, `player.py` | playlists, TV guide, mpv, Jellyfin, Plex |
| `system/vlc.py` | VLC, the video player of the light profile |
| `system/store.py` | installs through apt, web apps, launch commands |
| `system/server.py` | the two HTTP servers and the image cache |
| `system/session.py` | unprivileged session: interface, player, apps |
| `system/overlay.py` | keyboard and quick menu above any app |
| `system/webnav/` | browser extension for web apps |
| `system/extras.py` | `spotify.py`, `moonlight.py`, `retro.py`, `homeassistant.py`, `voice.py`, `ideas.py` joined to the core |
| `system/provision.py` | packages and settings that an update needs |
| `system/report.py` | the page to ask for help, without private data |
| `system/ota.py` | updates and their watchdog (stands alone) |

## Services

- `plumetv-core` runs as root: it installs packages, joins networks
  and mounts drives. Its API only listens on loopback, and refuses
  requests that come from a web page.
- `plumetv-shell` is a login session of the `plumetv` user on tty1.
  Browser, player and apps never run as root.
- `plumetv-health` checks the interface after an update ([ota](ota.md)).
- `plumetv-airplay`, `plumetv-spotify`: off until switched on. DLNA is
  a part of the core (`system/dlna.py`, port 49595, home network only):
  what a phone sends plays in the same player as everything else.

## Memory

There is no browser on the light profile. mpv and Debian apps need the
screen for themselves, so the native interface releases it, waits, and
takes it back when they end.
