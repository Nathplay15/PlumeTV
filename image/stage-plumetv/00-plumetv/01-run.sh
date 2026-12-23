#!/bin/bash -e
# Install PlumeTV into the image being built. The payload was copied
# to the pi-gen root by image/build.sh, two levels above this folder.
PROFILE="${PLUMETV_PROFILE:-lite}"
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
BOOT="${ROOTFS_DIR}/boot/firmware"

"${SRC}/image/check-payload.sh" "${SRC}"

# What an update replaces (system/ota.py, COMPONENTS).
for comp in shell catalog system tools systemd; do
  install -d "${ROOTFS_DIR}/opt/plumetv/${comp}"
  cp -r "${SRC}/${comp}/." "${ROOTFS_DIR}/opt/plumetv/${comp}/"
done
install -m 644 "${SRC}/VERSION" "${ROOTFS_DIR}/opt/plumetv/VERSION"
chown -R root:root "${ROOTFS_DIR}/opt/plumetv"
chmod -R u=rwX,go=rX "${ROOTFS_DIR}/opt/plumetv"

install -m 644 "${SRC}"/systemd/plumetv-*.service \
  "${ROOTFS_DIR}/etc/systemd/system/"
# The rescue copy: an update can never touch it.
install -D -m 644 "${SRC}/system/ota.py" \
  "${ROOTFS_DIR}/usr/lib/plumetv/ota.py"
install -D -m 644 "${SRC}/image/gamecontrollerdb.txt" \
  "${ROOTFS_DIR}/usr/share/plumetv/gamecontrollerdb.txt"
install -m 644 "${SRC}/image/files/99-plumetv-input.rules" \
  "${ROOTFS_DIR}/etc/udev/rules.d/99-plumetv-input.rules"
install -m 644 "${SRC}/image/files/plumetv.tmpfiles" \
  "${ROOTFS_DIR}/etc/tmpfiles.d/plumetv.conf"
install -D -m 644 "${SRC}/image/files/dnsmasq-setup.conf" \
  "${ROOTFS_DIR}/etc/NetworkManager/dnsmasq-shared.d/plumetv.conf"
install -D -m 644 "${SRC}/image/files/00-plumetv.preset" \
  "${ROOTFS_DIR}/usr/lib/systemd/system-preset/00-plumetv.preset"
# No bubble of the browser above the TV: a remote cannot close them.
install -D -m 644 "${SRC}/image/files/chromium-policy.json" \
  "${ROOTFS_DIR}/etc/chromium/policies/managed/plumetv.json"
install -m 755 "${SRC}/image/files/plumetvctl" \
  "${ROOTFS_DIR}/usr/local/bin/plumetvctl"
# The screen does not wait for the network (system/device.py).
install -D -m 644 /dev/null \
  "${ROOTFS_DIR}/etc/systemd/system/user@.service.d/10-login-barrier.conf"
# The keyboard shown above Debian apps uses the interface font.
install -D -m 644 -t "${ROOTFS_DIR}/usr/share/fonts/truetype/plumetv" \
  "${SRC}"/shell/fonts/Outfit-*.ttf
install -d "${ROOTFS_DIR}/var/lib/plumetv/ota"
if [ -f "${SRC}/image/files/update-pubkey.pem" ]; then
  install -D -m 644 "${SRC}/image/files/update-pubkey.pem" \
    "${ROOTFS_DIR}/etc/plumetv/update-pubkey.pem"
fi

# A TV shows no kernel text, no cursor and no rainbow square.
if ! grep -q vt.global_cursor_default "${BOOT}/cmdline.txt"; then
  sed -i 's/console=tty1/console=tty3/; s/$/ quiet loglevel=3 logo.nologo vt.global_cursor_default=0/' \
    "${BOOT}/cmdline.txt"
  printf '\n[all]\ndisable_splash=1\n' >> "${BOOT}/config.txt"
fi

if [ "$PROFILE" = "full" ]; then
  on_chroot <<'CHROOT'
apt-get install -y --no-install-recommends chromium
CHROOT
else
  # The video player of the small boards (system/vlc.py).
  on_chroot <<'CHROOT'
apt-get install -y --no-install-recommends vlc-bin vlc-plugin-base
CHROOT
fi

on_chroot <<'CHROOT'
set -e
# Nobody can log in until the owner decides it (docs/installation.md);
# sudo then asks for the password.
passwd -l plumetv
rm -f /etc/sudoers.d/010_*nopasswd
# Compilers, kernel headers and remote access to a desktop: 150 MB that
# a TV never uses, and that each update would download again.
unused=$(dpkg-query -W -f '${Package}\n' | grep -E \
  '^(linux-headers-.*|g(cc|\+\+)-[0-9]+-.*-linux-gnu.*|rpi-connect-lite)$' \
  || true)
if [ -n "$unused" ]; then
  # shellcheck disable=SC2086
  apt-get purge -y $unused
fi
for group in video render input audio; do
  adduser plumetv "$group"
done
systemctl enable plumetv-core plumetv-shell plumetv-health bluetooth \
  avahi-daemon
systemctl disable getty@tty1.service || true
# cloud-init is for servers: without a network it holds the first
# picture back for minutes. The wizard does its job.
install -d /etc/cloud
touch /etc/cloud/cloud-init.disabled
# The core installs Debian's corrections when nobody watches.
systemctl mask userconfig.service
systemctl mask apt-daily.timer apt-daily-upgrade.timer man-db.timer
# The receivers belong to PlumeTV and are switched on in Settings.
systemctl disable shairport-sync.service || true
systemctl mask shairport-sync.service
systemctl disable gmediarender.service || true
systemctl mask gmediarender.service
systemctl disable plumetv-cast plumetv-airplay || true
python3 -m compileall -q /opt/plumetv/system
CHROOT
