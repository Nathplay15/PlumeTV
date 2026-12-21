#!/usr/bin/env bash
# Build a PlumeTV SD image with pi-gen.
# Usage: ./image/build.sh lite|full
#
# Build modes (PLUMETV_BUILD_MODE=auto|direct|docker, default auto):
#   direct  pi-gen runs on this machine as root (via sudo when needed).
#           This is what CI uses: the GitHub Actions runner has working
#           host DNS, passwordless sudo, binfmt_misc and loop devices,
#           while its Docker bridge network could not resolve
#           deb.debian.org even with --network=host (run 50843093005),
#           so Docker is out of the CI path entirely.
#   docker  pi-gen's build-docker.sh; kept for local machines where
#           installing pi-gen's host dependencies is not wanted.
#   auto    direct in CI or when already root, docker otherwise.
set -euo pipefail

PROFILE="${1:-}"
case "$PROFILE" in
  lite|full) ;;
  *) echo "Usage: $0 lite|full" >&2; exit 2 ;;
esac

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${ROOT}/image/work-${PROFILE}"
PIGEN="${ROOT}/image/pi-gen"

MODE="${PLUMETV_BUILD_MODE:-auto}"
if [ "$MODE" = "auto" ]; then
  if [ "${CI:-}" = "true" ] || [ "$(id -u)" -eq 0 ]; then
    MODE="direct"
  else
    MODE="docker"
  fi
fi
case "$MODE" in
  direct|docker) ;;
  *) echo "Invalid PLUMETV_BUILD_MODE: $MODE (auto|direct|docker)" >&2; exit 2 ;;
esac
echo "Build mode: ${MODE} (profile: ${PROFILE})"

if [ ! -d "$PIGEN" ]; then
  echo "Cloning pi-gen…"
  git clone --depth 1 https://github.com/RPi-Distro/pi-gen.git "$PIGEN"
fi

# PlumeTV stage: copy (not symlink) so it is inside pi-gen's tree in
# both modes; a symlink to an absolute host path would dangle in the
# Docker container. The stage script resolves the payload relative to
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

# pi-gen only runs stage scripts that are executable, and snapshot
# pushes strip executable bits: restore them on the copies.
chmod +x "${PIGEN}/stage-plumetv/prerun.sh" \
  "${PIGEN}/stage-plumetv/00-plumetv/01-run.sh"

# Preflight: every source stage-plumetv/00-plumetv/01-run.sh reads
# must exist in the copied pi-gen tree, checked now, in seconds.
# CI run 50851401437 built for 32 minutes before 01-run.sh died
# copying from a payload path that did not exist; a missing or
# mis-copied source must never cost a full stage build again.
# Keep this list in sync with 01-run.sh (which re-checks at stage
# time, resolving the same payload root relative to itself).
echo "Preflight: checking stage payload sources in ${PIGEN}…"
MISSING_SOURCES=""
for comp in shell catalog apps system tools; do
  [ -d "${PIGEN}/${comp}" ] || MISSING_SOURCES="${MISSING_SOURCES} ${comp}/"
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
    image/gamecontrollerdb.txt \
    stage-plumetv/prerun.sh \
    stage-plumetv/00-plumetv/01-run.sh \
    stage-plumetv/00-plumetv/00-packages \
    stage-plumetv/EXPORT_IMAGE; do
  [ -f "${PIGEN}/${file}" ] || MISSING_SOURCES="${MISSING_SOURCES} ${file}"
done
if [ -n "$MISSING_SOURCES" ]; then
  echo "ERROR: payload sources missing in copied tree:${MISSING_SOURCES}" >&2
  echo "01-run.sh resolves its payload root as the pi-gen root" >&2
  echo "(two levels above stage-plumetv/00-plumetv/); check the" >&2
  echo "copy step above and the repository layout." >&2
  exit 1
fi
echo "Preflight OK: all stage payload sources present."

# pi-gen exports an image for every stage carrying EXPORT_IMAGE and no
# SKIP_IMAGES. stage2 ships EXPORT_IMAGE upstream, so without this the
# exported rootfs would be stage2's, without PlumeTV in it. The
# PlumeTV stage carries its own EXPORT_IMAGE; silence stage2's.
touch "${PIGEN}/stage2/SKIP_IMAGES"
rm -f "${PIGEN}/stage-plumetv/SKIP_IMAGES"

# Working DNS inside the build chroot, independent of how the host or
# container network is set up: debootstrap copies the host
# resolv.conf (often a systemd-resolved stub) into the rootfs, which
# is exactly what failed in CI. Public resolvers + ForceIPv4 make
# every apt run in the chroot deterministic. This only affects the
# build: export-image installs its own resolv.conf, and the running
# system gets DNS from DHCP/NetworkManager as usual.
python3 - "${PIGEN}/stage0/00-configure-apt/00-run.sh" <<'PYEOF'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
text = path.read_text()
marker = "# PlumeTV patch: chroot DNS"
if marker in text:
    sys.exit(0)
block = marker + """
rm -f "${ROOTFS_DIR}/etc/resolv.conf"
printf 'nameserver 1.1.1.1\\nnameserver 8.8.8.8\\n' \\
  > "${ROOTFS_DIR}/etc/resolv.conf"
printf 'Acquire::ForceIPv4 "true";\\n' \\
  > "${ROOTFS_DIR}/etc/apt/apt.conf.d/99plumetv-force-ipv4"
"""
lines = text.splitlines(keepends=True)
if not lines or not lines[0].startswith("#!"):
    sys.exit("pi-gen stage0 apt script changed upstream; "
             "cannot apply the chroot DNS patch")
path.write_text(lines[0] + block + "".join(lines[1:]))
print("Patched pi-gen stage0: public DNS + ForceIPv4 in build chroot")
PYEOF

cp "${ROOT}/image/config-${PROFILE}" "${PIGEN}/config"
# The profile must reach the stage even where host environment
# variables are not forwarded (Docker); pi-gen sources config.
# FIRST_USER_NAME keeps pi-gen's default "pi" with no password: the
# first-boot rename/password wizard stays in charge, so no
# FIRST_USER_PASS and no DISABLE_FIRST_BOOT_USER_RENAME are needed
# (pi-gen only requires a password when the rename is disabled).
printf '\nPLUMETV_PROFILE="%s"\nexport PLUMETV_PROFILE\n' "$PROFILE" \
  >> "${PIGEN}/config"
export WORK_DIR="${WORK}/work"
export DEPLOY_DIR="${WORK}/deploy"
export PLUMETV_PROFILE="$PROFILE"
mkdir -p "$WORK_DIR" "$DEPLOY_DIR"

echo "Building ${PROFILE} profile (may take 20 to 60 minutes)…"
df -h "$ROOT" | tail -1 || true
cd "$PIGEN"

if [ "$MODE" = "direct" ]; then
  SUDO=""
  if [ "$(id -u)" -ne 0 ]; then
    if ! command -v sudo >/dev/null 2>&1; then
      echo "Direct mode needs root or sudo (pi-gen requirement)." >&2
      exit 1
    fi
    SUDO="sudo"
  fi

  # Host dependencies from pi-gen's README/depends, plus the extras
  # its Dockerfile installs (fdisk, udev for udevadm, ca-certificates)
  # and bmap-tools (optional .bmap output). The qemu package is
  # detected separately below: its name changed across releases.
  # Required host packages. Every name is pre-checked against the
  # apt indexes after "apt-get update" (see below): a renamed or
  # dropped package must fail loudly by name in the CI log, not as
  # a bare apt exit code 100. bmap-tools is optional (only produces
  # .bmap files) and is handled separately.
  HOST_PACKAGES="coreutils quilt parted binfmt-support
    debootstrap zerofree zip dosfstools e2fsprogs libcap2-bin grep
    rsync xz-utils file git curl bc gpg pigz xxd arch-test kmod
    fdisk udev ca-certificates util-linux mount"
  if [ "${CI:-}" = "true" ] || [ "${PLUMETV_INSTALL_HOST_DEPS:-}" = "1" ]; then
    echo "Installing pi-gen host dependencies…"
    # Full apt output, traced: CI run 50846948258 failed here with
    # exit code 100 and no visible apt output (-qq), so the faulty
    # package could not be identified from the log.
    set -x
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get update
    set +x
    # Candidate version of a package, empty when it has none.
    # apt-cache policy exits 100 for unknown/virtual-only names on
    # recent apt (CI run 50849351192: silent exit 100 right after
    # apt-get update); with pipefail that failure propagated
    # through the command substitution and set -e killed the
    # script before any diagnostic could name the package.
    # The "|| true" makes "no candidate" a value, not a death.
    apt_candidate() {
      local version
      version="$(apt-cache policy "$1" 2>/dev/null \
        | awk '/Candidate:/ {print $2; exit}' || true)"
      printf '%s' "$version"
    }
    # qemu user-mode emulation, package layout by release:
    #   - Recent Debian/Ubuntu (qemu >= 10): qemu-user-static was
    #     removed and is only a virtual package provided by
    #     qemu-user-binfmt ("has no installation candidate" in CI
    #     run 50845872528). qemu-user ships the statically linked
    #     emulators as plain "qemu-arm" (no -static suffix);
    #     qemu-user-binfmt contains no binaries, only binfmt.d
    #     registration links, and registers the interpreter with
    #     the fix-binary (F) flag, which is what makes it work
    #     inside pi-gen's chroots.
    #   - Older releases: qemu-user-static is a real package
    #     shipping "qemu-arm-static", registered via
    #     binfmt-support/update-binfmts, also with fix-binary.
    #   - Ubuntu HWE stack: qemu-user-binfmt-hwe is the same
    #     registration package under the -hwe suffix.
    # Pick the first candidate apt can actually install.
    QEMU_PACKAGE=""
    for candidate in qemu-user-binfmt qemu-user-static \
        qemu-user-binfmt-hwe; do
      candidate_version="$(apt_candidate "$candidate")"
      echo "  ${candidate}: candidate ${candidate_version:-none}"
      if [ -n "$candidate_version" ] \
          && [ "$candidate_version" != "(none)" ]; then
        QEMU_PACKAGE="$candidate"
        break
      fi
    done
    if [ -z "$QEMU_PACKAGE" ]; then
      echo "No installable qemu user-mode package found" >&2
      echo "(tried qemu-user-binfmt, qemu-user-static," >&2
      echo "qemu-user-binfmt-hwe)." >&2
      exit 1
    fi
    echo "qemu user-mode package: ${QEMU_PACKAGE}"
    # Pre-check every package before installing: name any package
    # with no installation candidate (renamed/removed in this
    # Ubuntu release, or a missing apt component) instead of
    # letting apt-get install die with an unexplained exit 100.
    MISSING_PACKAGES=""
    # shellcheck disable=SC2086 # package list is intentionally split
    for package in $HOST_PACKAGES "$QEMU_PACKAGE"; do
      candidate_version="$(apt_candidate "$package")"
      echo "  ${package}: candidate ${candidate_version:-none}"
      if [ -z "$candidate_version" ] \
          || [ "$candidate_version" = "(none)" ]; then
        MISSING_PACKAGES="${MISSING_PACKAGES} ${package}"
      fi
    done
    if [ -n "$MISSING_PACKAGES" ]; then
      echo "ERROR: no installation candidate for:${MISSING_PACKAGES}" >&2
      echo "The package was renamed/removed in this release or" >&2
      echo "its apt component (main/universe) is not enabled." >&2
      echo "Enabled apt sources:" >&2
      grep -rh '^deb ' /etc/apt/sources.list \
        /etc/apt/sources.list.d/ 2>/dev/null >&2 || true
      exit 1
    fi
    # bmap-tools only adds optional .bmap output; skip it with a
    # warning where the release no longer ships it.
    OPTIONAL_PACKAGES=""
    bmap_candidate="$(apt_candidate bmap-tools)"
    if [ -n "$bmap_candidate" ] && [ "$bmap_candidate" != "(none)" ]; then
      OPTIONAL_PACKAGES="bmap-tools"
    else
      echo "WARNING: bmap-tools has no candidate; skipping it" >&2
      echo "(only optional .bmap output is lost)." >&2
    fi
    set -x
    # shellcheck disable=SC2086 # package lists are intentionally split
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y \
      --no-install-recommends $HOST_PACKAGES "$QEMU_PACKAGE" \
      $OPTIONAL_PACKAGES
    set +x
  fi

  # pi-gen's depends check hashes "qemu-arm". Bridge that name to
  # whichever binary this release ships: qemu-arm-static (old
  # qemu-user-static) or the binfmt interpreter wrapper
  # /usr/libexec/qemu-binfmt/arm-binfmt-P (recent qemu-user, when
  # qemu-arm itself is not on PATH).
  if ! command -v qemu-arm >/dev/null 2>&1; then
    if command -v qemu-arm-static >/dev/null 2>&1; then
      $SUDO ln -sf "$(command -v qemu-arm-static)" \
        /usr/local/bin/qemu-arm
    elif [ -x /usr/libexec/qemu-binfmt/arm-binfmt-P ]; then
      $SUDO ln -sf /usr/libexec/qemu-binfmt/arm-binfmt-P \
        /usr/local/bin/qemu-arm
    fi
  fi

  # debootstrap needs a script named after the release; older host
  # debootstrap packages predate trixie. The sid script is generic.
  if [ ! -e /usr/share/debootstrap/scripts/trixie ] \
      && [ -e /usr/share/debootstrap/scripts/sid ]; then
    echo "Adding debootstrap trixie script (symlink to sid)…"
    $SUDO ln -s sid /usr/share/debootstrap/scripts/trixie
  fi

  # armhf emulation: binfmt_misc must be mounted and qemu-arm
  # registered with the fix-binary (F) flag, or every chroot fails.
  # Prove it the same way pi-gen does (arch-test in an empty chroot)
  # before starting a build that would die minutes in.
  case "$(uname -m)" in
    aarch64|arm*) ;;
    *)
      $SUDO modprobe binfmt_misc 2>/dev/null || true
      if ! grep -q '/proc/sys/fs/binfmt_misc' /proc/mounts; then
        $SUDO mount -t binfmt_misc binfmt_misc \
          /proc/sys/fs/binfmt_misc 2>/dev/null || true
      fi
      # Apply the packaged registration, whichever mechanism this
      # release uses: update-binfmts (binfmt-support, old
      # qemu-user-static) and/or systemd-binfmt reading
      # /usr/lib/binfmt.d (recent qemu-user-binfmt; the binary also
      # works standalone where systemd is not PID 1, as in CI).
      if command -v update-binfmts >/dev/null 2>&1; then
        $SUDO update-binfmts --enable qemu-arm 2>/dev/null || true
        $SUDO update-binfmts --import qemu-arm 2>/dev/null || true
      fi
      for systemd_binfmt in /usr/lib/systemd/systemd-binfmt \
          /lib/systemd/systemd-binfmt; do
        if [ -x "$systemd_binfmt" ]; then
          $SUDO "$systemd_binfmt" 2>/dev/null || true
          break
        fi
      done
      # The registration must carry the fix-binary (F) flag: the
      # kernel then holds the interpreter open from registration
      # time, so armhf binaries run inside pi-gen's chroots where
      # the interpreter path does not exist. arch-test in an empty
      # chroot below is the proof; show the entry either way.
      echo "binfmt_misc qemu-arm registration:"
      cat /proc/sys/fs/binfmt_misc/qemu-arm 2>/dev/null || \
        echo "(no qemu-arm entry)"
      ARCH_TEST_DIR="$(mktemp -d)"
      if ! $SUDO arch-test -c "$ARCH_TEST_DIR" armhf; then
        echo "armhf emulation does not work in a chroot." >&2
        echo "binfmt_misc entries:" >&2
        ls /proc/sys/fs/binfmt_misc/ >&2 2>/dev/null || true
        $SUDO rm -rf "$ARCH_TEST_DIR"
        exit 1
      fi
      $SUDO rm -rf "$ARCH_TEST_DIR"
      echo "armhf emulation OK (arch-test in empty chroot)."
      ;;
  esac

  # Loop devices are needed by export-image (losetup --partscan).
  if ! $SUDO losetup -f >/dev/null 2>&1; then
    echo "No loop device available; export-image would fail." >&2
    exit 1
  fi

  # sudo strips the environment: pass everything pi-gen needs
  # explicitly. GIT_HASH avoids root's git refusing the user-owned
  # pi-gen clone ("dubious ownership"). CLEAN=1: never reuse a stale
  # rootfs from a previous profile or run.
  GIT_HASH="$(git -C "$PIGEN" rev-parse HEAD)"
  # shellcheck disable=SC2086 # $SUDO is empty or a single word
  $SUDO env \
    WORK_DIR="$WORK_DIR" \
    DEPLOY_DIR="$DEPLOY_DIR" \
    PLUMETV_PROFILE="$PROFILE" \
    CLEAN=1 \
    GIT_HASH="$GIT_HASH" \
    ./build.sh

  # Images are written as root; hand them back to the invoking user
  # so CI artifact/release uploads and local use just work.
  if [ -n "$SUDO" ]; then
    $SUDO chown -R "$(id -u):$(id -g)" "$DEPLOY_DIR" || true
  fi
else
  # Docker path (local machines). Host networking is opt-in for
  # hosts whose Docker bridge DNS is broken; CI no longer uses
  # Docker at all (see direct mode above).
  if [ "${PLUMETV_DOCKER_NETWORK_HOST:-}" = "1" ]; then
    python3 - "${PIGEN}/build-docker.sh" <<'PYEOF'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
text = path.read_text()
marker = "# PlumeTV patch: host networking"
if marker in text:
    sys.exit(0)
old = ('${DOCKER} build ${PLATFORM:+--platform "${PLATFORM}"} '
       '--build-arg BASE_IMAGE=${BASE_IMAGE} -t pi-gen "${DIR}"')
new = marker + """ + bounded retry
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
  # pi-gen's Docker path copies results to ./deploy in the pi-gen
  # tree, ignoring DEPLOY_DIR; move them where callers expect them.
  if [ -d "${PIGEN}/deploy" ]; then
    cp -a "${PIGEN}/deploy/." "${DEPLOY_DIR}/"
  fi
fi

echo "Images produced in: ${DEPLOY_DIR}"
ls -lh "$DEPLOY_DIR" || true
# Fail loudly instead of letting CI upload nothing: an image build
# that produced no image is a failed build.
if ! ls "$DEPLOY_DIR"/*.img.xz >/dev/null 2>&1; then
  echo "ERROR: no .img.xz produced in ${DEPLOY_DIR}" >&2
  exit 1
fi
