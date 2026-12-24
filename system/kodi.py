#!/usr/bin/env python3
"""Starts Kodi for one service, as the TV user.

Kodi plays what the services protect: its InputStream Adaptive uses the
Widevine module that Raspberry Pi packages, with the account of the
viewer. The add-ons come from Kodi's own repository, or
from the page of their author at a version checked by its digest.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGES = ["kodi", "kodi-repository-kodi",
            "kodi-inputstream-adaptive", "libwidevinecdm0"]
ACCOUNT = "kodi-account.json"
CDM = Path("/opt/WidevineCdm/gmp-widevinecdm/latest/libwidevinecdm.so")
# The file of Kodi 19 to 21; a later one converts it.
TABLES = """
CREATE TABLE version (idVersion integer, iCompressCount integer)
INSERT INTO version VALUES (33, 0)
CREATE TABLE addons (id INTEGER PRIMARY KEY,metadata BLOB,addonID TEXT NOT NULL,version TEXT NOT NULL,name TEXT NOT NULL,summary TEXT NOT NULL,news TEXT NOT NULL,description TEXT NOT NULL)
CREATE TABLE repo (id integer primary key, addonID text,checksum text, lastcheck text, version text, nextcheck TEXT)
CREATE TABLE addonlinkrepo (idRepo integer, idAddon integer)
CREATE TABLE update_rules (id integer primary key, addonID TEXT, updateRule INTEGER)
CREATE TABLE package (id integer primary key, addonID text, filename text, hash text)
CREATE TABLE installed (id INTEGER PRIMARY KEY, addonID TEXT UNIQUE, enabled BOOLEAN, installDate TEXT, lastUpdated TEXT, lastUsed TEXT, origin TEXT NOT NULL DEFAULT '', disabledReason INTEGER NOT NULL DEFAULT 0)
CREATE INDEX idxAddons ON addons(addonID)
CREATE UNIQUE INDEX ix_addonlinkrepo_1 ON addonlinkrepo ( idAddon, idRepo )
CREATE UNIQUE INDEX ix_addonlinkrepo_2 ON addonlinkrepo ( idRepo, idAddon )
CREATE UNIQUE INDEX idxUpdate_rules ON update_rules(addonID, updateRule)
CREATE UNIQUE INDEX idxPackage ON package(filename)
"""
REMOTE = {"back": "backspace", "menu": "c", "play": "space"}
LANGUAGES = {
    "en": "en_gb", "fr": "fr_fr", "es": "es_es", "de": "de_de",
    "it": "it_it", "pt": "pt_pt", "nl": "nl_nl", "pl": "pl_pl",
    "ru": "ru_ru", "uk": "uk_ua", "tr": "tr_tr", "ar": "ar_sa",
    "zh": "zh_cn", "ja": "ja_jp", "ko": "ko_kr", "hi": "hi_in",
    "sv": "sv_se", "da": "da_dk", "fi": "fi_fi", "cs": "cs_cz",
    "el": "el_gr", "he": "he_il", "id": "id_id", "vi": "vi_vn",
    "th": "th_th", "ms": "ms_my", "ro": "ro_ro", "hu": "hu_hu",
    "no": "nb_no"}


def command(install, lang="en", card=None, words=None, light=True,
            settings=False):
    """For the session; Kodi itself when install names no add-on."""
    return [sys.executable or "python3", str(HERE / "kodi.py"), json.dumps({
        "app": install.get("addon", ""), "page": install.get("page", ""),
        "language": LANGUAGES.get(lang, "en_gb"), "card": card or "",
        "words": words or {}, "light": light, "settings": settings,
        "sign_in": install.get("sign_in"),
        "archives": install.get("archives")})]


def hand_over(home, values):
    """Name and password for the add-on: in a file of the TV user, as
    everybody can read a command line."""
    path = Path(home) / ACCOUNT
    path.unlink(missing_ok=True)
    if values:
        path.touch(0o600)
        with contextlib.suppress(OSError):
            shutil.chown(path, *(path.parent.stat()[4:6]))
        path.write_text(json.dumps(values))


def taken(home):
    path = Path(home) / ACCOUNT
    try:
        text = path.read_text()
        path.unlink()
        return text
    except OSError:
        return "{}"


def once(path, text):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def fetch(archive):
    with urllib.request.urlopen(archive["url"], timeout=60) as reply:
        data = reply.read(64 << 20)
    if hashlib.sha256(data).hexdigest() != archive["sha256"]:
        raise ValueError("wrong digest: " + archive["url"])
    return zipfile.ZipFile(io.BytesIO(data))


def unpack(home, app, archives):
    """An add-on that Kodi's repository does not have, with the modules
    of its author that it needs: the first archive to have one wins. Our
    own puts them in their place once the others are there."""
    base = Path(home) / ".kodi/plumetv"
    label = " ".join(a["sha256"] for a in archives)
    mark = base / app / ".plumetv"
    if mark.exists() and mark.read_text() == label:
        return
    found = {}
    for box in map(fetch, archives):
        for name in box.namelist():
            if name.count("/") in (1, 2) and name.endswith("/addon.xml"):
                root = ET.fromstring(box.read(name))
                found.setdefault(root.get("id"), (box, name[:-9], [
                    need.get("addon") for need in root.iter("import")]))
    wanted, seen = list(found[app][2]), []
    while wanted:
        addon = wanted.pop()
        if addon in found and addon not in seen:
            seen.append(addon)
            wanted += found[addon][2]
    for addon in [*seen, app]:  # the app last: its mark ends the job
        box, folder, _ = found[addon]
        dest = base / addon
        shutil.rmtree(dest, ignore_errors=True)
        for name in box.namelist():
            path = dest / name[len(folder):]
            if name.startswith(folder) and not name.endswith("/") and \
                    ".." not in path.parts:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(box.read(name))
        (dest / ".plumetv").write_text(label)


def prepare(home, cdm=CDM):
    """Our add-on and the Widevine module, where Kodi looks for them."""
    kodi = Path(home) / ".kodi"
    shutil.copytree(HERE / "kodi_addon", kodi / "addons/service.plumetv",
                    dirs_exist_ok=True, ignore=shutil.ignore_patterns(
                        "__pycache__"))
    if Path(cdm).exists():
        ours = kodi / "cdm/libwidevinecdm.so"
        ours.parent.mkdir(parents=True, exist_ok=True)
        if not ours.exists() or \
                ours.stat().st_size != Path(cdm).stat().st_size:
            shutil.copy(cdm, ours)
            ours.chmod(0o755)
        # Its helper would download a whole Chrome OS (1 GB) to find
        # the same module.
        once(kodi / "userdata/addon_data/script.module.inputstreamhelper/"
             "settings.xml", '<settings version="2">\n  <setting '
             'id="disabled">true</setting>\n</settings>\n')
    once(kodi / "userdata/advancedsettings.xml",
         "<advancedsettings><splash>false</splash></advancedsettings>\n")
    # The remote of the TV already comes through PlumeTV: twice is one
    # press too many.
    once(kodi / "userdata/peripheral_data/cec_CEC_Adapter.xml",
         '<settings><setting id="enabled" value="0" /></settings>\n')


def enable(home, addons):
    """Kodi asks about each new add-on before its first use, with a mouse
    in mind. It keeps the answer in this file, also when it is the one
    that creates the rest of the tables."""
    folder = Path(home) / ".kodi/userdata/Database"
    folder.mkdir(parents=True, exist_ok=True)
    files = sorted(folder.glob("Addons*.db"), key=lambda f: int(
        "".join(filter(str.isdigit, f.name)) or 0))
    path = files[-1] if files else folder / "Addons33.db"
    with contextlib.closing(sqlite3.connect(path, timeout=5)) as db, db:
        if not files:
            for line in TABLES.strip().splitlines():
                db.execute(line)
        for addon in addons:
            db.execute("INSERT OR IGNORE INTO installed (addonID, enabled, "
                       "installDate) VALUES (?, 1, datetime('now'))",
                       (addon,))
            db.execute("UPDATE installed SET enabled=1, disabledReason=0 "
                       "WHERE addonID=?", (addon,))


def running():
    """Kodi of this session: name, state and group from /proc."""
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            name, _, rest = path.read_text().partition(") ")
        except OSError:
            continue
        state, _, group = rest.split()[:3]
        if name.endswith("(kodi.bin") and state != "Z" and \
                int(group) == os.getpgrp():
            return True
    return False


def main(options):
    home = Path.home()
    prepare(home)
    if options["archives"]:
        try:
            unpack(home, options["app"], options["archives"])
        except (OSError, ValueError, KeyError, ET.ParseError,
                zipfile.BadZipFile) as exc:
            print(f"kodi: {options['app']}: {exc!r}", file=sys.stderr)
    try:
        enable(home, ["service.plumetv", "inputstream.adaptive"])
    except sqlite3.Error as exc:
        print(f"kodi: add-ons: {exc}", file=sys.stderr)
    env = {**os.environ, "PLUMETV_APP": options["app"],
           "PLUMETV_PAGE": options["page"],
           "PLUMETV_SIGN_IN": " ".join(options["sign_in"] or ["", ""]),
           "PLUMETV_OURS": "1" if options["archives"] else "",
           "PLUMETV_SETTINGS": "1" if options["settings"] else "",
           "PLUMETV_ACCOUNT": taken(home),
           "PLUMETV_KODI_LANGUAGE": options["language"],
           "PLUMETV_CARD": options["card"],
           "PLUMETV_WORDS": json.dumps(options["words"])}
    # Its script leaves before it does when the box stops it, and the
    # screen is only free after both.
    signal.signal(signal.SIGTERM, lambda *_: None)
    code = subprocess.call(["kodi", "--standalone", *(
        ["--audio-backend=alsa"] if options["card"] else []), *(
        # Without a desktop Kodi draws straight on the screen.
        ["--windowing=gbm"] if options["light"] else [])], env=env)
    end = time.monotonic() + 8
    while running() and time.monotonic() < end:
        time.sleep(.1)
    return code


if __name__ == "__main__":
    sys.exit(main(json.loads(sys.argv[1])))
