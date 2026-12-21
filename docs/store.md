# PlumeTV app store

## Principle

The store is based on a **Git catalog**: the `catalog/` folder in this
repository. Every app is described by a JSON manifest in `catalog/apps/`,
validated automatically against the schema
`catalog/schema/app-manifest.schema.json`.

The store built into the interface:

1. reads the catalog (local, or updated online);
2. **filters by Pi model** — a Pi Zero never sees a Pi 4/5 web app;
3. installs in one click, no terminal;
4. applies the permissions declared in the manifest.

## The three app types

| Type | For whom | Installation |
|---|---|---|
| `native` | Everyone, Pi Zero included | Lightweight PlumeTV package, no browser |
| `web` | Pi 4/5 only | Full-screen kiosk website, dedicated tile |
| `debian` | Per manifest | Standard Debian package via apt |

## Manifest format

```json
{
  "id": "iptv",
  "name": "IPTV",
  "description": "TV channels from M3U playlists with EPG program guide.",
  "icon": "📡",
  "type": "native",
  "models": ["zero", "zero2", "pi3", "pi4", "pi5"],
  "install": { "method": "plumetv-package", "package": "plumetv-iptv" },
  "permissions": ["network", "files"],
  "version": "0.1.0"
}
```

Required fields: `id`, `name`, `description`, `type`, `models`,
`install`, `permissions`, `version`. The full schema lives in
`catalog/schema/app-manifest.schema.json`, and
`tools/validate_catalog.py` checks every manifest (CI included) —
including the rule that a `web` app can never target the light profile.

## Permissions

Declared in the manifest, shown before installation:

- `network` — Internet/local network access;
- `files` — access to user files (media, M3U playlists);
- `none` — no particular permission.

Effective isolation (restricted systemd units) is on the roadmap;
permissions are mandatory in the manifest from now on so the catalog
is ready.

## Signing and trust

Goal: signed packages, catalog reviewed before publishing. Until signing
is effective, the rule is simple: **no app enters the catalog without
review** (pull request approved by the maintainer).

## Proposing an app

See [CONTRIBUTING.md](../CONTRIBUTING.md): add your manifest to
`catalog/apps/`, run `python3 tools/validate_catalog.py`, open a pull
request. Never promise in the description what the hardware cannot do
(see the compatibility matrix).
