# Features

Everything listed here is implemented and covered by the tests in
`tests/`. "Implemented" does not mean "proven on your hardware": see
the end of this page.

- **Home**: ideas for tonight, apps, continue watching, favourites, new
  films, apps of your country.
- **Live TV**: M3U lists, XMLTV guide, favourites, catch-up, recording
  now or later.
- **Media**: Jellyfin, Plex, USB drives, network folders, photos,
  music, radio, podcasts, YouTube, downloads.
- **Search** everywhere at once: channels, TV guide, media servers,
  apps, YouTube, Arte, radio, podcasts. By [voice](voice-assistant.md)
  from the phone.
- **Music** chosen on the phone with Spotify Connect.
- **Games**: [retro](retro.md), and those of a PC with Moonlight.
- **Home**: [Home Assistant](home-assistant.md).
- **Help**: a [report](help.md) to scan.
- **Store**: see [store.md](store.md).
- **Profiles**: adults, children, guest, PIN per profile, parental PIN.
- **Remotes**: TV remote (HDMI-CEC), keyboards, Bluetooth and USB
  remotes, gamepads, phone. See [input.md](input.md).
- **Picture and sound**: resolution, picture size, warm colours at
  night, output, equaliser, delay, passthrough.
- **Look**: five themes, eight wallpapers, online wallpapers, clock,
  weather, zoom, high contrast, less motion.
- **System**: updates with automatic return to the previous version,
  backup and restore, VPN, screensaver, sleep timer, 
  films and music sent by a phone (DLNA) and AirPlay audio (both off by
  default).
- **Small apps**: weather, timers, cameras, karaoke, family games,
  retro games, assistant (with your own key).

## Not there, on purpose

HDR and VRR switches, Google Cast, Miracast and a proxy setting were announced in earlier versions without any working code
behind them. They were removed instead of being left as decoration.

## Still to prove on real boards

Boot, video fluidity, HDMI-CEC with different TVs, Bluetooth pairing,
sound outputs, Widevine, Moonlight, Spotify, RetroArch. The project is
tested on computers, and tried by its author on a Pi 3.
