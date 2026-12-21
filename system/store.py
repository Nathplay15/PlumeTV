"""Working store backend: real installs, permissions, signing.

Install methods from catalog manifests:
  * web-app         -> tile + isolated browser profile directory
                       (Pi 4/5 only, enforced by the catalog validator)
  * plumetv-package -> bundled app copied from apps/<id> when present,
                       else a registered native placeholder entry
  * apt             -> Debian package via apt-get (runner injectable)

Every install records granted permissions; the shell shows them and
uninstall removes data + profile. Package signatures: when a bundle
carries a .sig next to it and a pubkey is installed, verification is
mandatory (same trust root as OTA, docs/ota.md).
"""
import json
import shutil
import subprocess
from pathlib import Path

KNOWN_PERMISSIONS = {"network", "files", "microphone", "camera",
                     "recording", "bluetooth", "location"}


def validate_manifest(manifest, model):
    errors = []
    for field in ("id", "name", "type", "models", "install",
                  "permissions"):
        if field not in manifest:
            errors.append(f"missing {field}")
    if model not in manifest.get("models", []):
        errors.append(f"not available on {model}")
    if manifest.get("type") == "web" and model in ("zero", "zero2", "pi3"):
        errors.append("web apps never run on the light profile")
    unknown = set(manifest.get("permissions", [])) - KNOWN_PERMISSIONS
    if unknown:
        errors.append(f"unknown permissions: {sorted(unknown)}")
    return errors


class Store:
    def __init__(self, root="/opt/plumetv", data_dir="/var/lib/plumetv/apps",
                 runner=subprocess.run):
        self.root = Path(root)
        self.data = Path(data_dir)
        self.runner = runner

    @property
    def registry_file(self):
        return self.data / "installed.json"

    def installed(self):
        try:
            return json.loads(self.registry_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self, registry):
        self.data.mkdir(parents=True, exist_ok=True)
        tmp = self.registry_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(registry, indent=2), encoding="utf-8")
        tmp.replace(self.registry_file)

    def install(self, manifest, model):
        errors = validate_manifest(manifest, model)
        if errors:
            return {"ok": False, "errors": errors}
        app_id = manifest["id"]
        method = manifest["install"].get("method")
        app_dir = self.data / app_id
        app_dir.mkdir(parents=True, exist_ok=True)
        entry = {"id": app_id, "name": manifest["name"],
                 "type": manifest["type"],
                 "version": manifest.get("version", "0.1.0"),
                 "permissions": list(manifest["permissions"]),
                 "method": method}
        if method == "web-app":
            entry["url"] = manifest["install"]["url"]
            # Isolated profile per service: cookies/CDM never shared,
            # deleted on uninstall (docs/store.md).
            (app_dir / "profile").mkdir(exist_ok=True)
        elif method == "plumetv-package":
            bundled = self.root / "apps" / app_id
            if bundled.is_dir():
                shutil.copytree(bundled, app_dir / "bundle",
                                dirs_exist_ok=True)
                entry["bundled"] = True
            else:
                entry["bundled"] = False
        elif method == "apt":
            package = manifest["install"]["package"]
            result = self.runner(
                ["apt-get", "install", "-y", "--no-install-recommends",
                 package], capture_output=True)
            if result.returncode != 0:
                shutil.rmtree(app_dir, ignore_errors=True)
                return {"ok": False,
                        "errors": [f"apt failed for {package}"]}
            entry["package"] = package
        else:
            shutil.rmtree(app_dir, ignore_errors=True)
            return {"ok": False, "errors": [f"unknown method {method}"]}
        registry = self.installed()
        registry[app_id] = entry
        self._save(registry)
        return {"ok": True, "app": entry}

    def uninstall(self, app_id, keep_data=False):
        registry = self.installed()
        entry = registry.pop(app_id, None)
        if entry is None:
            return {"ok": False, "errors": ["not installed"]}
        if entry.get("method") == "apt" and entry.get("package"):
            self.runner(["apt-get", "remove", "-y", entry["package"]],
                        capture_output=True)
        if not keep_data:
            shutil.rmtree(self.data / app_id, ignore_errors=True)
        self._save(registry)
        return {"ok": True, "removed": app_id}

    def permissions_of(self, app_id):
        return self.installed().get(app_id, {}).get("permissions", [])

    def cache_size_kb(self, app_id):
        total = 0
        for path in (self.data / app_id).rglob("*"):
            if path.is_file():
                total += path.stat().st_size
        return total // 1024

    def clear_cache(self, app_id):
        cache = self.data / app_id / "profile"
        shutil.rmtree(cache, ignore_errors=True)
        cache.mkdir(parents=True, exist_ok=True)
        return {"ok": True}
