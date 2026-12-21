# UI/UX quality — nothing clipped, ever

Rules for every PlumeTV screen, enforced by `tests/test_ui_qa.py`
in `scripts/check.sh` and CI:

## TV safe area (anti-overscan)

- Content lives inside a safe area: 3.5 vw / 3 vh base margins,
  plus the user's **overscan compensation** setting
  (Settings → Display, 0–10 %) added on top. The setting is
  applied live through CSS variables (`--safe-x`, `--safe-y`).
- No horizontal overflow anywhere (`overflow-x: hidden` as a
  backstop, layouts designed not to need it).
- Focused elements get `scroll-margin` equal to the safe area, so
  scrolling never parks a tile half under the TV bezel.

## Text never overflows

- App/channel names: 2 lines max, clean ellipsis; descriptions:
  3 lines max. On **focus**, name expands to 4 lines and
  description to 8 — long German/Russian/Finnish titles are
  readable without breaking the grid.
- Settings rows: label wraps, value never pushes it off screen.
- Search/text-entry box truncates with ellipsis instead of
  running off the edge; the full text stays in the entry state.
- Headings and hints wrap (`overflow-wrap: break-word`).
- Guard test: de/ru/fi/ar/he strings all present, none empty,
  longest string bounded.

## Resolutions and ratios

- Fluid type scale: ~15 px base at 720p, ~19 px at 1080p,
  ~24 px at 1440p, capped at 4K — same layout, readable at every
  size, 16:9 and narrower ratios included.
- Grids use `minmax(min(220px, 100%), 1fr)`: tiles shrink instead
  of clipping when the screen is narrow or text is enlarged.
- Accessibility text size (80–150 %) scales the whole UI; grids
  reflow, nothing is cut. High contrast and reduce-motion
  (including `prefers-reduced-motion`) are honored.

## RTL

- Arabic and Hebrew flip the interface (`dir=rtl`); layout uses
  logical properties only (`margin-inline-start`,
  `text-align: start`) — no physical left/right margins to break.
- Guard test checks the RTL flags and the absence of physical
  margins in the stylesheet.

## Focus is always visible and never lost

- Every focusable element (tile, tab, control, key, chip) gets a
  3 px outline — `outline: none` is banned by the guard test.
- Focus scrolls into the safe area (`scrollIntoView` nearest).
- If a re-render drops focus to `<body>`, the shell immediately
  refocuses the first element of the current view, so remote,
  gamepad and keyboard navigation never dead-ends.

## Honest status

Guards run in CI on every push. Real-TV overscan behavior,
720p/4K rendering and long-translation screens still need a
visual pass on hardware (Pi + TV) — listed in the hardware
validation roadmap.
