# Contributing to PlumeTV

Thanks for your interest! PlumeTV is a young project: the most useful
contributions are real-hardware tests, catalog apps and translations.

## Proposing a catalog app

1. Create `catalog/apps/<id>.json` following the schema
   `catalog/schema/app-manifest.schema.json` (see [docs/store.md](docs/store.md)).
2. Run `python3 tools/validate_catalog.py` — it must pass.
3. Open a pull request. Every app is reviewed before publishing.

Non-negotiable rules:

- **Never promise what the hardware cannot do.** A web app never targets
  Pi Zero/Pi 3; Netflix/Prime Video are never advertised in HD
  (see [docs/compatibility.md](docs/compatibility.md)).
- Minimal permissions: declare only what is needed.
- No DRM circumvention, no preconfigured pirated content
  (IPTV playlists are provided by the user).

## Translations

The interface has 29 languages, 23 of them incomplete. See
[docs/i18n.md](docs/i18n.md): one JSON file per language, validated by
`python3 tools/validate_i18n.py`. Native-speaker corrections welcome.

## Real-hardware testing

This is the number one need: Pi Zero, Pi 3, Pi 4, Pi 5. Open an issue
with the exact model, the image tested, what works and what breaks
(boot, smoothness, video decoding, HDMI-CEC, Wi-Fi).

## Code

- Interface: `shell/` (web, dependency-free) and `system/native_ui.py`
  (light profile). Screens are described once, in `system/`.
- Repository language is English: code, comments, docs, commits.
  Only interface translations are multilingual.
- Before pushing: `./scripts/check.sh` must be green.
