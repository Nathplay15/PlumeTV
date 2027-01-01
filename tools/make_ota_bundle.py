#!/usr/bin/env python3
"""Build the OTA bundle asset for a GitHub Release.

Produces dist/plumetv-bundle-<version>.tar.gz + dist/SHA256SUMS
(+ SHA256SUMS.sig when PLUMETV_SIGNING_KEY points to an OpenSSL
private key). The build-images workflow uploads these on tags,
see docs/ota.md.
"""
import hashlib
import os
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from system.ota import COMPONENTS, signed_by  # noqa: E402


def main():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    bundle = dist / f"plumetv-bundle-{version}.tar.gz"
    with tarfile.open(bundle, "w:gz") as tar:
        for comp in COMPONENTS:
            tar.add(ROOT / comp, arcname=comp,
                    filter=lambda info: None
                    if "__pycache__" in info.name else info)
        tar.add(ROOT / "VERSION", arcname="VERSION")
    digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
    sums = dist / "SHA256SUMS"
    sums.write_text(f"{digest}  {bundle.name}\n", encoding="utf-8")
    key = os.environ.get("PLUMETV_SIGNING_KEY")
    if key:
        subprocess.run(
            ["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin",
             "-in", str(sums), "-out", str(dist / "SHA256SUMS.sig")],
            check=True)
        print("signed SHA256SUMS.sig")
    public = ROOT / "system/files/update-pubkey.pem"
    if public.exists() and not (key and signed_by(
            sums, dist / "SHA256SUMS.sig", public)):
        # Every box would refuse it: better no release than this one.
        print("PLUMETV_SIGNING_KEY is missing, or is not the private half "
              "of system/files/update-pubkey.pem", file=sys.stderr)
        return 1
    print(f"{bundle} ({bundle.stat().st_size // 1024} KiB)")
    print(sums.read_text(encoding="utf-8").strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
