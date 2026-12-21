# Settings reference

All settings persist (`~/.config/plumetv/` on the image,
localStorage in the prototype) and are adjustable with the remote:
focus a row, **Left/Right** changes the value.

| Category | Settings |
|---|---|
| Personalize | theme, wallpaper gallery, tile size, clock/weather, app reorder & pinning, home rows |
| Display | resolution, refresh rate (Hz), frame-rate matching, VRR (see display.md), HDR, overscan, HDMI-CEC wake/sleep/volume, detected HDMI modes |
| Sound | audio output (HDMI/analog/Bluetooth/USB), volume, passthrough, audio delay −500…+500 ms, **5-band equalizer** with presets |
| Network | Wi-Fi, Ethernet, DNS, VPN (WireGuard/OpenVPN), proxy, Bluetooth |
| Controllers & devices | gamepad navigation on/off, button layout (standard/swap A-B), stick deadzone, vibration + test, mouse pointer, Bluetooth pairing guide, detected devices, button test (see [input.md](input.md)) |
| Profiles | add/switch profiles, kids profile, PIN, parental rules |
| Accessibility | subtitles on/off, size, color; interface zoom; high contrast; reduce motion |
| System | screensaver delay, ambient mode, night mode, sleep timer, phone remote, cast receiver, time format, settings backup, storage, apps & permissions |
| Language | 25 interface languages, RTL aware |
| Updates | OTA (roadmap backend) |
| About | model, profile, version |

## Equalizer backend

The UI edits 5 bands (60 Hz, 230 Hz, 910 Hz, 3.6 kHz, 14 kHz,
−12…+12 dB) with presets: flat, movie, music, voice, night, bass.
`eqBackendConfig()` in `shell/lib.js` turns them into:

- **Full profile (Pi 4/5)**: a PipeWire filter-chain of peaking
  biquads applied system-wide.
- **Light profile (Pi Zero/3)**: ALSA equal plugin system-wide, or
  mpv's `equalizer` audio filter per playback
  (`equalizer=f=60:width_type=o:width=1:g=…`).

Passthrough disables the equalizer by design (the AVR decodes);
the UI keeps the values for when passthrough is off.
