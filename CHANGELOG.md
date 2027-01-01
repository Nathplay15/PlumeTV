# Changelog

## 0.4.0

- Plex now does what Jellyfin does: language and subtitles chosen on the
  page of the film and kept for the whole series, next episode by itself,
  "Next episodes" and "Recent" rows, and the place in a film sent to the
  server every minute.
- Fixed: Plex refused to convert films that a Pi Zero or Pi 3 cannot play
  (HEVC, 4K). Checked against a real Plex server.
- Signed updates: this version brings the key of PlumeTV to every box,
  which then refuses any update that was not signed with it.
- The plug can be pulled at any moment of an update: the box comes back
  with the old version or the new one, never a mixture. Tested by
  stopping the update at each of its steps.
- Films sent by a phone or a PC of the home (DLNA: VLC, BubbleUPnP,
  Windows...) now appear on the TV, with the remote, the time bar and the
  subtitles of every other film. The program used before had no access to
  the screen, and could not decode the sound of most films.
- Settings, accounts and the list of apps have a second copy, used when
  the card damaged the first one.
- Apps install again after a power cut in the middle of an installation.

## 0.3.6

- Updates now bring everything: new system packages and system settings
  too. The card does not have to be written again, and accounts stay.
  Settings > Updates also updates the whole system on demand.
- A livelier home: large pictures "For you", next episodes, new films of
  Jellyfin and Plex, free programmes of Arte, and videos close to those
  you watched. Settings > Personalize turns it off.
- One search for everything: apps, channels, TV guide, Jellyfin, Plex,
  YouTube, Arte, radio and podcasts. What is at home comes first, the
  slower services follow. On Pi 4 and 5, also inside Netflix, Prime
  Video, Crunchyroll, Twitch and Dailymotion.
- Speak to the TV from the phone remote: "open Netflix", "put on TF1",
  "louder", or a title.
- Spotify Connect, with the official program of Spotify: the box appears
  in the app of the phone. Needs a Premium account and the free key that
  Spotify gives. Not on the first Pi Zero.
- Moonlight: the games of a PC on the TV, with a pad.
- Retro games: Super Nintendo, pads known without a set-up, pictures of
  the boxes, and a game that continues where it was left.
- Home Assistant: lights, scenes and shutters with the remote, a scene
  when a film starts and ends, messages and the doorbell on the TV.
- "Report of the box": a code to scan, and the phone shows what is needed
  to ask for help, without passwords or addresses. It includes the speed
  measured on the box.
- Experimental native shells for Netflix, Prime Video, Disney+ and
  Crunchyroll on Pi 4/5: a PlumeTV home screen with home, search,
  favourites, profiles/history shortcuts, then playback in the
  service's own web player (Widevine L3, standard definition).
  Sign-in stays in the service; PlumeTV stores no account. Not yet
  proven on a real Pi 4/5.

## 0.3.5

- Streaming services without a browser on the Pi 3: TF1+, M6+, RMC BFM
  Play, France TV, Arte, Orange TV, Apple TV+, Apple Music, Twitch,
  Crunchyroll, Prime Video, and Catch-up TV & More (also on Pi 4 and 5).
  They run inside Kodi, which opens straight on the service and closes
  when you go back out of it. These are unofficial add-ons; protected
  videos use the Widevine module of Raspberry Pi, usually in standard
  definition.
- Crunchyroll and Prime Video sign in with a QR code to scan. Their
  add-ons come from their authors' pages, at a version checked by its
  digest.
- The accounts of TF1+, M6+ and RMC BFM Play are typed in PlumeTV, or on
  the phone, never in the menus of Kodi.
- Kodi itself: sound straight to the TV on the small boards, no key
  counted twice with the remote of the TV, and Widevine ready.

## 0.3.4

- New panel during films and channels: title, time bar, and options with
  the arrows. Language, subtitles and their delay, volume, sleep timer,
  start again, next episode. The same on every Raspberry Pi. Left and
  right: several presses make one jump, a held key goes faster.
- What is chosen there for an episode is kept for the whole series.
- The first picture no longer waits for the network at each start, and
  services that a TV never uses are off.
- New Linux kernels are installed at night too. The box restarts between
  2 and 6 when nobody watches and nothing records, without waking the TV.
- Compilers and other unused packages left the image (150 MB).
- New "Check sound and picture": plays a sound, then a short film, and
  changes the output or the player until you hear and see them. Offered at
  the end of the set-up and at the top of Settings > System.
- Jellyfin: the language of the film and its subtitles are chosen on its
  page, and kept for the whole series. The box takes your language when
  the film has it, and shows subtitles only for a film in another one.
- Jellyfin: the next episode starts by itself, after a few seconds to say
  no. It stops after three when nobody touches the remote (Settings).
- Jellyfin: a "Next episodes" row, a first page that loads faster, and
  the place in a film sent every minute, even if the plug is pulled out.
- Fixed: "no subtitles" still showed those the film marks as default.
- Fixed: chosen subtitles were missing when the server converts the film.

## 0.3.3

- Fixed on Zero, Zero 2 and Pi 3: videos with subtitles but no picture.
  They are now played by VLC, in the version that Raspberry Pi maintains
  for its video chips, without its desktop windows. Boxes that are
  updated install it by themselves (8 MB).
- Fixed on the same boards: no sound in films, radio and music. The sound
  goes straight to the TV instead of through the sound server.
- The box checks that pictures really appear. When a film shows nothing,
  it tries the other player by itself, and remembers which one works.
  Settings > Display > Video player chooses one by hand.
- The place in a film is kept when it is left with the Home key.
- The desktop VLC, made for a mouse, left the store.
- Hold OK on a card to open its options (favourites, move, delete): many
  TV remotes have no Menu key. The screen says so when there are some.
- Apps open on something to do: YouTube shows what was watched, past
  searches and ideas; Radio shows your stations, the last ones and more
  kinds of the country; Music shows popular podcasts.
- Radio: hold OK on a station to keep it in "My stations".
- Photos, Files, Music, Karaoke, Cameras, Network folders and the
  assistant say what to do when they are empty, and offer it.
- Settings: plain names and one line of explanation where it helps.
- A server that is switched off is no longer called a lost connection.
- The name of each app is always shown under its card.

## 0.3.2

- Sound goes to the TV by default. The sound system could choose the
  headphone socket of the Pi 3 and 4, and the TV stayed silent. New
  "Test the sound" button in the sound settings.
- Live TV is ready to use: free channels from the broadcasters' own
  streams, chosen from the country and the language. They can be switched
  off in IPTV.
- Type with a phone: each on-screen keyboard shows a QR code; the page
  opens on the same question, and the answer goes straight to the TV.
- The on-screen keyboard is laid out like the one of a phone: accents and
  signs have their own page, addresses get .com, / and : keys, the cursor
  starts in the middle and goes around the edges.
- Jellyfin servers that run in a container are found on the home network,
  without typing their address.
- Fixed: no film or series of a Jellyfin 12 server could be played on
  Zero and Pi 3. The box now asks the server how to play each one: the
  file itself when the board can, converted only when it cannot. A video
  that does not start is tried once more the other way, and the server
  knows where you stopped.
- The interface of Zero, Zero 2 and Pi 3 is several times faster: cards
  are copied instead of blended, the focused one is enlarged instead of
  drawn again, pages already seen open at once, the next cards are
  prepared in advance, and the processor keeps its full speed in use.
- YouTube: its tool stays in memory instead of starting again for each
  search and each video, uses the quicker way first, and prefers 30
  pictures a second on Zero, Zero 2 and Pi 3.
- The player changes its video path by itself when a small model loses
  pictures, and writes what it plays in the report of the box.

## 0.3.1

First corrections from a real Pi 3.

- Fixed: any letter typed on a plugged keyboard restarted the native
  interface, and with it the set-up. A mistake in one page can no longer
  close the interface, and an interrupted set-up continues where it was.
- Wi-Fi: networks that offer WPA2 and WPA3 together, and a network chosen
  right after the box's own Wi-Fi stops. The message now tells a refused
  password from a network out of reach; what was typed can be corrected.
- The on-screen keyboard answers much faster on Zero and Pi 3. Pressing
  shift twice keeps capitals; passwords do without the accents row, and
  the Wi-Fi one is readable.
- A plugged keyboard follows the country (AZERTY, QWERTZ...) on Zero and
  Pi 3.
- Fixed: a new resolution restarted the native interface.
- Updates: versions before 1.0 are now offered to every box. From 0.3.0,
  choose the pre-release channel once.

## 0.3.0

Rebuilt so that everything shown on screen really works. Cards with
0.2.0 must be flashed again.

- One core service does the work; a new native interface for Pi Zero,
  Zero 2 and 3 and a new web interface for Pi 4 and 5 show the same
  screens. New design, wallpapers and real logos.
- Fixed: the image did not start its interface, installs, Wi-Fi,
  recording, casting and most settings had no effect, updates could not
  be undone after a bad one, the phone remote had no pairing.
- Web and Debian apps can be used with a remote: selection from button to
  button, on-screen keyboard, video keys, pointer on demand,
  and a keyboard and quick menu above any program.
- First start: systemd no longer turns on services that the image left
  off (SSH, a user wizard that took the screen), and cloud-init no longer
  delays the first picture.
- Debian corrections installed at night, when the box is not used.
- Plex and Jellyfin: sign in with a short code on the phone; Jellyfin
  servers of the home are found by themselves.
- Children: time per day and bedtime, a parent can add 30 minutes.
- First start without plugging anything in: TV remote, phone through the
  Wi-Fi of the box, or a Bluetooth remote that pairs by itself.
- Browser, player and apps no longer run as root.
- Removed: HDR, VRR, proxy, voice and Miracast entries, which had no
  code behind them, and catalog entries that could not be installed.
- Documentation rewritten to match what exists.

## Unreleased — OTA + roadmap backends

- OTA updates from GitHub Releases: stable/prerelease channels,
  mandatory SHA-256 checksum, OpenSSL signature when a pubkey is
  installed, backup + atomic swap + rollback, boot-health repair
  mode, daily check timer, Settings → Updates screen (docs/ota.md).
- System backends (`system/`, stdlib only, unit-tested): native
  IPTV player commands (mpv hardware decode, zapping, ffmpeg
  recording), Jellyfin/Plex clients, working store (install/
  uninstall, permissions, isolated web profiles), cast receivers
  (DLNA/AirPlay units), Bluetooth pairing helpers, online
  wallpapers (Openverse, capped cache), settings import, VPN,
  voice search, offline/sync/NAS/notification logic.
- First-boot wizard gained a timezone step; 4 partial community
  locales (ms/ro/hu/no) with English fallback; Waydroid catalog
  entry (Pi 4/5 only). Catalog: 263 apps. i18n: 158 keys.
- Image: ffmpeg, gmediarender, shairport-sync, Avahi, WireGuard,
  OpenVPN packages; OTA/cast/AirPlay/health systemd units.

## Unreleased
- **UI/UX QA pass**: TV safe area against overscan (the overscan
  setting is now actually applied), no horizontal overflow, fluid
  type scale 720p→4K, ellipsis truncation with expansion on focus
  for long titles (German/Russian/Finnish), RTL-safe logical
  properties, focus always visible and never lost, accessibility
  text sizes reflow without clipping. Guard tests in
  `tests/test_ui_qa.py`, rules in `docs/ui-qa.md`.
- **Optional cloud AI assistants** (catalog 261 → 262): local
  assistant stays the default; ChatGPT, Claude, Gemini, Mistral,
  Ollama/LM Studio (LAN) and custom OpenAI-compatible endpoints are
  opt-in, bring-your-own-key through official APIs, keys stored
  locally encrypted and never in settings/exports, minimal context
  only with consent. Alexa, consumer Google Assistant and Muse are
  documented as honestly unavailable (certification / no public
  API). See `docs/ai-assistants.md`.
- **First boot for complete beginners**: language → country →
  Wi-Fi (virtual keyboard, dictation, phone QR) → optional profile
  (just me / family / kids PIN / guest) → popular apps of the
  country → skippable, replayable guided tour → home. One question
  per screen, big text, Back and "Later" always visible, no
  mandatory account. See `docs/first-boot.md`. Interface strings
  extended to 147 keys in all 25 languages.

- **Virtual keyboard** for remote-first text entry (search, Wi-Fi
  password, PINs, web apps) in all 25 interface languages:
  AZERTY/QWERTZ/QWERTY variants, Cyrillic, Arabic and Hebrew RTL,
  Greek, Devanagari, Thai, Japanese kana, Korean hangul jamo,
  Chinese pinyin with candidates; long-press accents, shift,
  symbols and emoji rows, fast 🌐 language switching, and a 🎤
  dictation key backed by the local voice stack (whisper.cpp/Vosk,
  never cloud). Typing from the phone remote (`/api/text`,
  length-capped) lands in search or the open text entry. Layouts
  and text-editing logic unit-tested; full CJK IME dictionaries are
  downloadable data packs on the roadmap. Interface strings
  extended to 125 keys in all 25 languages.

- **Ten more downloadable apps** (catalog 251 → 261), launcher still
  lean: Offline Downloads (Jellyfin, quota eviction), PlumeTV Sync
  (profiles/settings between TVs, LAN/NAS, no cloud), local Voice
  Assistant (openWakeWord + whisper.cpp/Vosk + deterministic intents
  on the launcher API + Piper TTS; Pi Zero push-to-talk only, Pi 5
  optional small local LLM — docs/voice-assistant.md), NAS Discovery
  (SMB/NFS), auto-erasing Guest Mode (also in the profile screen),
  Phone Notifications with do-not-disturb, Kitchen Timer &
  Reminders, Screen Mirror (Miracast, Pi 3+), Cast Receiver
  (experimental — explicitly not a Chromecast: official Google Cast
  needs Google certification/keys; unofficial receiver, variable
  compatibility, no DRM), Repair Mode with OTA rollback logic.
  Prototypes in apps/, pure logic unit-tested in shell/lib.js,
  settings for notifications/DND/offline quota/guest length,
  interface strings extended to 119 keys in all 25 languages.

- **Gamepads, keyboard, mouse**: widest-possible controller support
  — Xbox 360 (wired/dongle), Xbox One/Series (USB/Bluetooth/dongle),
  DualShock 4, DualSense, Nintendo Pro Controller and Joy-Con,
  8BitDo, arcade sticks/hitboxes and generic HID pads, plus
  USB/Bluetooth keyboards and mice. Full shell navigation (D-pad/
  stick with deadzone + repeat, A confirm, B back, X context,
  Y search, LB/RB sections, LT/RT pages), type-to-search, optional
  mouse pointer with hover-focus and wheel paging. New Settings →
  Controllers & devices: detected devices, Bluetooth pairing guide,
  button test, vibration test, stick deadzone, standard/swap-A-B
  layout preset. Image: BlueZ, evtest, joystick, SDL2 on both
  profiles (Pi Zero included), udev rules, SDL gamecontrollerdb,
  DKMS on the full profile for xpadneo/xone; honest controller
  matrix and limits in docs/input.md. Interface strings extended
  to 114 keys in all 25 languages; input logic unit-tested.

- Documented the lightweight runtime strategy for proprietary web
  apps: one shared kiosk web engine (Chromium / WPE WebKit), never
  one Electron per app, separate profile per service, injected
  remote mapping (D-pad/OK/Back/play-pause/seek), and Kodi +
  InputStream Adaptive/Widevine CDM as the native alternative where
  a maintained add-on exists — unofficial, fragile, SD only; no
  official open-source Netflix app is promised.

- Catalog grows to **251 apps**: 179 new proprietary streaming/music
  web apps (Pi 4/5 only, Widevine L3 = SD stated per manifest) from
  151 countries — France TV/TF1+/M6+/Arte/Canal+/Molotov/Radio
  France/ADN, Disney+/Apple TV+/Max/Paramount+/Spotify/Deezer,
  Hulu/Peacock/ESPN, BBC iPlayer/ITVX/Channel 4, ZDF/ARD/Joyn/RTL+,
  RTVE/Atresplayer/Mitele, RaiPlay/Mediaset, SVT/NRK/Yle/DR,
  Abema/TVer/U-NEXT/d Anime, Wavve/TVING/Coupang Play,
  iQIYI/Youku/Tencent Video/Bilibili CN, JioHotstar/SonyLIV/ZEE5,
  Globoplay/ViX, Crave/CBC Gem, ABC iview/9Now/Stan/Binge and many
  more. New optional `countries`/`languages` manifest fields
  (retrocompatible, validator + schema + tests), store country
  filter (G key) with "Popular in your country" recommendations and
  an always-available "All countries" section: **no geo-blocking by
  PlumeTV** — services may geo-restrict their own playback, which is
  documented per manifest and never circumvented. Country is
  auto-detected from the locale and changeable in Settings.
  Interface strings extended to 98 keys in all 25 languages.

- Base system upgraded from Debian 12 (bookworm) to Debian 13
  (trixie) for both image profiles; the 32-bit trixie base keeps
  original Pi Zero support.

- Lean launcher, downloadable apps: karaoke, family games,
  whiteboard, home cameras and photo frame added as small catalog
  apps with prototypes in `apps/` (outside the shell); core size
  budget documented and enforced via manifest `size_kb`.
- Catalog massively expanded to 72 apps in 11 categories, integrating
  well-known open-source projects (Kodi, mpv, VLC, RetroArch,
  Moonlight, Chiaki, Navidrome, Home Assistant, Firefox, Syncthing,
  AdGuard Home, Pi-hole, Immich, Kavita…) with license, official
  source, honest Pi models and estimated size per manifest; store
  loads the generated catalog index and filters by category.
- Android/APK stance documented: no APKs in the catalog; Waydroid as
  an optional Pi 4/5-only system add-on is roadmap.

- Android TV-style feature expansion: Live TV EPG (M3U/XMLTV parsing,
  favorites, catch-up, recording scheduling), profiles with PIN and
  parental control, global search, continue watching, ambient mode,
  night mode, sleep timer.
- Launcher personalization: themes, built-in wallpaper gallery, tile
  size, configurable home rows, free app reordering and pinning.
- Extended settings: display (all resolutions, Hz selection,
  frame-rate matching, honest VRR status), sound with 5-band
  equalizer and presets, network/VPN/proxy, accessibility, system.
- Phone remote server (stdlib-only, key allow-list) with tests.
- Catalog grows to 12 apps (music & podcasts, USB files, photos,
  Retro gaming on all models with per-Pi emulator cores); new bluetooth/cast/recording permissions.
- Interface strings extended to 94 keys in all 25 languages.
- New docs: features, settings, personalization, display.

- Remote/keyboard navigable TV interface prototype
  (home, model-filtered store, settings, language picker).
- Multilingual interface: 25 languages with RTL support
  (Arabic, Hebrew) and CJK coverage, validated in CI.
- App catalog: manifest schema, 8 example apps
  (IPTV, Jellyfin, Plex, YouTube lite, radio, weather,
  Crunchyroll web, Bilibili web), automated validator with tests.
- pi-gen image build skeleton: light (Pi Zero/Pi 3) and full
  (Pi 4/5) profiles, PlumeTV stage, systemd services, Noto fonts.
- GitHub Actions CI: checks + image builds.
- Documentation: architecture, honest compatibility matrix
  (Widevine limits), store, i18n, installation, roadmap.
