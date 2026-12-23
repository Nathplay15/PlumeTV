"""VLC, the video player of the small boards (Pi Zero, Zero 2, 3).

Raspberry Pi maintains its own VLC, which decodes with the video chip
and draws straight on the screen: the one its documentation gives for
systems without a desktop. Here it has no window and no menu; it is
driven through its remote-control socket.
"""
import re
import socket

from system.player import EQ_BANDS, EQ_PRESETS, RUNTIME, SUB_COLOR

SOCKET = f"{RUNTIME}/vlc.sock"
NOTE = f"{RUNTIME}/note.txt"
PACKAGES = ["vlc-bin", "vlc-plugin-base"]
BANDS = (60, 170, 310, 600, 1000, 3000, 6000, 12000, 14000, 16000)
SUB_SIZE = {"small": 20, "medium": 16, "large": 12, "xlarge": 9}
KEYS = {"ok": "key key-play-pause", "play": "key key-play-pause",
        "left": "key key-jump-short", "right": "key key-jump+medium",
        "menu": "key key-subtitle-track", "pageup": "prev",
        "pagedown": "next"}


def equalizer(preset):
    """Our five gains, spread over the ten bands of VLC."""
    gains = EQ_PRESETS.get(preset, EQ_PRESETS["flat"])
    if not any(gains):
        return []
    near = [min(range(len(EQ_BANDS)), key=lambda n: abs(EQ_BANDS[n] - f))
            for f in BANDS]
    return ["--audio-filter=equalizer",
            "--equalizer-bands=" + " ".join(str(gains[n]) for n in near)]


def command(url, settings, title="", start=0, live=False, sound="",
            agent="", subs=(), card=None, note=False,
            sound_track=None, text_track=None):
    """card: ALSA name of the TV, None for the sound server."""
    cmd = ["vlc", "-I", "dummy", "--extraintf", "oldrc",
           "--rc-unix", SOCKET, "--rc-fake-tty", "--no-media-library",
           "--no-interact", "--play-and-exit", "--quiet", "--fullscreen",
           "--no-volume-save", "--no-metadata-network-access",
           "--vout=drm_vout,any", "--short-jump-size=10",
           "--medium-jump-size=30",
           f"--network-caching={3000 if live else 2000}",
           f"--audio-desync={settings['audioDelayMs']}",
           f"--freetype-rel-fontsize={SUB_SIZE[settings['subtitleSize']]}",
           "--freetype-color=%d" % int(
               SUB_COLOR[settings["subtitleColor"]][1:], 16)]
    if card:
        cmd += ["--aout=alsa,any", "--alsa-audio-device=" + (
            f"hdmi:CARD={card},DEV=0" if settings["passthrough"]
            else f"sysdefault:CARD={card}")]
    if settings["passthrough"]:
        cmd.append("--spdif")
    else:
        cmd += equalizer(settings["eqPreset"])
    if agent:
        cmd.append(f"--http-user-agent={agent}")
    extra = [sound] if sound else []
    if settings["subtitles"]:
        extra += subs
    else:
        cmd.append("--sub-track=99")
        cmd.append("--no-sub-autodetect-file")
    if sound_track is not None:
        cmd.append(f"--audio-track={sound_track}")
    if text_track is not None and settings["subtitles"]:
        cmd.append(f"--sub-track={text_track}" if text_track >= 0
                   else "--sub-track=99")
    if extra:
        cmd.append("--input-slave=" + "#".join(
            x.replace("#", "%23") for x in extra))
    if note:  # a timer runs: its text can appear above the film
        cmd += ["--sub-source=marq", f"--marq-file={NOTE}",
                "--marq-refresh=1000", "--marq-position=8"]
    if title:
        cmd.append(f"--meta-title={title}")
    if start:
        cmd.append(f"--start-time={int(start)}")
    if live:
        cmd.append("--loop")
    return [*cmd, "--", url]


def tell(*lines, path=SOCKET, wait=0):
    """Send orders; with wait, what VLC answers within that time."""
    out = b""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(str(path))
            s.sendall(("\n".join(lines) + "\n").encode())
            if wait:
                s.settimeout(wait)
                while data := s.recv(4096):
                    out += data
    except OSError:
        pass
    return out.decode("utf-8", "replace")


def health(path=SOCKET, wait=.4):
    """Seconds played, length, pictures shown, sounds played and lost
    pictures; None when VLC does not answer."""
    text = tell("get_time", "get_length", "stats", path=path, wait=wait)
    numbers = re.findall(r"^(?:> )*(\d+)\s*$", text, re.M)

    def stat(name):
        found = re.search(rf"{name}\s*:\s*(\d+)", text)
        return int(found[1]) if found else 0
    if "statistical" not in text:
        return None
    here, length = ([int(n) for n in numbers[:2]] + [0, 0])[:2]
    return {"position": here, "duration": length,
            "shown": stat("frames displayed"),
            "decoded": stat("video decoded"),
            "heard": stat("buffers played"), "lost": stat("frames lost")}
