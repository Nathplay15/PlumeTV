#!/usr/bin/env bash
# Build a PlumeTV SD image with pi-gen.
# Usage: ./image/build.sh lite|full
set -euo pipefail

PROFILE="${1:-}"
case "$PROFILE" in
  lite|full) ;;
  *) echo "Usage: $0 lite|full" >&2; exit 2 ;;
esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${ROOT}/image/work-${PROFILE}"
PIGEN="${ROOT}/image/pi-gen"

if [ ! -d "$PIGEN" ]; then
  echo "Cloning pi-gen…"
  git clone --depth 1 https://github.com/RPi-Distro/pi-gen.git "$PIGEN"
fi

# PlumeTV stage: symlink so pi-gen sees it.
ln -sfn "${ROOT}/image/stage-plumetv" "${PIGEN}/stage-plumetv"

cp "${ROOT}/image/config-${PROFILE}" "${PIGEN}/config"
export WORK_DIR="${WORK}/work"
export DEPLOY_DIR="${WORK}/deploy"
export PLUMETV_PROFILE="$PROFILE"
mkdir -p "$WORK_DIR" "$DEPLOY_DIR"

echo "Building ${PROFILE} profile (may take 20 to 60 minutes)…"
cd "$PIGEN"
# pi-gen's build.sh needs root or Docker; CI uses Docker.
if [ "$(id -u)" -eq 0 ]; then
  ./build.sh
else
  ./build-docker.sh
fi

echo "Images produced in: ${DEPLOY_DIR}"
ls -lh "$DEPLOY_DIR" || true
