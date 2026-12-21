"""PlumeTV OTA updates.

Channel: GitHub Releases of Nathplay15/PlumeTV. A release ships
``plumetv-bundle-<version>.tar.gz`` (shell, catalog, apps, system,
tools, VERSION) plus ``SHA256SUMS`` and, when a signing key is
configured, ``SHA256SUMS.sig`` (detached OpenSSL signature).

Safety model (no A/B partitions yet — that needs image work and
real-hardware validation):
  * checksum verification is mandatory, signature verification is
    mandatory whenever a public key is installed at
    /etc/plumetv/update-pubkey.pem (a missing/invalid signature then
    refuses the update);
  * the current bundle is backed up before anything is replaced;
  * components are swapped with rename() and any failure restores
    the backup;
  * after an update the new bundle must prove health within
    MAX_BOOT_ATTEMPTS boots (plumetv-health.service), otherwise the
    backup is restored automatically (repair mode);
  * channels: "stable" ignores pre-releases, "prerelease" takes the
    newest release including pre-releases. Downgrades are refused
    unless explicitly forced (rollback is a separate operation).

OS-level packages keep updating through Debian apt; full SD-image
A/B updates remain roadmap (docs/ota.md).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

REPO = "Nathplay15/PlumeTV"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
COMPONENTS = ("shell", "catalog", "apps", "system", "tools")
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
    return -1 if pa[1] < pb[1] else 1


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
        if channel == "stable" and rel.get("prerelease"):
            continue
        version = (rel.get("tag_name") or "").lstrip("v")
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
        result = runner(
            ["openssl", "pkeyutl", "-verify", "-pubin",
             "-inkey", str(pubkey_path), "-rawin",
             "-in", str(sums_file), "-sigfile", str(sig_path)],
            capture_output=True)
        if result.returncode != 0:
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
            if not str(target).startswith(str(dest.resolve())):
                raise ValueError(f"unsafe path in bundle: {member.name}")
            if member.issym() or member.islnk():
                raise ValueError(f"link in bundle refused: {member.name}")
        tar.extractall(dest, filter="data")  # paths checked above
    return dest


class OtaManager:
    """Bundle OTA over an install root (default /opt/plumetv)."""

    def __init__(self, root="/opt/plumetv", state_dir="/var/lib/plumetv/ota",
                 pubkey="/etc/plumetv/update-pubkey.pem", opener=None):
        self.root = Path(root)
        self.state_dir = Path(state_dir)
        self.pubkey = pubkey
        self.opener = opener or self._open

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
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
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
            try:
                self._swap_in(staged)
            except Exception as exc:  # restore on any swap failure
                self.rollback()
                return {"ok": False, "error": f"swap failed, rolled back: {exc}"}
            state = self.load_state()
            state.update({"pending_health": release["version"],
                          "boot_attempts": 0, "available": None,
                          "previous_version": state.get("version")})
            state["version"] = release["version"]
            self.save_state(state)
            return {"ok": True, "version": release["version"],
                    "signed": verdict["signed"],
                    "needs_reboot": True}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _backup(self):
        backup = self.state_dir / "backup"
        shutil.rmtree(backup, ignore_errors=True)
        backup.mkdir(parents=True)
        for comp in COMPONENTS:
            src = self.root / comp
            if src.exists():
                shutil.copytree(src, backup / comp)
        if (self.root / "VERSION").exists():
            shutil.copy2(self.root / "VERSION", backup / "VERSION")
        return backup

    def _swap_in(self, staged):
        for comp in COMPONENTS:
            incoming = self.root / f".{comp}.new"
            shutil.rmtree(incoming, ignore_errors=True)
            shutil.copytree(staged / comp, incoming)
            old = self.root / f".{comp}.old"
            shutil.rmtree(old, ignore_errors=True)
            if (self.root / comp).exists():
                os.replace(self.root / comp, old)
            os.replace(incoming, self.root / comp)
            shutil.rmtree(old, ignore_errors=True)
        shutil.copy2(staged / "VERSION", self.root / "VERSION")

    def rollback(self):
        backup = self.state_dir / "backup"
        if not backup.is_dir():
            return {"ok": False, "error": "no backup to roll back to"}
        for comp in COMPONENTS:
            if (backup / comp).exists():
                shutil.rmtree(self.root / comp, ignore_errors=True)
                shutil.copytree(backup / comp, self.root / comp)
        if (backup / "VERSION").exists():
            shutil.copy2(backup / "VERSION", self.root / "VERSION")
        state = self.load_state()
        state.pop("pending_health", None)
        state["boot_attempts"] = 0
        state["version"] = self.current_version()
        self.save_state(state)
        return {"ok": True, "version": self.current_version()}

    # -- boot health / repair mode ---------------------------------
    def boot_health(self, healthy):
        """Called each boot by plumetv-health.service.

        healthy=True marks a pending update good. Unhealthy boots
        count up; past MAX_BOOT_ATTEMPTS the backup is restored."""
        state = self.load_state()
        if not state.get("pending_health"):
            return {"action": "none"}
        if healthy:
            state.pop("pending_health", None)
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
