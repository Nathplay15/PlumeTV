"""Hardware and OS control: network, sound, CEC, Bluetooth, display,
drives, services. Every call goes through run() so it is testable and
never raises on a missing tool; callers get (ok, output)."""
import json
import math
import os
import pwd
import re
import subprocess
import threading
import time
from pathlib import Path

USER = "plumetv"
MEDIA = Path("/media/plumetv")


def run(cmd, timeout=20, stdin=None, env=None):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, input=stdin, env=env,
                              errors="replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return done.returncode == 0, (done.stdout or done.stderr).strip()


def as_user(cmd, **kw):
    """Run inside the TV session (PipeWire, Wayland)."""
    try:
        uid = pwd.getpwnam(USER).pw_uid
    except KeyError:
        return run(cmd, **kw)
    env = [f"XDG_RUNTIME_DIR=/run/user/{uid}", "WAYLAND_DISPLAY=wayland-0",
           f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus"]
    return run(["runuser", "-u", USER, "--", "env", *env, *cmd], **kw)


def valid_host(text):
    """A name or an address: never an option of a command."""
    return bool(re.fullmatch(r"[A-Za-z0-9][\w.-]{0,250}", text))


# ---- network ----------------------------------------------------------
def split_terse(line):
    """Split a `nmcli -t` line, honouring backslash escapes."""
    return [re.sub(r"\\(.)", r"\1", part)
            for part in re.split(r"(?<!\\):", line)]


def parse_wifi(text):
    best = {}
    for line in text.splitlines():
        parts = split_terse(line)
        if len(parts) < 4 or not parts[1]:
            continue
        net = {"active": parts[0] == "*", "ssid": parts[1],
               "signal": int(parts[2] or 0),
               "secure": parts[3] not in ("", "--")}
        old = best.get(net["ssid"])
        if not old or net["active"] or (net["signal"] > old["signal"]
                                        and not old["active"]):
            best[net["ssid"]] = net
    return sorted(best.values(), key=lambda n: (not n["active"], -n["signal"]))


def wifi_scan():
    ok, out = run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY",
                   "device", "wifi", "list", "--rescan", "yes"], 30)
    return parse_wifi(out) if ok else []


def wifi_find(ssid, tries=4):
    """How this network is protected ("WPA2 WPA3", "" when open), or None.
    Right after our own Wi-Fi stops, the list is empty for a while."""
    for n in range(tries):
        ok, out = run(["nmcli", "-t", "-f", "SSID,SECURITY", "device",
                       "wifi", "list", "--rescan", "yes" if n else "auto"],
                      30)
        found = [p for p in map(split_terse, out.splitlines() if ok else [])
                 if len(p) > 1 and p[0] == ssid]
        if found:
            return " ".join(p[1] for p in found).replace("--", "").strip()
        time.sleep(1.5)
    return None


def wifi_profiles(security, password):
    """Settings to try, best first. `nmcli device wifi connect` guesses
    them, and guesses wrong with routers that offer WPA2 and WPA3 at
    once: the radio of the Pi often fails WPA3, so WPA2 goes first."""
    if security == "" or security is None and not password:
        return [[]]
    wpa2 = ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password]
    wpa3 = ["wifi-sec.key-mgmt", "sae", "wifi-sec.psk", password]
    if security and "WEP" in security:
        return [["wifi-sec.key-mgmt", "none", "wifi-sec.wep-key0", password]]
    if security and "WPA3" in security and "WPA2" not in security and \
            "WPA1" not in security:
        return [wpa3]
    return [[*wpa2, "wifi-sec.pmf", "disable"],
            wpa3 if security and "WPA3" in security else wpa2]


def wifi_connect(ssid, password=""):
    security = wifi_find(ssid)
    if security and "WEP" not in security and not re.fullmatch(
            r"[ -~]{8,63}|[0-9a-fA-F]{64}", password):
        return False, "invalid password"
    errors = []
    for extra in wifi_profiles(security, password):
        if errors:  # start afresh: the radio may be stuck after our Wi-Fi
            run(["nmcli", "radio", "wifi", "off"])
            time.sleep(1)
            run(["nmcli", "radio", "wifi", "on"])
            wifi_find(ssid, 6)
        # A stale saved profile with a wrong password would be reused.
        run(["nmcli", "connection", "delete", "id", ssid])
        ok, out = run(["nmcli", "connection", "add", "type", "wifi", "ifname",
                       "*", "con-name", ssid, "ssid", ssid, "wifi.hidden",
                       "yes" if security is None else "no", *extra])
        if ok:
            ok, out = run(["nmcli", "--wait", "35", "connection", "up", "id",
                           ssid], 45)
        if ok:
            return True, out
        print(f"wifi: {security} {extra[1:2]}: {out}", flush=True)
        errors.append(out)
    run(["nmcli", "connection", "delete", "id", ssid])
    if security is None:
        return False, "not found"
    refused = [x for x in errors if wifi_reason(x) == "refused"]
    out = (refused or errors)[0]
    if password and wifi_reason(out) == "missing":
        # The network was there a moment ago: this is how a wrong
        # password often reads.
        out = "password? " + out
    return False, out


def wifi_reason(out):
    """refused | missing | failed, from what NetworkManager said."""
    low = out.lower()
    if "secrets" in low or "password" in low:
        return "refused"
    return "missing" if "not found" in low or "could not be found" in low \
        else "failed"


def wifi_country(code):
    """Wi-Fi radios stay blocked until the regulatory country is set."""
    if re.fullmatch(r"[A-Z]{2}", code or ""):
        run(["raspi-config", "nonint", "do_wifi_country", code])
        run(["rfkill", "unblock", "wifi"])
        run(["nmcli", "radio", "wifi", "on"])


HOTSPOT = "PlumeTV-setup"
HOTSPOT_IP = "10.42.0.1"  # NetworkManager's address for shared links


def hotspot_start(ssid, password):
    """A Wi-Fi of our own, for a phone to set the box up."""
    run(["rfkill", "unblock", "wifi"])
    run(["nmcli", "radio", "wifi", "on"])
    run(["nmcli", "connection", "delete", "id", HOTSPOT])
    ok, _ = run(["nmcli", "--wait", "30", "device", "wifi", "hotspot",
                 "con-name", HOTSPOT, "ssid", ssid, "band", "bg",
                 "password", password], 40)
    if ok:  # never come back by itself after a restart
        run(["nmcli", "connection", "modify", HOTSPOT,
             "connection.autoconnect", "no"])
    return ok


def hotspot_stop():
    run(["nmcli", "connection", "delete", "id", HOTSPOT], 20)


def network_status():
    ok, out = run(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device"], 8)
    links = []
    for line in out.splitlines() if ok else []:
        parts = split_terse(line)
        if len(parts) >= 3 and parts[1] == "connected" and \
                parts[0] in ("wifi", "ethernet") and parts[2] != HOTSPOT:
            links.append({"type": parts[0], "name": parts[2]})
    return links


def lan_address():
    ok, out = run(["ip", "-j", "-4", "route", "get", "1.1.1.1"], 5)
    if ok:
        try:
            return json.loads(out)[0].get("prefsrc", "")
        except (ValueError, IndexError):
            pass
    ok, out = run(["hostname", "-I"], 5)
    return out.split()[0] if ok and out.split() else ""


def set_dns(value):
    ok, out = run(["nmcli", "-t", "-f", "UUID,TYPE", "connection",
                   "show", "--active"], 8)
    for line in out.splitlines() if ok else []:
        uuid, kind = (split_terse(line) + [""])[:2]
        if "wireless" not in kind and "ethernet" not in kind:
            continue
        auto = value == "auto"
        run(["nmcli", "connection", "modify", uuid, "ipv4.dns",
             "" if auto else value, "ipv4.ignore-auto-dns",
             "no" if auto else "yes"])
        run(["nmcli", "connection", "up", uuid], 30)


def vpn_list():
    ok, out = run(["nmcli", "-t", "-f", "NAME,TYPE,STATE", "connection",
                   "show"], 8)
    rows = [split_terse(line) for line in out.splitlines()] if ok else []
    return [{"name": r[0], "on": r[2] == "activated"} for r in rows
            if len(r) >= 3 and r[1] in ("wireguard", "vpn")]


def vpn_files():
    found = []
    for base in (Path("/boot/firmware"), MEDIA):
        for pattern in ("*.conf", "*.ovpn", "*/*.conf", "*/*.ovpn"):
            for path in base.glob(pattern) if base.is_dir() else []:
                try:
                    text = path.read_text(errors="replace")[:20000]
                except OSError:
                    continue
                if path.suffix == ".ovpn" or "[Interface]" in text:
                    found.append(path)
    return found


def vpn_import(path):
    kind = "openvpn" if str(path).endswith(".ovpn") else "wireguard"
    return run(["nmcli", "connection", "import", "type", kind,
                "file", str(path)])


# ---- sound ------------------------------------------------------------
def tv_card(text=None):
    """ALSA name of the HDMI output of the boards that have only one."""
    if text is None:
        text = read_text("/proc/asound/cards")
    found = re.search(r"\[(vc4hdmi)\s*\]", text)
    return found[1] if found else None


def sound_report():
    """What Linux knows of the sound outputs and of the TV."""
    out = [f"sound: {line.strip()}" for line in read_text(
        "/proc/asound/cards").splitlines() if "[" in line]
    for path in sorted(Path("/proc/asound").glob("vc4hdmi*/eld#*")):
        out += [f"tv sound: {line}" for line in read_text(path).splitlines()
                if line.startswith(("monitor_present", "eld_valid",
                                    "monitor_name", "sad_count"))]
    for path in sorted(Path("/sys/class/drm").glob("card*-HDMI-A-*")):
        out.append(f"screen: {path.name} {read_text(path / 'status')} "
                   f"{read_text(path / 'enabled')}")
    return out or ["sound: no card"]


def wait_for_sound(card, seconds=3):
    """The previous program may still hold it for a moment."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        state = read_text(f"/proc/asound/{card}/pcm0p/sub0/status")
        if state in ("", "closed"):
            return True
        time.sleep(.1)
    return False


def ready_card(card, percent, muted):
    """The volume of the TV output only exists after a first sound:
    make a silent one, or a film would start at full volume."""
    wait_for_sound(card)
    if not run(["amixer", "-c", card, "sget", "PCM"], timeout=5)[0]:
        run(["aplay", "-q", "-D", f"sysdefault:CARD={card}", "-f",
             "S16_LE", "-r", "48000", "-c", "2", "-d", "1", "/dev/zero"],
            timeout=6)
        set_volume(percent, muted)


def set_volume(percent, muted=False):
    card = tv_card()
    if card:  # exists from the first sound on; same curve as below
        level = 0 if muted or not percent else max(1, round(
            100 * (1 + 60 * math.log10(percent / 100) / 51)))
        run(["amixer", "-q", "-c", card, "sset", "PCM", f"{level}%"],
            timeout=5)
    as_user(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@",
             f"{percent / 100:.2f}"], timeout=5)
    as_user(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@",
             "1" if muted else "0"], timeout=5)


def parse_sinks(text):
    try:
        nodes = json.loads(text)
    except ValueError:
        return []
    out = []
    for node in nodes:
        props = (node.get("info") or {}).get("props") or {}
        if props.get("media.class") == "Audio/Sink":
            out.append({"id": node["id"], "name": props.get("node.name", ""),
                        "card": props.get("alsa.card_name")
                        or props.get("api.alsa.card.name") or "",
                        "label": props.get("node.description")
                        or props.get("node.name", "")})
    return out


def audio_sinks():
    ok, out = as_user(["pw-dump"], timeout=8)
    return parse_sinks(out) if ok else []


def tv_sink(sinks, connected=None):
    """The HDMI output. Left alone, the sound system prefers the
    headphone socket of the Pi 3 and 4, and the TV stays silent."""
    hdmi = [s for s in sinks if "hdmi" in (s["name"] + s["label"]).lower()]
    if len(hdmi) > 1:  # Pi 4 and 5: the socket where the TV is
        if connected is None:
            connected = [re.search(r"HDMI-A-(\d)", str(p)).group(1)
                         for p in Path("/sys/class/drm").glob("card*-HDMI-A-*")
                         if read_text(p / "status") == "connected"]
        for port in connected:
            for sink in hdmi:
                if re.search(rf"hdmi[-_]?{int(port) - 1}\b", " ".join(
                        (sink["name"], sink["label"], sink.get("card", ""))
                        ).lower()):
                    return sink
    return hdmi[0] if hdmi else None


def read_text(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def set_sink(name):
    sinks = audio_sinks()
    sink = tv_sink(sinks) if name == "auto" else next(
        (s for s in sinks if s["name"] == name), None)
    return bool(sink) and as_user(
        ["wpctl", "set-default", str(sink["id"])])[0]


# ---- HDMI-CEC ---------------------------------------------------------
def kernel_key(release):
    """((version numbers), kind of board) of 6.12.47+rpt-rpi-v7."""
    version, _, board = release.partition("+")
    return tuple(int(n) for n in re.findall(r"\d+", version)), board


def kernels(modules="/lib/modules"):
    """What is installed, complete, the newest last."""
    return sorted((p.parent.name for p in Path(modules).glob(
        "*/modules.dep")), key=kernel_key)


def kernel_waiting(modules="/lib/modules", running=None):
    """The newer one that the next start will use, or None."""
    running = running or os.uname().release
    mine = kernel_key(running)
    newer = [k for k in kernels(modules) if kernel_key(k)[1] == mine[1]
             and kernel_key(k)[0] > mine[0]]
    return newer[-1] if newer else None


def old_kernels(modules="/lib/modules", running=None):
    """All but the newest of each board, and the one that runs."""
    newest = {kernel_key(k)[1]: k for k in kernels(modules)}
    keep = {running or os.uname().release, *newest.values()}
    return [k for k in kernels(modules) if k not in keep]


def login_barrier_off(etc="/etc/systemd/system"):
    """Debian holds every session, ours included, until the network is
    there. An empty file of the same name takes that rule away."""
    rule = Path(etc) / "user@.service.d/10-login-barrier.conf"
    if not rule.exists():
        rule.parent.mkdir(parents=True, exist_ok=True)
        rule.touch()


def idle_units(light):
    """Text consoles, smart cards, LVM checks... The start-up chip
    that rpi-eeprom-update cares for exists on Pi 4 and 5 only."""
    return ["keyboard-setup.service", "console-setup.service",
            "openvpn.service", "e2scrub_reap.service",
            "e2scrub_all.timer", "pcscd.socket"] + (
                ["rpi-eeprom-update.service"] if light else [])


def cec_devices():
    return sorted(str(p) for p in Path("/dev").glob("cec*"))


def cec_setup():
    """Register as a playback device so the TV forwards its remote."""
    for dev in cec_devices():
        run(["cec-ctl", "-d", dev, "--playback", "--osd-name", "PlumeTV"], 8)


def cec_wake():
    for dev in cec_devices():
        run(["cec-ctl", "-d", dev, "--to", "0", "--image-view-on"], 8)
        ok, out = run(["cec-ctl", "-d", dev], 8)
        addr = re.search(r"Physical Address\s*:\s*([0-9a-f.]+)", out)
        if ok and addr and addr.group(1) != "f.f.f.f":
            run(["cec-ctl", "-d", dev, "--active-source",
                 f"phys-addr={addr.group(1)}"], 8)


def cec_standby():
    for dev in cec_devices():
        run(["cec-ctl", "-d", dev, "--to", "0", "--standby"], 8)


# ---- Bluetooth --------------------------------------------------------
BT_LINE = re.compile(r"Device ([0-9A-F:]{17}) (.+)$")


def parse_bt(text):
    seen = {}
    for line in text.splitlines():
        m = BT_LINE.search(re.sub(r"\x1b\[[0-9;]*m", "", line).strip())
        if m and not re.fullmatch(r"([0-9A-F]{2}-){5}[0-9A-F]{2}", m.group(2)) \
                and not re.match(r"(RSSI|TxPower|ManufacturerData|UUIDs|"
                                 r"Connected|Paired|Bonded|Trusted|Name|"
                                 r"Alias|ServicesResolved)\b", m.group(2)):
            seen[m.group(1)] = m.group(2)
    return [{"mac": mac, "name": name} for mac, name in seen.items()]


def bt_scan(seconds=10):
    run(["rfkill", "unblock", "bluetooth"])
    run(["bluetoothctl", "power", "on"])
    run(["bluetoothctl", "--timeout", str(seconds), "scan", "on"],
        seconds + 5)
    paired = {d["mac"] for d in
              parse_bt(run(["bluetoothctl", "devices", "Paired"])[1])}
    found = parse_bt(run(["bluetoothctl", "devices"])[1])
    return [{**d, "paired": d["mac"] in paired} for d in found]


def bt_pair(mac):
    if not re.fullmatch(r"([0-9A-F]{2}:){5}[0-9A-F]{2}", mac or ""):
        return False, "bad address"
    run(["bluetoothctl", "--agent", "NoInputNoOutput", "--timeout", "20",
         "pair", mac], 30)
    run(["bluetoothctl", "trust", mac])
    return run(["bluetoothctl", "connect", mac], 25)


def bt_input_nearby():
    """Address of a remote, pad or keyboard waiting to be paired."""
    for found in bt_scan(8):
        if found["paired"]:
            continue
        info = run(["bluetoothctl", "info", found["mac"]], 8)[1]
        if "Icon: input-" in info or "00001812-0000-1000" in info.lower():
            return found["mac"]
    return ""


def bt_remove(mac):
    return run(["bluetoothctl", "remove", mac])


# ---- display ----------------------------------------------------------
def display_modes():
    modes = []
    for path in sorted(Path("/sys/class/drm").glob("card*-HDMI*")):
        try:
            if (path / "status").read_text().strip() != "connected":
                continue
            for line in (path / "modes").read_text().split():
                if re.fullmatch(r"\d+x\d+", line) and line not in modes:
                    modes.append(line)
        except OSError:
            continue
    return modes


def set_resolution(mode):
    """Full profile (labwc): change the output mode live."""
    ok, out = as_user(["wlr-randr"])
    if not ok or not out:
        return False
    output = out.split()[0]
    if mode == "auto":
        return as_user(["wlr-randr", "--output", output, "--preferred"])[0]
    return as_user(["wlr-randr", "--output", output, "--mode", mode])[0]


# ---- drives -----------------------------------------------------------
_mount_lock = threading.Lock()


def mount_drives():
    """Mount every removable partition read/write, never executable."""
    with _mount_lock:
        ok, out = run(["lsblk", "-J", "-o",
                       "PATH,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINT,RM,TRAN"], 8)
        if not ok:
            return []
        drives = []

        def visit(node, usb):
            usb = usb or node.get("tran") == "usb" or node.get("rm") in (
                True, "1")
            for child in node.get("children") or []:
                visit(child, usb)
            fstype = node.get("fstype")
            if not usb or not fstype or "swap" in fstype or \
                    node["path"].startswith("/dev/mmcblk0"):
                return
            label = re.sub(r"[^\w .-]", "_", node.get("label")
                           or node.get("uuid") or "USB").strip(". ") or "USB"
            target = node.get("mountpoint")
            if not target:
                target = str(MEDIA / label)
                Path(target).mkdir(parents=True, exist_ok=True)
                opts = "nosuid,nodev,noexec,noatime"
                if fstype in ("vfat", "exfat", "ntfs", "ntfs3"):
                    opts += f",uid={USER},gid={USER}"
                kind = "ntfs3" if fstype == "ntfs" else fstype
                if not run(["mount", "-t", kind, "-o", opts,
                            node["path"], target], 20)[0]:
                    try:
                        os.rmdir(target)
                    except OSError:
                        pass
                    return
            drives.append({"label": label, "path": target})

        for disk in json.loads(out).get("blockdevices", []):
            visit(disk, False)
        return drives


def eject(path):
    if Path(path).parent != MEDIA:
        return False, "not a removable drive"
    run(["sync"])
    ok, out = run(["umount", path], 30)
    if ok:
        os.rmdir(path)
    return ok, out


def parse_smb_shares(text):
    return [line.split("|")[1] for line in text.splitlines()
            if line.startswith("Disk|") and len(line.split("|")) > 1
            and not line.split("|")[1].endswith("$")]


def _smb_credentials(user, password):
    """Credentials go through a private file, never the command line."""
    path = Path("/run/plumetv-smb")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(f"username={user or 'guest'}\npassword={password}\n")
    return path


def smb_shares(host, user="", password=""):
    cred = _smb_credentials(user, password)
    ok, out = run(["smbclient", "-g", "-A", str(cred), "-L", f"//{host}"], 15)
    return parse_smb_shares(out) if ok else []


def smb_mount(host, share, user="", password=""):
    target = MEDIA / re.sub(r"[^\w.-]", "_", f"{host}-{share}")
    if os.path.ismount(target):
        return True, str(target)
    target.mkdir(parents=True, exist_ok=True)
    cred = _smb_credentials(user, password)
    ok, out = run(["mount", "-t", "cifs", f"//{host}/{share}", str(target),
                   "-o", f"credentials={cred},uid={USER},gid={USER},"
                   "nosuid,nodev,noexec,iocharset=utf8"], 25)
    return ok, str(target) if ok else out


def nas_discover():
    ok, out = run(["avahi-browse", "-rtp", "_smb._tcp"], 12)
    hosts = {}
    for line in out.splitlines() if ok else []:
        parts = line.split(";")
        if len(parts) >= 9 and parts[0] == "=" and parts[2] == "IPv4":
            name = re.sub(r"\\(\d{3})", lambda m: chr(int(m.group(1))),
                          parts[3])
            hosts[parts[7]] = name
    return [{"host": h, "name": n} for h, n in hosts.items()]


# ---- system -----------------------------------------------------------
def set_timezone(zone):
    if (Path("/usr/share/zoneinfo") / zone).is_file() and ".." not in zone:
        run(["timedatectl", "set-timezone", zone])


def service(name, on):
    verb = ["enable", "--now"] if on else ["disable", "--now"]
    return run(["systemctl", *verb, name], 30)[0]


def disk_usage(path="/"):
    try:
        st = os.statvfs(path)
    except OSError:
        return 0, 0
    return (st.f_blocks - st.f_bfree) * st.f_frsize, st.f_blocks * st.f_frsize
