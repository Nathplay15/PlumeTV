# Retro games

Put games you own in a folder named `roms` on a USB drive, with or
without folders inside. **Retro games** sorts them by console, shows
their box when the file has its usual name ("Zelda (Europe)"), and
starts the right emulator of RetroArch. No game and no BIOS is provided.

Any pad that SDL knows works without a set-up. Start and Select together
open the menu: save, load, settings, quit. The game is saved when it is
left, also with the Home key of the remote, and continues from there.

| | NES, Game Boy, Advance, PC Engine, WonderSwan, Virtual Boy | Super Nintendo | PlayStation, DS |
|---|---|---|---|
| Zero, Zero 2 | yes | no | no |
| Pi 3 | yes | yes, fast version | no |
| Pi 4, 5 | yes | yes | yes |

The emulators are those of Debian (`system/retro.py`). Box pictures come
from thumbnails.libretro.com. This table is what each board should
manage; it was not measured on all of them.
