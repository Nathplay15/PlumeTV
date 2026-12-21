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

# Full profile only: kiosk browser for web apps.
# Never on Pi Zero/Pi 3: 512 MB-1 GB RAM is not enough.
if [ "$PROFILE" = "full" ]; then
  on_chroot <<'CHROOT'
apt-get update
apt-get install -y --no-install-recommends chromium
CHROOT
fi

on_chroot <<'CHROOT'
systemctl enable plumetv-shell.service
systemctl enable plumetv-firstboot.service
CHROOT
