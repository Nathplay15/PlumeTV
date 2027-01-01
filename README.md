# PlumeTV 🪶📺

**A light TV system for Raspberry Pi, from the Pi Zero to the Pi 5.**

Plug a Pi into a TV, and nothing else: it starts on a full-screen
interface made for a remote, with live TV, your films, radio, photos and
an app store. The TV's remote, a phone or a Bluetooth remote drive it.

> ⚠️ **Barely tried on real hardware.** A real Pi 3 gave the first
> corrections (keyboard, Wi-Fi); Pi Zero, Pi 4 and Pi 5, boot, video,
> HDMI-CEC and sound still have to be proven model by model. The code
> is tested on computers and the images are built by CI. Use a spare
> card, and send a [report](docs/help.md) when something fails.

## Two interfaces, the same screens

| | Pi Zero, Zero 2 W, 3 | Pi 4, 5 |
|---|---|---|
| Image | `plumetv-lite` | `plumetv-full` |
| Interface | native, no browser | web, full screen |
| Live TV, Jellyfin, Plex, radio, YouTube, USB, photos | yes | yes |
| Spotify Connect, games of a PC (Moonlight) | not on the first Zero | yes |
| Netflix, Prime Video, Disney+, Crunchyroll | **no** (Prime/Crunchyroll in Kodi on Pi 3) | experimental native shell, SD |
| TF1+, M6+, Arte, Apple TV+, Crunchyroll, Prime Video… inside Kodi | Pi 3 only | not needed |
| Apps in the store | 28 to 50 | 236 |

Netflix and Disney+ cannot run on a Pi Zero or 3: see
[docs/compatibility.md](docs/compatibility.md).

## Try it on a computer

```bash
python3 tests/demo_server.py pi5     # http://localhost:8080
```

Arrows, Enter, Escape, F10 for the options of an item, or just type to
search. The network is a pretend one, so nothing real plays.

## Learn more

[Install](docs/installation.md) ·
[Features](docs/features.md) ·
[Remotes](docs/input.md) ·
[Store](docs/store.md) ·
[Updates](docs/ota.md) ·
[Languages](docs/i18n.md) ·
[Architecture](docs/architecture.md) ·
[Help](docs/help.md) ·
[Roadmap](docs/roadmap.md) ·
[Contributing](CONTRIBUTING.md)

```
system/    core service, both interfaces' logic, native interface
shell/     web interface, translations, fonts, icons, wallpapers
catalog/   apps and logos
systemd/   services          image/     SD image build
tests/     scripts/check.sh runs everything
```

## Licence

MIT, see [LICENSE](LICENSE). Logos belong to their owners:
[catalog/logos/README.md](catalog/logos/README.md).
