"""App store: catalog, real installs (apt runs as root in the core),
launch commands. Installed web apps get their own browser profile."""
import re
import shutil
import subprocess
from pathlib import Path

from . import device, kodi
from .session import labwc
from .state import read_json, read_kept, write_json

USER_AGENT_TV = ("Mozilla/5.0 (Linux; Tizen 6.5; SmartTV) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) 85.0.4183.93/6.5 TV Safari/537.36")


def chromium_command(url, profile_dir, tv=False, extension=None, lang="en"):
    cmd = ["chromium", "--kiosk", "--ozone-platform=wayland",
           f"--user-data-dir={profile_dir}", "--no-first-run",
           "--no-default-browser-check", "--disable-session-crashed-bubble",
           "--disable-infobars", "--noerrdialogs", "--password-store=basic",
           "--autoplay-policy=no-user-gesture-required",
           "--disable-features=Translate,MediaRouter",
           "--enable-features=OverlayScrollbar", "--hide-crash-restore-bubble",
           "--disk-cache-size=104857600"]
    # Sites open in the language of the box.
    cmd.append(f"--accept-lang={lang},en" if lang != "en" else
               "--accept-lang=en")
    if tv:
        cmd.append(f"--user-agent={USER_AGENT_TV}")
    if extension:
        cmd += [f"--load-extension={extension}",
                f"--disable-extensions-except={extension}"]
    return [*cmd, f"--app={url}"]


def apt_env():
    return {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
            "DEBIAN_FRONTEND": "noninteractive"}


class Store:
    def __init__(self, root, data_dir, model, runner=subprocess.run):
        self.root, self.data = Path(root), Path(data_dir)
        self.model, self.runner = model, runner
        apps = read_json(self.root / "catalog/index.json", {}).get("apps", [])
        self.catalog = {a["id"]: a for a in apps}
        self.registry = read_kept(self.data / "installed.json")

    def _save(self):
        write_json(self.data / "installed.json", self.registry)

    def available(self, kids=False):
        return [a for a in self.catalog.values()
                if self.model in a["models"]
                and not (kids and a["type"] in ("web", "kodi"))]

    def installed(self):
        return [self.catalog[i] for i in self.registry if i in self.catalog]

    def apt(self, packages, on_line=None, timeout=3600):
        """apt-get install; returns (ok, message)."""
        for name in packages:
            if not re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", name):
                return False, f"bad package name {name}"
        try:
            # Nothing installs after a power cut until this is done.
            self.runner(["dpkg", "--configure", "-a"], capture_output=True,
                        env=apt_env(), timeout=1800)
            self.runner(["apt-get", "update"], capture_output=True,
                        env=apt_env(), timeout=600)
            done = self.runner(
                ["apt-get", "-o", "DPkg::Lock::Timeout=900",
                 "install", "-y", "--no-install-recommends",
                 *packages], capture_output=True, text=True, env=apt_env(),
                timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        if done.returncode == 0:
            return True, ""
        errors = [ln for ln in (done.stderr or "").splitlines()
                  if ln.startswith("E:")]
        return False, (errors or ["apt error"])[-1][:200]

    def upgrade(self):
        """Debian's corrections, for the system and the installed apps.
        Settings files changed by PlumeTV are kept. A new kernel is a
        new package: the old one stays until the new one has started."""
        old = [k for k in device.old_kernels() if Path(
            f"/var/lib/dpkg/info/linux-image-{k}.list").exists()]
        steps = [["dpkg", "--configure", "-a"],  # after a power cut
                 ["apt-get", "update"],
                 ["apt-get", "upgrade", "-y", "--with-new-pkgs",
                  "-o", "Dpkg::Options::=--force-confdef",
                  "-o", "Dpkg::Options::=--force-confold"],
                 *([["apt-get", "purge", "-y", *(
                     f"linux-image-{k}" for k in old)]] if old else []),
                 ["apt-get", "clean"]]
        try:
            for step in steps:
                done = self.runner(step, capture_output=True, text=True,
                                   env=apt_env(), timeout=3 * 3600)
                if done.returncode:
                    return False, (done.stderr or "apt error")[-200:]
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        return True, ""

    def install(self, app_id):
        app = self.catalog.get(app_id)
        if not app or self.model not in app["models"]:
            return False, "not available on this Raspberry Pi"
        packages = list(app["install"].get("packages", []))
        if app["install"]["method"] == "apt":
            packages.insert(0, app["install"]["package"])
        if app["install"]["method"] == "kodi" or app_id == "kodi":
            packages = kodi.PACKAGES
        if app["type"] == "web" and app.get("drm") and \
                not Path("/usr/lib/chromium/WidevineCdm").exists() and \
                not Path("/opt/WidevineCdm").exists():
            # Netflix & co need the Widevine module, shipped by the
            # Raspberry Pi archive and fetched only when asked for.
            packages.append("libwidevinecdm0")
        source = app["install"].get("source")
        if source:  # its own authors publish it, not Debian
            self.add_source(source)
        if packages:
            ok, message = self.apt(packages)
            if not ok:
                return False, message
        self.registry[app_id] = {"version": app.get("version", "1.0.0")}
        self._save()
        return True, ""

    SOURCES = Path("/etc/apt/sources.list.d")

    def add_source(self, name):
        """Only those that PlumeTV ships, each with its own key."""
        shutil.copyfile(self.root / f"system/files/{name}.sources",
                        self.SOURCES / f"{name}.sources")

    def uninstall(self, app_id, web_dir=None):
        app = self.catalog.get(app_id)
        if app_id not in self.registry:
            return False, "not installed"
        if app and app["install"]["method"] == "apt":
            try:
                self.runner(["apt-get", "-o", "DPkg::Lock::Timeout=900",
                             "remove", "-y",
                             app["install"]["package"]],
                            capture_output=True, env=apt_env(), timeout=900)
            except (OSError, subprocess.TimeoutExpired) as exc:
                return False, str(exc)
        if web_dir:
            shutil.rmtree(Path(web_dir) / app_id, ignore_errors=True)
        del self.registry[app_id]
        self._save()
        return True, ""

    def launch(self, app, light, custom_url="", web_dir="/home/plumetv/web",
               extension=None, lang="en", card=None, words=None,
               settings=False):
        """Session command for a web or Debian app."""
        install = app["install"]
        if install["method"] == "kodi" or app["id"] == "kodi":
            return {"argv": kodi.command(
                install, lang, card, words, light, settings), "kind": "gui", "input": "keys",
                "remote": kodi.REMOTE}
        if app["type"] == "web":
            url = custom_url or install["url"]
            tv = install.get("tv", False)  # made for remotes already
            if tv:
                extension = None
            return {"argv": chromium_command(
                url, f"{web_dir}/{app['id']}", tv, extension, lang),
                "kind": "web" if extension else "gui", "remote": None,
                "input": "keys" if tv or extension else "pointer"}
        argv = list(install.get("command") or [install["package"]])
        kind = install.get("launch", "gui")
        if kind == "terminal":
            argv, kind = ["foot", "--fullscreen", *argv], "gui"
        # The light profile has no compositor running: give GUI apps one.
        if light and kind == "gui":
            argv = labwc("--app", *argv)
        return {"argv": argv, "kind": "game" if app["category"] == "games"
                else "gui", "input": install.get("input", "pointer"),
                "remote": install.get("remote")}
