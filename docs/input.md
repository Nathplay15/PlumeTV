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
- **Web apps**: a small browser extension (`system/webnav/`) moves from
  button to button, shows a keyboard for text, enters cookie banners,
  and drives full page videos (OK pauses, left/right skip, up/down bring
  the controls). **Menu** offers a pointer for what resists.
- **Debian apps**: `install.input` says whether arrows move a pointer or
  reach the program, `install.remote` translates keys (in Kodi, Back is
  Backspace). **Menu** opens a quick menu above the program: keyboard,
  pointer or buttons, home (in Kodi and RetroArch Menu stays theirs, and
  they have their own keyboard). The keyboard also opens by itself when a
  text field is selected with a remote, if the program reports it, as GTK
  and Qt do. Search opens it anywhere. See `system/overlay.py`.
- The first app of each kind opens on a page that explains its keys, also
  available in the store under "With the remote".
- **Games** receive the pad directly; Guide opens the quick menu.
- A and B can be swapped in Settings.
