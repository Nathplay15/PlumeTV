#!/bin/bash -e
# Install the PlumeTV interface, catalog and systemd services into the
# image rootfs being built.
# PLUMETV_PROFILE is "lite" or "full" (default: lite, the safest).

PROFILE="${PLUMETV_PROFILE:-lite}"
# This script runs from the copy inside pi-gen:
#   <pi-gen>/stage-plumetv/00-plumetv/01-run.sh
# and image/build.sh copies the payload to the pi-gen root
# (shell/ catalog/ apps/ system/ tools/ systemd/ VERSION, plus
# image/gamecontrollerdb.txt and the udev rules under image/).
# So the payload root is two levels up, not three: three levels
# lands in the repository's image/ directory, where shell/ does
# not exist (CI run 50851401437 failed on exactly that, 32
# minutes into the build).
SRC="$(cd "$(dirname "$0")/../.." && pwd)"

# Fail in seconds, naming every missing source, instead of dying
# on the first cp after pi-gen has built the earlier stages.
# Keep this list in sync with the copies below and with the
# preflight in image/build.sh.
missing=""
for comp in shell catalog apps system tools; do
  [ -d "${SRC}/${comp}" ] || missing="${missing} ${comp}/"
done
for file in VERSION \
    systemd/plumetv-shell.service \
    systemd/plumetv-firstboot.service \
    systemd/plumetv-ota-check.service \
    systemd/plumetv-ota-check.timer \
    systemd/plumetv-health.service \
    systemd/plumetv-cast.service \
    systemd/plumetv-airplay.service \
    image/stage-plumetv/00-plumetv/99-plumetv-input.rules \
    image/gamecontrollerdb.txt; do
  [ -f "${SRC}/${file}" ] || missing="${missing} ${file}"
done
if [ -n "$missing" ]; then
  echo "ERROR: payload sources missing under ${SRC}:${missing}" >&2
  echo "image/build.sh copies the payload to the pi-gen root;" >&2
  echo "check its copy step and this script's SRC resolution." >&2
  exit 1
fi

# OTA bundle layout: shell/catalog/apps/system/tools + VERSION are
# replaced atomically by system/ota.py with backup + rollback.
for comp in shell catalog apps system tools; do
  install -d "${ROOTFS_DIR}/opt/plumetv/${comp}"
  cp -r "${SRC}/${comp}/." "${ROOTFS_DIR}/opt/plumetv/${comp}/"
done
install -m 644 "${SRC}/VERSION" "${ROOTFS_DIR}/opt/plumetv/VERSION"
install -d "${ROOTFS_DIR}/var/lib/plumetv/ota" "${ROOTFS_DIR}/var/lib/plumetv/apps"

install -m 644 "${SRC}/systemd/plumetv-shell.service" \
  "${ROOTFS_DIR}/etc/systemd/system/plumetv-shell.service"
install -m 644 "${SRC}/systemd/plumetv-firstboot.service" \
  "${ROOTFS_DIR}/etc/systemd/system/plumetv-firstboot.service"
for unit in plumetv-ota-check.service plumetv-ota-check.timer \
            plumetv-health.service plumetv-cast.service \
            plumetv-airplay.service; do
  install -m 644 "${SRC}/systemd/${unit}" \
    "${ROOTFS_DIR}/etc/systemd/system/${unit}"
done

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
# AirPlay video receiver when the Debian archive provides it
# (full profile only; never blocks the build when absent).
apt-get install -y --no-install-recommends uxplay || true
CHROOT
fi

on_chroot <<'CHROOT'
systemctl enable plumetv-shell.service
systemctl enable plumetv-firstboot.service
systemctl enable bluetooth.service
systemctl enable plumetv-ota-check.timer
systemctl enable plumetv-health.service
systemctl enable plumetv-cast.service
systemctl enable plumetv-airplay.service
CHROOT
