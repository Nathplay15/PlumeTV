# Retro — lightweight retro gaming

A RetroArch-style experience, but lighter and simpler: a native
PlumeTV frontend (same remote/gamepad navigation as the rest of the
system) over free **libretro cores**, with the core set adapted to
each Pi model so it stays playable everywhere — Pi Zero included.

- **Library**: ROMs from USB drives or a local folder, scanned and
  grouped by console, box art fetched/cached, favorites and recents.
- **Controls**: Bluetooth and USB gamepads (pairing in Settings),
  per-console button mapping, hotkey for save/load state and exit.
- **Saves**: save states + battery saves, stored per profile, backed
  up with the settings backup.
- **No ROMs and no BIOS are included, ever.** You bring your own
  legally obtained games and, where a core needs one, your own BIOS
  files. PlumeTV ships only the frontend and free emulator cores.

## Model × console matrix (honest expectations)

| Console | Pi Zero | Pi 3 | Pi 4 | Pi 5 |
|---|---|---|---|---|
| Atari 2600/7800, NES, Game Boy/Color | ✅ | ✅ | ✅ | ✅ |
| SNES, Mega Drive/Genesis, PC Engine | ✅ | ✅ | ✅ | ✅ |
| Game Boy Advance | ⚠️ light games | ✅ | ✅ | ✅ |
| Arcade (FBNeo/MAME light sets) | ⚠️ 80s/early-90s | ✅ | ✅ | ✅ |
| PlayStation 1 | ❌ | ✅ | ✅ | ✅ |
| Nintendo 64 | ❌ | ⚠️ partial | ✅ | ✅ |
| Dreamcast | ❌ | ❌ | ✅ | ✅ |
| PSP | ❌ | ❌ | ⚠️ many games | ✅ |
| GameCube | ❌ | ❌ | ❌ | ⚠️ partial, light games |
| PS2 / Wii / Switch | ❌ | ❌ | ❌ | ❌ |

✅ playable at full speed for most games · ⚠️ works with compromises
(frame skip, lower resolution, per-game tweaks) · ❌ not offered on
that model — the store/frontend hides cores the Pi cannot run well,
the same honesty rule as web apps on the light profile.

Indicative free cores: Nestopia/FCEUmm (NES), Snes9x (SNES),
Genesis Plus GX (Mega Drive), Gambatte/mGBA (GB/GBA), Stella (Atari),
FBNeo (arcade), PCSX-ReARMed (PS1), Mupen64Plus (N64), Flycast
(Dreamcast), PPSSPP (PSP), Dolphin (GameCube, Pi 5 partial).
Final core selection is validated on real hardware per model;
performance claims above are expectations, not measurements yet.
