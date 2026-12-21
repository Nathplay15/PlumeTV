# Launcher personalization

Everything is in **Settings → Personalize** and persists across boots.

## App order (Fire TV-style)

- **Reorder apps** enters reorder mode on the home screen: the focused
  app shows its position (#1, #2, #3…), **Left/Right** moves it,
  **Enter** pins/unpins it, **Esc** finishes. The order is saved
  (`settings.appOrder`) and pinned apps always come first.
- Home rows are configurable (`settings.rows`): favorites, continue
  watching, recent, apps — in any order, any subset.

## Themes, tiles, widgets

- Themes: midnight, ocean, sunset, forest, mono (focus accent colors).
- Tile size: small / medium / large.
- Clock and weather can be shown or hidden on the home header.
- Interface zoom (80–150 %) lives in Accessibility.

## Wallpapers

- **Built-in gallery**: 8 gradient wallpapers, applied instantly,
  zero download — the Pi Zero-friendly default.
- **Online gallery (roadmap)**: search free-license sources —
  [Openverse](https://api.openverse.org/) (CC-licensed images) and
  Wikimedia Commons — preview, apply directly. Downloaded images go
  to a **local cache capped by size** (e.g. 50 MB, LRU eviction),
  resized to the display resolution once, so the shell never decodes
  a 20 MB photo at boot. Applying a searched image stores its URL in
  `settings.wallpaperUrl`; the cache makes it work offline afterwards.
- Only free-license sources are used, with attribution kept in the
  cache metadata. No wallpaper ever blocks boot: if the cached file
  is missing, the shell falls back to the built-in gradient.
