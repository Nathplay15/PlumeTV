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

# PlumeTV stage: copy (not symlink) so it is inside pi-gen's Docker
# build context; a symlink to an absolute host path is dangling in
# the container. The stage script resolves the payload relative to
# the pi-gen root, so copy the payload there too (~2 MB).
rm -rf "${PIGEN}/stage-plumetv"
cp -a "${ROOT}/image/stage-plumetv" "${PIGEN}/stage-plumetv"
for comp in shell catalog apps system tools systemd; do
  rm -rf "${PIGEN:?}/${comp}"
  cp -a "${ROOT}/${comp}" "${PIGEN}/${comp}"
done
cp "${ROOT}/VERSION" "${PIGEN}/VERSION"
mkdir -p "${PIGEN}/image/stage-plumetv/00-plumetv"
cp "${ROOT}/image/gamecontrollerdb.txt" "${PIGEN}/image/gamecontrollerdb.txt"
cp "${ROOT}/image/stage-plumetv/00-plumetv/99-plumetv-input.rules" \
  "${PIGEN}/image/stage-plumetv/00-plumetv/99-plumetv-input.rules"

cp "${ROOT}/image/config-${PROFILE}" "${PIGEN}/config"
# The profile must reach the stage inside the Docker container, where
# host environment variables are not forwarded; pi-gen sources config.
printf '\nPLUMETV_PROFILE="%s"\nexport PLUMETV_PROFILE\n' "$PROFILE" \
  >> "${PIGEN}/config"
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
  # On GitHub Actions the default Docker bridge network has no working
  # DNS (apt in pi-gen's Dockerfile fails with "Temporary failure
  # resolving 'deb.debian.org'"). Use host networking for both the
  # image build and the build container, with a bounded retry on the
  # image build. Local builds keep pi-gen's default networking.
  if [ "${CI:-}" = "true" ] || [ "${PLUMETV_DOCKER_NETWORK_HOST:-}" = "1" ]; then
    python3 - "${PIGEN}/build-docker.sh" <<'PYEOF'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
text = path.read_text()
marker = "# PlumeTV CI patch: host networking"
if marker in text:
    sys.exit(0)
old = ('${DOCKER} build ${PLATFORM:+--platform "${PLATFORM}"} '
       '--build-arg BASE_IMAGE=${BASE_IMAGE} -t pi-gen "${DIR}"')
new = marker + """ + bounded retry (DNS on CI runners)
for attempt in 1 2 3; do
  if ${DOCKER} build --network=host ${PLATFORM:+--platform "${PLATFORM}"} --build-arg BASE_IMAGE=${BASE_IMAGE} -t pi-gen "${DIR}"; then
    break
  fi
  if [ "${attempt}" -eq 3 ]; then
    echo "docker build failed after 3 attempts" >&2
    exit 1
  fi
  echo "docker build failed (attempt ${attempt}/3), retrying in 10s..." >&2
  sleep 10
done"""
if old not in text:
    sys.exit("pi-gen build-docker.sh changed upstream; "
             "cannot apply the host-networking patch")
path.write_text(text.replace(old, new, 1))
print("Patched pi-gen build-docker.sh: docker build --network=host")
PYEOF
    export PIGEN_DOCKER_OPTS="--network=host ${PIGEN_DOCKER_OPTS:-}"
  fi
  ./build-docker.sh
  # pi-gen's Docker path copies results to ./deploy in the pi-gen tree,
  # ignoring DEPLOY_DIR; move them where callers (CI) expect them.
  if [ -d "${PIGEN}/deploy" ]; then
    cp -a "${PIGEN}/deploy/." "${DEPLOY_DIR}/"
  fi
fi

echo "Images produced in: ${DEPLOY_DIR}"
ls -lh "$DEPLOY_DIR" || true
