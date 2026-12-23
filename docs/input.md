# Remotes, pads, keyboards

`system/inputs.py` reads every device and answers with one virtual
keyboard, so the interface, the player and web pages see normal keys.

| | Keyboard | Gamepad |
|---|---|---|
| Move | arrows | stick or cross |
| Open | Enter | A / ✕ |
| Back | Escape | B / ○ |
| Home | hold Back one second, or Home on a remote | Guide / PS |
| Options of an item | F10 or Menu | Y / △ |
| Search | F3, or just type | X / □ |

- **TV remote**: HDMI-CEC, must be enabled in the TV's menu (Anynet+,
  Simplink, Bravia Sync…).
- **Phone**: scan the QR code in Settings. Local network only, paired
  with a 6-digit code that changes after five mistakes.
- **Web apps made for a mouse**: arrows move a pointer, OK clicks.
- **Games** receive the pad directly; only Guide stays with PlumeTV.
- A and B can be swapped in Settings.
