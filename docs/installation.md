# Installation and image builds

> ⚠️ PlumeTV images have not yet been validated on real hardware.
> This page describes the planned build chain and its status.

## Pick your image

| Your Pi | Image |
|---|---|
| Pi Zero, Pi Zero W, Pi Zero 2 W, Pi 3 | `plumetv-lite` |
| Pi 4, Pi 5 | `plumetv-full` |

## Flashing (once images are published)

1. Download your profile's image from the GitHub releases.
2. Flash it to a microSD card (8 GB minimum) with
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/) or `dd`.
3. Insert the card, plug in HDMI, then power.
4. The first-boot wizard sets language, Wi-Fi/Ethernet and timezone,
   using the remote.

## Building an image yourself

Requirements: a Linux machine (or pi-gen's Docker container).

```bash
# Light profile (Pi Zero / Pi 3)
./image/build.sh lite

# Full profile (Pi 4 / Pi 5)
./image/build.sh full
```

The script clones pi-gen if needed, applies the profile configuration
(`image/config-lite` or `image/config-full`) and the PlumeTV stage
(`image/stage-plumetv/`), which installs the interface, systemd
services, fonts and catalog.

Build modes (`PLUMETV_BUILD_MODE=auto|direct|docker`, default `auto`):

- **direct**: pi-gen runs on the machine itself as root (via `sudo`),
  with its host dependencies installed by apt in CI
  (`qemu-user-static` + binfmt for armhf emulation, loop devices for
  the image export). This is what GitHub Actions uses: the runner's
  Docker network could not resolve Debian mirrors during the build,
  while the host network works.
- **docker**: pi-gen's `build-docker.sh`, kept for local machines.
- **auto**: direct in CI or when already root, docker otherwise.

GitHub Actions CI (`.github/workflows/build-images.yml`) builds both
profiles in direct mode and publishes images as artifacts (and as
release assets on version tags); official releases will come after
real-hardware validation.

## Trying without a Pi

The interface prototype runs in a browser:

```bash
cd shell && python3 -m http.server 8080
# http://localhost:8080 — arrow keys, Enter, Esc
# ?model=pi5 for the full profile, ?lang=ar for Arabic (RTL)
```
