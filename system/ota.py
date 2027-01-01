"""PlumeTV updates over the air.

Channel: GitHub Releases of Nathplay15/PlumeTV. A release ships
``plumetv-bundle-<version>.tar.gz`` (interface, catalog, system,
systemd units, VERSION) plus ``SHA256SUMS`` and, when a signing key is
configured, ``SHA256SUMS.sig`` (detached OpenSSL signature).

Safety model:
  * the checksum is mandatory; the signature is mandatory as soon as a
    public key is installed at /etc/plumetv/update-pubkey.pem;
  * the current version is saved before anything is replaced, and any
    failure restores it;
  * the plug can be pulled at any moment: the update is announced on the
    card before the first folder moves, so the next start brings the
    saved version back instead of trusting a half-made one;
  * after an update the *interface itself* must report to the core
    (GET /api/health -> {"ui": true}) within three minutes. Otherwise
    the box reboots, and after MAX_BOOT_ATTEMPTS bad boots the saved
    version comes back. The check runs from a frozen copy of this file
    in /usr/lib/plumetv, so a broken update cannot break its rescue.

This file only uses the standard library and imports nothing from the
rest of PlumeTV: it has to run alone.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

REPO = "Nathplay15/PlumeTV"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
COMPONENTS = ("shell", "catalog", "system", "tools", "systemd")
UNITS = Path("/etc/systemd/system")
MAX_BOOT_ATTEMPTS = 3
_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")


def parse_version(text):
    """'v1.2.3-beta.1' -> ((1,2,3), ('beta','1')) or None."""
    m = _VERSION_RE.match((text or "").strip())
    if not m:
        return None
    pre = tuple(m.group(4).split(".")) if m.group(4) else ()
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))), pre


def compare_versions(a, b):
    """Semver-ish compare: -1, 0 or 1. A release beats its pre-release."""
    pa, pb = parse_version(a), parse_version(b)
    if pa is None or pb is None:
        raise ValueError(f"bad version: {a!r} / {b!r}")
    if pa[0] != pb[0]:
        return -1 if pa[0] < pb[0] else 1
    if pa[1] == pb[1]:
        return 0
    if not pa[1]:
        return 1
    if not pb[1]:
        return -1
    # Semver: numeric parts compare as numbers (beta.10 > beta.2) and
    # rank below words; a longer list wins when the start is equal.
    ka, kb = ([(0, int(x), "") if x.isdigit() else (1, 0, x) for x in pre]
              for pre in (pa[1], pb[1]))
    return -1 if ka < kb else 1


def bundle_asset_name(version):
    return f"plumetv-bundle-{version.lstrip('v')}.tar.gz"


def pick_release(releases, current_version, channel="stable"):
    """Newest usable release newer than current, or None.

    A usable release is not a draft, matches the channel, and
    carries both the bundle asset and SHA256SUMS."""
    best = None
    for rel in releases or []:
        if rel.get("draft"):
            continue
        version = (rel.get("tag_name") or "").lstrip("v")
        # Before 1.0 every release is a pre-release: a box that already
        # runs one must still get its corrections.
        early = version.startswith("0.") and current_version.startswith("0.")
        if channel == "stable" and rel.get("prerelease") and not early:
            continue
        if parse_version(version) is None:
            continue
        if compare_versions(version, current_version) <= 0:
            continue
        assets = {a.get("name"): a for a in rel.get("assets", [])}
        bundle = assets.get(bundle_asset_name(version))
        sums = assets.get("SHA256SUMS")
        if not bundle or not sums:
            continue
        candidate = {
            "version": version,
            "prerelease": bool(rel.get("prerelease")),
            "notes": rel.get("body") or "",
            "bundle_url": bundle.get("browser_download_url"),
            "sums_url": sums.get("browser_download_url"),
            "sig_url": (assets.get("SHA256SUMS.sig") or {}).get(
                "browser_download_url"),
            "size": bundle.get("size") or 0,
        }
        if best is None or compare_versions(version, best["version"]) > 0:
            best = candidate
    return best


def parse_sha256sums(text):
    out = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            out[parts[1].lstrip("*")] = parts[0].lower()
    return out


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def public_keys(path):
    """A file may hold two keys, while one replaces the other."""
    try:
        text = Path(path).read_text(encoding="ascii")
    except (OSError, ValueError):
        return []
    return re.findall(r"-----BEGIN PUBLIC KEY-----.+?"
                      r"-----END PUBLIC KEY-----", text, re.S)


def signed_by(sums_file, sig_path, pubkey_path, runner=subprocess.run):
    """Did one of our keys sign this list of checksums?"""
    with tempfile.TemporaryDirectory() as tmp:
        one = Path(tmp) / "key.pem"
        for key in public_keys(pubkey_path):
            one.write_text(key + "\n", encoding="ascii")
            if runner(["openssl", "pkeyutl", "-verify", "-pubin",
                       "-inkey", str(one), "-rawin", "-in", str(sums_file),
                       "-sigfile", str(sig_path)],
                      capture_output=True).returncode == 0:
                return True
    return False


def verify_bundle(bundle_path, sums_text, sig_path=None, pubkey_path=None,
                  runner=subprocess.run):
    """Checksum always; signature mandatory when a pubkey is installed."""
    name = Path(bundle_path).name
    expected = parse_sha256sums(sums_text).get(name)
    if not expected:
        return {"ok": False, "error": f"{name} not listed in SHA256SUMS"}
    if sha256_file(bundle_path) != expected:
        return {"ok": False, "error": "checksum mismatch, refusing update"}
    if pubkey_path and Path(pubkey_path).exists():
        if not sig_path or not Path(sig_path).exists():
            return {"ok": False,
                    "error": "signature required but SHA256SUMS.sig missing"}
        sums_file = Path(bundle_path).with_name("SHA256SUMS")
        if not signed_by(sums_file, sig_path, pubkey_path, runner):
            return {"ok": False, "error": "signature verification failed"}
        return {"ok": True, "signed": True}
    return {"ok": True, "signed": False}


def safe_extract(bundle_path, dest):
    """Extract a tar.gz refusing absolute paths and .. traversal."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(bundle_path, "r:gz") as tar:
        for member in tar.getmembers():
            target = (dest / member.name).resolve()
            if not target.is_relative_to(dest.resolve()):
                raise ValueError(f"unsafe path in bundle: {member.name}")
            if member.issym() or member.islnk():
                raise ValueError(f"link in bundle refused: {member.name}")
        tar.extractall(dest, filter="data")  # paths checked above
    return dest


class OtaManager:
    """Bundle OTA over an install root (default /opt/plumetv)."""

    def __init__(self, root="/opt/plumetv", state_dir="/var/lib/plumetv/ota",
                 pubkey="/etc/plumetv/update-pubkey.pem", opener=None,
                 units=UNITS, runner=subprocess.run):
        self.root = Path(root)
        self.state_dir = Path(state_dir)
        self.pubkey = pubkey
        self.opener = opener or self._open
        self.units, self.runner = Path(units), runner

    sha256 = staticmethod(sha256_file)

    def install_units(self):
        """Services travel with the bundle: install the current ones."""
        if not self.units.is_dir() or not (self.root / "systemd").is_dir():
            return
        for unit in (self.root / "systemd").glob("plumetv-*"):
            shutil.copy2(unit, self.units / unit.name)
        for cmd in (["daemon-reload"], ["enable", "plumetv-core.service",
                                        "plumetv-shell.service",
                                        "plumetv-health.service"]):
            self.runner(["systemctl", *cmd], capture_output=True)

    @staticmethod
    def _open(url):
        req = urllib.request.Request(
            url, headers={"User-Agent": "PlumeTV-OTA",
                          "Accept": "application/vnd.github+json"})
        return urllib.request.urlopen(req, timeout=30)

    # -- state -----------------------------------------------------
    @property
    def state_file(self):
        return self.state_dir / "state.json"

    def load_state(self):
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_state(self, state):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as out:
            json.dump(state, out, indent=2)
            out.flush()
            os.fsync(out.fileno())
        tmp.replace(self.state_file)

    def current_version(self):
        try:
            return (self.root / "VERSION").read_text(
                encoding="utf-8").strip()
        except OSError:
            return "0.0.0"

    # -- check -----------------------------------------------------
    def check(self, channel="stable"):
        with self.opener(RELEASES_URL) as resp:
            releases = json.loads(resp.read().decode("utf-8"))
        found = pick_release(releases, self.current_version(), channel)
        state = self.load_state()
        state["channel"] = channel
        state["available"] = found
        self.save_state(state)
        return found

    # -- download + apply ------------------------------------------
    def _download(self, url, dest, progress=None):
        with self.opener(url) as resp, open(dest, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        return dest

    def apply(self, release, progress=None):
        """Download, verify, back up, swap. Returns result dict."""
        if compare_versions(release["version"],
                            self.current_version()) <= 0:
            return {"ok": False, "error": "not newer than current version"}
        self.state_dir.mkdir(parents=True, exist_ok=True)
        for left in self.state_dir.glob("ota-*"):  # after a power cut
            shutil.rmtree(left, ignore_errors=True)
        work = Path(tempfile.mkdtemp(prefix="ota-", dir=self.state_dir))
        try:
            bundle = work / bundle_asset_name(release["version"])
            self._download(release["bundle_url"], bundle, progress)
            sums = work / "SHA256SUMS"
            self._download(release["sums_url"], sums)
            sig = None
            if release.get("sig_url"):
                sig = work / "SHA256SUMS.sig"
                self._download(release["sig_url"], sig)
            verdict = verify_bundle(
                bundle, sums.read_text(encoding="utf-8"),
                sig_path=sig, pubkey_path=self.pubkey)
            if not verdict["ok"]:
                return verdict
            staged = safe_extract(bundle, work / "staged")
            missing = [c for c in COMPONENTS if not (staged / c).is_dir()]
            if missing or not (staged / "VERSION").exists():
                return {"ok": False,
                        "error": f"incomplete bundle, missing {missing}"}
            staged_version = (staged / "VERSION").read_text(
                encoding="utf-8").strip()
            if staged_version != release["version"]:
                return {"ok": False, "error": "bundle VERSION mismatch"}
            self._backup()
            state = self.load_state()
            before = state.get("version")
            self._announce(release["version"])
            try:
                self._swap_in(staged)
            except Exception as exc:  # restore on any swap failure
                self.rollback()
                return {"ok": False, "error": f"swap failed, rolled back: {exc}"}
            self.install_units()
            os.sync()
            state = self.load_state()
            state.update({"available": None, "previous_version": before,
                          "version": release["version"]})
            state.pop("moving", None)
            self.save_state(state)
            return {"ok": True, "version": release["version"],
                    "signed": verdict["signed"],
                    "needs_reboot": True}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _backup(self):
        whole = self.state_dir / "backup"
        backup = self.state_dir / "backup.new"
        shutil.rmtree(backup, ignore_errors=True)
        backup.mkdir(parents=True)
        for comp in COMPONENTS:
            src = self.root / comp
            if src.exists():
                shutil.copytree(src, backup / comp)
        if (self.root / "VERSION").exists():
            shutil.copy2(self.root / "VERSION", backup / "VERSION")
        os.sync()
        shutil.rmtree(whole, ignore_errors=True)
        os.replace(backup, whole)  # never a half one under this name
        return whole

    def _announce(self, version):
        """From here to the end, a start means that the plug was pulled.
        The watchdog of older cards only knows pending_health."""
        os.sync()
        state = self.load_state()
        state.update({"pending_health": version, "boot_attempts": 0,
                      "moving": True})
        self.save_state(state)
        os.sync()

    def _swap_in(self, staged):
        """All the slow copies first, then only renames."""
        names = [c for c in COMPONENTS if (staged / c).is_dir()]
        for comp in names:
            for end in ("new", "old"):
                shutil.rmtree(self.root / f".{comp}.{end}",
                              ignore_errors=True)
            shutil.copytree(staged / comp, self.root / f".{comp}.new")
        has_version = (staged / "VERSION").exists()
        if has_version:
            shutil.copy2(staged / "VERSION", self.root / ".VERSION.new")
        os.sync()
        for comp in names:
            if (self.root / comp).exists():
                os.replace(self.root / comp, self.root / f".{comp}.old")
            os.replace(self.root / f".{comp}.new", self.root / comp)
        if has_version:
            os.replace(self.root / ".VERSION.new", self.root / "VERSION")
        os.sync()
        for comp in names:
            shutil.rmtree(self.root / f".{comp}.old", ignore_errors=True)

    def rollback(self):
        backup = self.state_dir / "backup"
        if not backup.is_dir():
            return {"ok": False, "error": "no backup to roll back to"}
        self._announce(self.current_version())
        self._swap_in(backup)
        self.install_units()
        os.sync()
        state = self.load_state()
        state.pop("pending_health", None)
        state.pop("moving", None)
        state["boot_attempts"] = 0
        state["version"] = self.current_version()
        self.save_state(state)
        return {"ok": True, "version": self.current_version()}

    # -- boot health / repair mode ---------------------------------
    def boot_health(self, healthy):
        """Called each boot by the update watchdog (see main).

        healthy=True marks a pending update good. Unhealthy boots
        count up; past MAX_BOOT_ATTEMPTS the backup is restored."""
        state = self.load_state()
        if not state.get("pending_health"):
            return {"action": "none"}
        if healthy:
            state.pop("pending_health", None)
            state.pop("moving", None)
            state["boot_attempts"] = 0
            self.save_state(state)
            return {"action": "keep", "version": self.current_version()}
        state["boot_attempts"] = state.get("boot_attempts", 0) + 1
        if state["boot_attempts"] >= MAX_BOOT_ATTEMPTS:
            result = self.rollback()
            return {"action": "rollback", **result}
        self.save_state(state)
        return {"action": "retry", "attempts": state["boot_attempts"]}

    def status(self):
        state = self.load_state()
        return {
            "version": self.current_version(),
            "channel": state.get("channel", "stable"),
            "available": state.get("available"),
            "pending_health": state.get("pending_health"),
            "has_backup": (self.state_dir / "backup").is_dir(),
        }


def display_connected(base="/sys/class/drm"):
    """No screen, no interface: never blame an update for that."""
    states = [p.read_text().strip() for p in Path(base).glob("*/status")]
    return "connected" in states


def interface_alive(url="http://127.0.0.1:8080/api/health"):
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return bool(json.loads(resp.read()).get("ui"))
    except (OSError, ValueError):
        return False


def main(manager=None, patience=180, alive=interface_alive,
         connected=display_connected, reboot=None):
    """Update watchdog, run at boot by plumetv-health.service."""
    manager = manager or OtaManager()
    state = manager.load_state()
    if not state.get("pending_health"):
        return "none"
    if state.get("moving") and manager.rollback()["ok"]:
        # The plug was pulled in the middle: no need to wait and see.
        print("update watchdog: interrupted, back to the old one", flush=True)
        (reboot or (lambda: subprocess.run(["systemctl", "reboot"])))()
        return "rollback"
    end = time.monotonic() + patience
    while not (healthy := alive()) and time.monotonic() < end:
        time.sleep(min(3, patience / 10))
    if not healthy and not connected():
        return "no-display"
    result = manager.boot_health(healthy)["action"]
    print(f"update watchdog: {result}", flush=True)
    if result != "keep":
        (reboot or (lambda: subprocess.run(["systemctl", "reboot"])))()
    return result


if __name__ == "__main__":
    main()
    sys.exit(0)
