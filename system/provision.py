"""The system around PlumeTV, brought to the version of the code.

An update used to replace only PlumeTV itself: a new Debian package or
system setting needed the card to be written again. Both are listed
once, in system/files; the image build reads the same lists. After an
update the core installs what this box lacks, in the background, and
tries again later without a network."""
import hashlib
import shutil
import subprocess
from pathlib import Path

from . import device

KEY = "update-pubkey.pem"
FILES = Path(__file__).resolve().parent / "files"


def packages(light, folder=FILES):
    """Debian packages that this board must have."""
    out, mine = [], "light:" if light else "full:"
    for line in (folder / "packages").read_text("utf-8").splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        if len(words) == 1:
            out.append(words[0])
        elif words[0] == mine:
            out.append(words[1])
    return out


def places(folder=FILES):
    """[(mode, source, place)] of the system settings."""
    out = []
    for line in (folder / "places").read_text("utf-8").splitlines():
        if line and not line.startswith("#"):
            mode, name, place = line.split()
            out.append((int(mode, 8), folder / name, place))
    # The key of the updates, once its owner has made one: boxes installed
    # before it get it here, and then refuse what it did not sign.
    if (folder / KEY).is_file():
        out.append((0o644, folder / KEY, f"/etc/plumetv/{KEY}"))
    return out


def wanted(light, folder=FILES):
    """Changes when a package or a setting does."""
    seen = hashlib.sha256(" ".join(packages(light, folder)).encode())
    for mode, source, place in places(folder):
        seen.update(f"{mode} {place}\n".encode() + source.read_bytes())
    return seen.hexdigest()[:16]


def missing(names, runner=subprocess.run):
    """Those that dpkg does not have."""
    try:
        done = runner(["dpkg-query", "-W", "-f",
                       "${Package} ${db:Status-Status}\n", *names],
                      capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return []
    here = {line.split()[0] for line in done.stdout.splitlines()
            if line.endswith(" installed")}
    return [n for n in names if n not in here]


def install_files(root="/", folder=FILES):
    """Copy the settings that differ. Returns their places."""
    changed = []
    for mode, source, place in places(folder):
        dest = Path(root) / place.lstrip("/")
        if dest.is_file() and dest.read_bytes() == source.read_bytes():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        fresh = dest.with_name(dest.name + ".plumetv-new")
        shutil.copyfile(source, fresh)
        fresh.chmod(mode)
        fresh.replace(dest)
        changed.append(place)
    return changed


def apply_files(changed):
    """Without a restart where Linux allows it."""
    if any("/udev/" in p for p in changed):
        device.run(["udevadm", "control", "--reload"])
        device.run(["udevadm", "trigger", "--subsystem-match=input"])
    if any("/tmpfiles.d/" in p for p in changed):
        device.run(["systemd-tmpfiles", "--create"])


def bring(store, light, root="/", folder=FILES, runner=subprocess.run):
    """Returns (ok, message, what changed)."""
    changed = install_files(root, folder)
    apply_files(changed)
    lacking = missing(packages(light, folder), runner)
    if lacking:
        ok, message = store.apt(lacking)
        if not ok:
            return False, message, changed
    return True, "", changed + lacking
