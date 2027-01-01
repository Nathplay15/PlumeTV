# Store

One JSON file per app in `catalog/apps/`, checked by
`tools/validate_catalog.py`; `tools/build_catalog_index.py` makes the
index the box reads. 247 apps, of which 190 are websites and 12 run in Kodi. The store
only shows what the current Pi can run, and puts the services of your
country first without hiding the others.

| Type | What installing does |
|---|---|
| `native` | adds a built-in app to the home |
| `web` (Pi 4/5) | adds the site, with its own browser profile |
| `debian` | `apt-get install` of the Debian package |
| `kodi` | Kodi, then at the first start the add-on, from Kodi's repository |

Removing an app removes its package or its browser profile.

## Manifest

Required: `id, name, description, type, models, install, permissions,
version, size_kb, category, license, source`. Optional: `countries`,
`languages`. Schema: `catalog/schema/app-manifest.schema.json`.

Useful in `install`:

- `command`: how to start a Debian program, when it is not its name;
- `search`: address of the search page of a website, with `{q}`;
- `source`: packages of another publisher, `system/files/<name>.sources`;
- `launch`: `gui` or `terminal`;
- `input`: `pointer` when the arrows must move a mouse, or `keys`;
- `remote`: keys this program expects, `{"back": "alt+left"}`;
- `addon`, `page`: the Kodi add-on, and the page of it to open;
- `archives`: `url` and `sha256` of an add-on Kodi's repository lacks;
- `sign_in`: its sign-in page, and the file it writes once done;
- `account`: its settings for the user name and password, typed in
  PlumeTV;
- `sd`: protected videos, limited to standard definition;
- `ask_url`: the address is the user's own server.

`permissions` inform the user. Web apps are confined by the browser and
everything runs without root, but Debian programs are **not** sandboxed
from each other.

## Logos

In `catalog/logos/`, made by `tools/build_logos.py`; origin and
licences in its [README](../catalog/logos/README.md). A service without
a file there shows its site's own icon, or its name.

## Rules

No DRM or geographic circumvention, no pirated content, no ROMs, no
promise the hardware cannot keep.
