# What runs where

| | Zero | Zero 2 W | Pi 3 | Pi 4 | Pi 5 |
|---|---|---|---|---|---|
| Image | lite | lite | lite | full | full |
| Interface | native | native | native | web | web |
| Apps in the store | 27 | 32 | 47 | 233 | 233 |
| Live TV, radio, music, photos, USB | yes | yes | yes | yes | yes |
| Jellyfin, Plex | server converts to H.264 720p if needed | same | same | direct | direct |
| YouTube without a browser | search and play | yes | yes | yes | yes |
| Netflix, Disney+… | **no** | **no** | **no** | SD | SD |
| TF1+, M6+, Arte, Apple TV+, Crunchyroll, Prime Video… in Kodi | **no** | **no** | yes, often SD | site | site |
| Hardware video | H.264 1080p | H.264 1080p | H.264 1080p | H.264, HEVC | HEVC |

- **Netflix and similar cannot run on a Pi Zero, Zero 2 or 3.** They
  need a full browser and the Widevine module, more than these boards
  have memory for. No setting can change that, so the store does not
  show them there.
- On Pi 4/5 those services usually stay in standard definition
  (Widevine L3), and each service decides whether it accepts the box.
- Netflix, Prime Video, Disney+ and Crunchyroll open on an
  experimental native PlumeTV home screen (home, search, favourites,
  profiles or history shortcuts) on Pi 4/5. Playback itself opens in
  the service's own web player; sign-in happens there and PlumeTV
  never sees the account. Not yet proven on a real Pi 4/5.
- A web app is the service's own website, made usable with a remote
  ([input.md](input.md)). Sites change: some page may still need the
  pointer.
- YouTube changes often. The box downloads the current official yt-dlp;
  playback can still break for a few days at a time.

**Most of this has not been measured on a real board yet** (a Pi 3
was used for early corrections). The table says
what the code does; reports are welcome (see CONTRIBUTING.md).
