"""Runs inside Kodi. PlumeTV starts Kodi for one service: install it the
first time from Kodi's own repository, open it, and leave Kodi when the
viewer goes back out of it. Everything comes from system/kodi.py through
the environment; without PLUMETV_APP this is Kodi itself."""
import json
import os
import shutil
import time
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

APP = os.environ.get("PLUMETV_APP", "")
LANGUAGE = os.environ.get("PLUMETV_KODI_LANGUAGE", "")
CARD = os.environ.get("PLUMETV_CARD", "")
WORDS = json.loads(os.environ.get("PLUMETV_WORDS", "{}"))
HOME, YES_NO = 10000, 10100
monitor = xbmc.Monitor()


def rpc(method, **params):
    return json.loads(xbmc.executeJSONRPC(json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": method,
        "params": params}))).get("result")


def cover(word):
    """Instead of Kodi's own menu, under the service. Not a dialog: Kodi
    opens no page while one is up."""
    page = xbmcgui.Window()
    wide, tall = page.getWidth(), page.getHeight()
    page.addControls([
        xbmcgui.ControlImage(0, 0, wide, tall, os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "cover.png")),
        xbmcgui.ControlLabel(
            0, tall // 2 - 30, wide, 60, word, font="font30_title",
            textColor="0xFFFFFFFF", alignment=6)])
    page.show()
    monitor.waitForAbort(.5)
    return page


def installed(addon):
    found = rpc("Addons.GetAddonDetails", addonid=addon,
                properties=["enabled"])
    return bool(found) and (found["addon"]["enabled"] or rpc(
        "Addons.SetAddonEnabled", addonid=addon, enabled=True) == "OK")


def install(addon, wait):
    """Kodi asks to confirm: the viewer already did, in the store."""
    if installed(addon):
        return True
    end, asked = time.time() + wait, 0
    while time.time() < end and not monitor.abortRequested():
        if time.time() - asked > 8:
            # Ignored without a word until its list of add-ons is there.
            asked = time.time()
            xbmc.executebuiltin("InstallAddon(%s)" % addon)
        if xbmc.getCondVisibility("Window.IsActive(yesnodialog)"):
            xbmc.executebuiltin("SendClick(%d,11)" % YES_NO)
        if installed(addon):
            return True
        monitor.waitForAbort(.25)
    return False


def fetched(addon):
    """Folder of an add-on that PlumeTV fetched from its author."""
    path = xbmcvfs.translatePath("special://home/plumetv/" + addon)
    return path if os.path.isdir(path) else ""


def version(folder):
    try:
        with open(os.path.join(folder, ".plumetv")) as file:
            return file.read()
    except OSError:
        return ""


def current(addon):
    ours, there = fetched(addon), xbmcvfs.translatePath(
        "special://home/addons/" + addon)
    return installed(addon) and (
        not ours or version(ours) == version(there))


def install_ours(addon):
    """What it needs first: Kodi refuses to start it otherwise."""
    folder = fetched(addon)
    if current(addon):
        return True
    for need in ET.parse(os.path.join(folder, "addon.xml")).iter("import"):
        name = need.get("addon", "")
        if name.startswith("xbmc.") or need.get("optional") == "true":
            continue
        if not (install_ours(name) if fetched(name) else install(name, 180)):
            return False
    dest = xbmcvfs.translatePath("special://home/addons/" + addon)
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(folder, dest)
    xbmc.executebuiltin("UpdateLocalAddons", True)
    end = time.time() + 30
    while time.time() < end and not monitor.waitForAbort(.5):
        if installed(addon):
            return True
    return False


def sound():
    """Straight to the TV, like the films of the box."""
    if not CARD:
        return
    for s in (rpc("Settings.GetSettings", level="expert") or {}).get(
            "settings", []):
        if s["id"] != "audiooutput.audiodevice":
            continue
        ours = [o["value"] for o in s.get("options") or []
                if "CARD=" + CARD in o["value"]]
        ours.sort(key=lambda v: "hdmi:" not in v)
        if ours and "CARD=" + CARD not in s["value"]:
            rpc("Settings.SetSettingValue", setting=s["id"], value=ours[0])


def tidy():
    """No line ".." to go back: the remote has a key for that. Nothing
    to answer on the network either."""
    for name in ("filelists.showparentdiritems", "services.esenabled"):
        rpc("Settings.SetSettingValue", setting=name, value=False)


def language():
    """True when it had to change."""
    name = "resource.language." + LANGUAGE
    now = rpc("Settings.GetSettingValue", setting="locale.language")
    if not LANGUAGE or not now or now["value"] == name or \
            not install(name, 60):
        return False
    rpc("Settings.SetSettingValue", setting="locale.language", value=name)
    monitor.waitForAbort(2)
    return True


def sign_in(page, proof):
    """Straight to the sign-in page of the service, instead of its long
    settings, until its file of accounts exists."""
    data = xbmcvfs.translatePath("special://profile/addon_data/" + APP)

    def signed():
        try:  # "[]" once signed out
            return os.path.getsize(os.path.join(data, proof)) > 9
        except OSError:
            return False
    if signed():
        return True
    addon = xbmcaddon.Addon(APP)  # any setting: it knows it has started
    addon.setSetting("plumetv", "1")
    xbmc.executebuiltin("RunPlugin(plugin://%s/%s)" % (APP, page))
    start = seen = time.time()
    while not monitor.waitForAbort(.4):
        if xbmc.getCondVisibility("System.HasActiveModalDialog"):
            seen, start = time.time(), 0
        elif signed():
            return True
        elif time.time() - seen > (45 if start else 12):
            return False
    return False


def window():
    return xbmcgui.getCurrentWindowId()


def main():
    sound()
    if not APP:
        return
    tidy()
    first = not current(APP)
    word = WORDS.get("installing" if first else "opening", "")
    page = cover(word)
    if first:
        xbmc.executebuiltin("UpdateAddonRepos", True)
    if language():  # Kodi draws everything again, except ours
        page = cover(word)
    if first:
        done = install_ours(APP) if fetched(APP) else \
            not os.environ.get("PLUMETV_OURS") and install(APP, 420)
        if not done:
            xbmcgui.Dialog().ok("PlumeTV", WORDS.get("failed", APP))
            xbmc.executebuiltin("Quit")
            return
        if fetched(APP):  # its texts are only read when Kodi starts
            xbmc.executebuiltin("RestartApp")
            return
    installed("inputstream.adaptive")
    account = json.loads(os.environ.get("PLUMETV_ACCOUNT", "{}"))
    for name, value in account.items():
        xbmcaddon.Addon(APP).setSetting(name, value)
    ours = page and window()
    place = "music" if ".audio." in APP else "videos"
    login, proof = os.environ.get("PLUMETV_SIGN_IN", " ").split(" ", 1)
    if login and not sign_in(login, proof):
        xbmc.executebuiltin("Quit")
        return
    if os.environ.get("PLUMETV_SETTINGS"):
        xbmcaddon.Addon(APP).openSettings()
    xbmc.executebuiltin("ActivateWindow(%s,plugin://%s/%s,return)" % (
        place, APP, os.environ.get("PLUMETV_PAGE", "")))
    start, out = time.time(), 0
    opened = False
    while not monitor.waitForAbort(.4):
        if window() not in (HOME, ours) or xbmc.getCondVisibility(
                "System.HasActiveModalDialog") or xbmc.Player().isPlaying():
            opened, out = True, 0
            continue
        # Nothing of the service left: the viewer went back out. One that
        # never opened gets a minute, the first page being online.
        out = out or time.time()
        if time.time() - (out if opened else start) > (1 if opened else 60):
            xbmc.executebuiltin("Quit")
            return


main()
