# Input — gamepads, keyboard, mouse

PlumeTV is remote-first (HDMI-CEC), but every screen is also fully
navigable with a gamepad, a keyboard and a mouse. The shell speaks in
abstract actions — directions, confirm, back, context, search,
tab previous/next, page up/down, home, menu — and each device maps
onto them (`shell/lib.js`, tested). Settings → **Controllers &
devices** lists detected pads, guides Bluetooth pairing, offers a
button test, a vibration test, stick deadzone, an A/B layout preset
(standard or Nintendo-position swap) and the mouse-pointer toggle.

## Shell mapping (all pads, standard layout)

| Control | Action |
|---|---|
| D-pad / left stick | Move focus (stick: deadzone + repeat) |
| A / Cross | Confirm / open |
| B / Circle | Back |
| X / Square | Context (favorite in Live TV) |
| Y / Triangle | Search |
| LB / RB (L1/R1) | Previous / next section |
| LT / RT (L2/R2) | Page up / page down |
| View/Share/Select, Menu/Options/Start | Settings, Home |
| Guide / PS / Home | Home (when the OS exposes it) |
| Left/Right on a setting | Adjust its value |

Keyboard: arrows, Enter/Space confirm, Esc back, PageUp/PageDown,
Home, Tab next section, `/` search, F favorite, R record, C/G store
filters, and **type-to-search** in the search view (Backspace
deletes). Mouse: hover takes focus, click opens, wheel pages; the
pointer can be hidden in Settings. USB and Bluetooth keyboards/mice
work on every model, Pi Zero included.

## Controller matrix

Drivers are the Linux kernel's, normalized to one standard layout by
evdev/libinput and SDL's gamecontrollerdb
(`SDL_GAMECONTROLLERCONFIG_FILE=/opt/plumetv/gamecontrollerdb.txt`,
refreshed from upstream at image build; SDL built-in mappings are the
fallback). Udev rules (`99-plumetv-input.rules`) grant the seat user
access to pad/hidraw nodes without root.

| Controller | USB wired | Bluetooth | Dongle | Driver | Pi Zero/3 (light) | Pi 4/5 (full) |
|---|---|---|---|---|---|---|
| Xbox 360 pad | ✅ | — | ✅ receiver | `xpad` (in-kernel) | ✅ | ✅ |
| Xbox One / Series pad | ✅ | ✅ | ⚠️ | `xpad` wired, `xpadneo` BT, `xone` dongle | wired + BT basic | ✅ all, incl. dongle |
| DualShock 4 | ✅ | ✅ | — | `hid-playstation` | ✅ | ✅ |
| DualSense | ✅ | ✅ | — | `hid-playstation` | ✅ | ✅ |
| Nintendo Pro Controller | ✅ | ✅ | — | `hid-nintendo` | ✅ | ✅ |
| Joy-Con (pair or single) | ⚠️ grip/rail | ✅ | — | `hid-nintendo` | ✅ BT | ✅ |
| 8BitDo (X-input mode) | ✅ | ✅ | ✅ receiver | `hid-generic`/`xpad` | ✅ | ✅ |
| Arcade stick / hitbox | ✅ | ⚠️ model-dependent | — | `hid-generic` | ✅ | ✅ |
| Generic HID pad | ✅ | ✅ | — | `hid-generic` | ✅ | ✅ |
| Keyboard / mouse | ✅ | ✅ | ✅ receiver | `hid-generic`, libinput | ✅ | ✅ |

✅ = expected to work with the shipped drivers; ⚠️ = see limits.
Nothing in this table has been verified on real hardware yet.

## Profiles

- **Light (Pi Zero, Zero 2 W, Pi 3)**: in-kernel drivers only
  (`xpad`, `hid-playstation`, `hid-nintendo`, `hid-generic`), BlueZ
  pairing, evdev/libinput, SDL2. Wired pads, Bluetooth pads,
  keyboards and mice all work; this is deliberately kept light
  enough for 512 MB of RAM. The original Pi Zero has no Bluetooth
  radio — use USB (OTG hub) or a USB Bluetooth dongle there; the
  Zero W / Zero 2 W have it built in.
- **Full (Pi 4/5)**: everything above, plus DKMS so the out-of-tree
  **xpadneo** (Xbox Bluetooth: full rumble, battery reporting,
  paddle support on Elite pads) and **xone** (Xbox One/Series USB
  wireless dongle, up to 4 pads + headsets) drivers can be built
  against the running kernel. They are not in Debian, so installing
  them is a documented post-install step from their upstream
  projects, not baked into the image blind; without them, Xbox pads
  still work wired and over basic Bluetooth HID.

## Pairing (BlueZ)

Settings → Controllers & devices → *Pair a Bluetooth device* shows
the per-family ritual: Xbox hold the pair button until the logo
flashes fast; DualSense hold Create + PS; DualShock 4 hold Share +
PS; Pro Controller press the sync button; Joy-Con hold the sync
button on the rail; 8BitDo start + pair per model. The pairing
backend is BlueZ (`bluetoothctl`/D-Bus agent); the guided UI list is
in the shell, the live scan/agent wiring is image work (roadmap).
Paired devices reconnect automatically; the button test confirms
the mapping before you rely on it in a game.

## Honest limits

- **Not hardware-tested**: no pad, dongle, keyboard or mouse has been
  run against a real Pi image yet; the mapping logic is unit-tested,
  the driver matrix is the upstream kernel's documented support.
- **Xbox dongle on light profile**: the One/Series dongle needs
  `xone` (DKMS, full profile). The 360 receiver works everywhere
  via `xpad`. Xbox Bluetooth without xpadneo can have weaker rumble
  and no battery level.
- **DualSense/DualShock audio**: the pad's speaker/headphone jack
  and microphone are not routed as audio devices; adaptive triggers
  and the touchpad-as-mouse are not used by the shell (games via SDL
  may use rumble only). `ds4drv` is not shipped — `hid-playstation`
  in the kernel supersedes it.
- **Joy-Con**: a pair is presented as one pad; single Joy-Con
  sideways play works for navigation, motion/gyro is not used by
  the shell. Charging needs a grip/dock — the Pi cannot charge them
  over Bluetooth.
- **Hitboxes/arcade encoders** are generic HID: D-pad + buttons map
  to the standard layout when the board is in X-input/PS4 mode;
  exotic boards may need a gamecontrollerdb entry or the remap
  preset. SOCD cleaning is the board's job, not PlumeTV's.
- **Guide/PS/Home buttons** are sometimes captured by the driver or
  firmware and never reach the shell; Menu/Start is the reliable
  Home path.
- **Remapping** today is the layout preset (standard / swap A-B)
  plus the tested per-button remap logic in `lib.js`; a full
  press-to-bind remapping screen is roadmap.
- **Vibration** uses the Gamepad API actuator in the shell and SDL
  rumble in games, when the driver exposes it; generic HID pads
  usually have none.

## Virtual keyboard (remote-first text entry)

Most of the time there is no physical keyboard: the on-screen
keyboard is the primary text entry for search, Wi-Fi passwords,
PINs and web-app fields, navigable by remote, gamepad, keyboard
and mouse alike.

- **All 25 interface languages**, each with its own layout:
  AZERTY (fr), QWERTZ (de, cs), QWERTY variants with national
  characters (es, it, pt, pl, tr, sv, da, fi, vi…), Cyrillic
  (ru, uk), Arabic (RTL), Hebrew (RTL), Greek, Devanagari (hi),
  Thai (th), Japanese kana, Korean hangul jamo, Chinese pinyin.
  Layouts are pure data in `shell/lib.js`, unit-tested for all
  25 languages.
- **Long-press accents** (hold a key: e → è é ê ë…), shift,
  symbols row, emoji row, and **fast language switching** with
  the 🌐 key — keyboard language is independent of the interface
  language, like Fire TV.
- **Microphone key** for dictation in the chosen keyboard
  language, through the local voice stack (whisper.cpp/Vosk,
  [voice-assistant.md](voice-assistant.md)): push-to-talk on
  Pi Zero, wake word on quad-core models, never cloud.
- **Phone typing**: the phone-remote page has a text field;
  typed text lands in search or the open text entry
  (`POST /api/text`, length-capped) — the fastest way to enter a
  Wi-Fi password.
- **Web apps** (Pi 4/5) get the same keyboard injected by the
  shared kiosk engine when a field takes focus.

CJK honesty: Chinese input is pinyin with a small built-in
candidate table in the prototype — a full IME dictionary and
Japanese kanji conversion / Korean jamo composition are
downloadable data packs on the roadmap, not baked into the lean
launcher. Kana and jamo insert directly today.
