#!/bin/bash -e
# Install the PlumeTV interface, catalog and systemd services into the
# image rootfs being built.
# PLUMETV_PROFILE is "lite" or "full" (default: lite, the safest).

PROFILE="${PLUMETV_PROFILE:-lite}"
SRC="$(cd "$(dirname "$0")/../../.." && pwd)"

install -d "${ROOTFS_DIR}/opt/plumetv/shell" "${ROOTFS_DIR}/opt/plumetv/catalog"
cp -r "${SRC}/shell/." "${ROOTFS_DIR}/opt/plumetv/shell/"
cp -r "${SRC}/catalog/." "${ROOTFS_DIR}/opt/plumetv/catalog/"

install -m 644 "${SRC}/systemd/plumetv-shell.service" \
  "${ROOTFS_DIR}/etc/systemd/system/plumetv-shell.service"
install -m 644 "${SRC}/systemd/plumetv-firstboot.service" \
  "${ROOTFS_DIR}/etc/systemd/system/plumetv-firstboot.service"

# Input: udev rules for gamepads/arcade sticks/keyboards/mice and the
# SDL gamecontrollerdb used to normalize pad mappings (docs/input.md).
install -d "${ROOTFS_DIR}/etc/udev/rules.d"
install -m 644 "${SRC}/image/stage-plumetv/00-plumetv/99-plumetv-input.rules" \
  "${ROOTFS_DIR}/etc/udev/rules.d/99-plumetv-input.rules"
install -m 644 "${SRC}/image/gamecontrollerdb.txt" \
  "${ROOTFS_DIR}/opt/plumetv/gamecontrollerdb.txt"

# Full profile only: kiosk browser for web apps.
# Never on Pi Zero/Pi 3: 512 MB-1 GB RAM is not enough.
if [ "$PROFILE" = "full" ]; then
  on_chroot <<'CHROOT'
apt-get update
apt-get install -y --no-install-recommends chromium
# Full profile input extras: DKMS so xpadneo (Xbox Bluetooth, full
# rumble/battery) and xone (Xbox One/Series USB dongle) can be built
# against the running kernel. They are out-of-tree drivers, not in
# Debian, so they are fetched/built as a documented post-install step
# (docs/input.md) instead of being baked in blind. The light profile
# keeps the in-kernel drivers only: xpad, hid-playstation,
# hid-nintendo, hid-generic + BlueZ — wired pads and Bluetooth
# pairing already work on Pi Zero.
apt-get install -y --no-install-recommends dkms
CHROOT
fi

on_chroot <<'CHROOT'
systemctl enable plumetv-shell.service
systemctl enable plumetv-firstboot.service
systemctl enable bluetooth.service
CHROOT
