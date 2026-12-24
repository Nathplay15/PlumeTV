#!/usr/bin/env bash
# Check that everything the image stage copies exists, in one second
# instead of failing half an hour into a build. Usage: check-payload.sh DIR
set -euo pipefail
ROOT="$1"
missing=""
for file in VERSION shell/index.html shell/remote.html shell/keyboards.json \
    shell/countries.json shell/fonts/Outfit-latin.ttf shell/wallpaper/aurora.jpg \
    catalog/index.json catalog/descriptions.json catalog/logos/colours.json \
    system/core.py system/session.py system/native_ui.py system/ota.py system/overlay.py system/labwc/rc.xml \
    system/kodi_addon/addon.xml system/kodi_addon/service.py \
    system/webnav/manifest.json system/webnav/nav.js \
    tools/build_catalog_index.py \
    systemd/plumetv-core.service systemd/plumetv-shell.service \
    systemd/plumetv-health.service systemd/plumetv-cast.service \
    systemd/plumetv-airplay.service image/gamecontrollerdb.txt \
    image/files/99-plumetv-input.rules image/files/plumetv.tmpfiles \
    image/files/plumetvctl image/files/dnsmasq-setup.conf image/files/00-plumetv.preset image/files/chromium-policy.json; do
  [ -f "${ROOT}/${file}" ] || missing="${missing} ${file}"
done
if [ -n "$missing" ]; then
  echo "ERROR: missing under ${ROOT}:${missing}" >&2
  exit 1
fi
echo "Payload complete."
