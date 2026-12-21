# Display: resolutions, Hz, frame-rate matching, VRR

**Settings → Display** exposes everything the HDMI link allows:

- **Resolution**: every mode the TV advertises in its EDID is
  accepted — 4K, 1440p, 1080p, 720p, PAL/NTSC SD — or `auto`.
  On the image the list comes from the DRM/KMS connector
  (`/sys/class/drm`, `modetest`); the shell shows the detected modes.
- **Refresh rate (Hz)**: 24 / 25 / 30 / 50 / 60 Hz (and fractional
  23.976/29.97/59.94 where the TV offers them), or `auto`.
- **Frame-rate matching** (on by default): when a film starts, PlumeTV
  switches the display to a refresh rate that is an exact multiple of
  the content frame rate — 24 fps film → 24 Hz, 25 fps broadcast →
  25/50 Hz, 30 fps → 30/60 Hz — so pans stay smooth without judder,
  then switches back for the interface. The matching logic
  (`matchFrameRate` in `shell/lib.js`) is unit-tested.
- **HDR** toggle (Pi 4/5 output; tone-mapped elsewhere), **overscan**
  0–10 % for older TVs, **HDMI-CEC** wake/sleep/volume toggles.

## VRR — honest status

Variable Refresh Rate (HDMI 2.1 VRR / FreeSync / G-Sync Compatible)
is **not available on any Raspberry Pi today**, and the settings
toggle says so instead of pretending:

- The `vc4` DRM driver exposes no VRR property on Pi Zero/2/3/4/5.
- Pi 4/5 HDMI is 2.0-class hardware, which cannot carry HDMI 2.1 VRR
  signalling; Pi Zero/3 HDMI is older still.
- VRR mainly matters for gaming; for film/TV, frame-rate matching
  above gives the same judder-free result.

The toggle and `VRR_SUPPORT` table exist so the UI is ready the day a
driver lands it — most plausibly first useful for retro gaming on
Pi 4/5. Until then it stays disabled with an explanation.
