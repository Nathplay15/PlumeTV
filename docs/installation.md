# Installation

> Not yet validated on a real Raspberry Pi. Use a spare card.

| Your Pi | Image |
|---|---|
| Zero, Zero W, Zero 2 W, 3 | `plumetv-lite` |
| 4, 5 | `plumetv-full` |

1. Take the image from the releases, or from a run of **Build SD
   images** in the Actions tab.
2. Write it on a card (8 GB or more) with
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/), "Use
   custom image". Do not apply Imager's own settings.
3. Card, HDMI, then power. The first start enlarges the card and takes
   longer.

## Console access

No password works on a new image, and SSH is off. To open it, mount the
card's second partition on a Linux computer and set one:

```bash
sudo chroot /mnt passwd plumetv
```

(On a computer that is not a Pi this needs `qemu-user-static`.) Then
Ctrl+Alt+F2 on the box gives a console, and
`sudo systemctl enable --now ssh` opens SSH.

## Build an image

```bash
./image/build.sh lite    # or full; Linux, about 45 minutes
```

`PLUMETV_BUILD_MODE=direct|docker` chooses where pi-gen runs.

## Without a Pi

```bash
python3 tests/demo_server.py pi5     # then http://localhost:8080
```
