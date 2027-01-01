"""Old consoles, ready to play: the right emulator for each file, pads
known without a set-up, box pictures, and the game found as it was left.
The games themselves are never provided: they are the owner's."""
import re
import urllib.parse
from pathlib import Path

from .widgets import act, item, row, screen

# extension: (RetroArch core, console, its name for the pictures)
CONSOLES = {
    "nes": ("nestopia", "NES", "Nintendo - Nintendo Entertainment System"),
    "fds": ("nestopia", "Famicom Disk", "Nintendo - Family Computer Disk "
            "System"),
    "sfc": ("bsnes_mercury_performance", "Super Nintendo",
            "Nintendo - Super Nintendo Entertainment System"),
    "gb": ("gambatte", "Game Boy", "Nintendo - Game Boy"),
    "gbc": ("gambatte", "Game Boy Color", "Nintendo - Game Boy Color"),
    "gba": ("mgba", "Game Boy Advance", "Nintendo - Game Boy Advance"),
    "vb": ("mednafen_vb", "Virtual Boy", "Nintendo - Virtual Boy"),
    "nds": ("desmume", "Nintendo DS", "Nintendo - Nintendo DS"),
    "ws": ("mednafen_wswan", "WonderSwan", "Bandai - WonderSwan"),
    "wsc": ("mednafen_wswan", "WonderSwan Color",
            "Bandai - WonderSwan Color"),
    "pce": ("mednafen_pce_fast", "PC Engine",
            "NEC - PC Engine - TurboGrafx 16"),
    "cue": ("mednafen_psx", "PlayStation", "Sony - PlayStation"),
    "chd": ("mednafen_psx", "PlayStation", "Sony - PlayStation")}
CONSOLES["smc"] = CONSOLES["sfc"]
CONSOLES["sgb"] = CONSOLES["gb"]
CORES = {c[0] for c in CONSOLES.values()}
# What a board is too slow for.
HEAVY = {"zero": {"mednafen_psx", "desmume", "bsnes_mercury_performance"},
         "zero2": {"mednafen_psx", "desmume", "bsnes_mercury_performance"},
         "pi3": {"mednafen_psx", "desmume"}}
PACKAGES = {"nestopia": "nestopia", "gambatte": "gambatte", "mgba": "mgba",
            "mednafen_pce_fast": "beetle-pce-fast",
            "mednafen_vb": "beetle-vb", "mednafen_wswan": "beetle-wswan",
            "mednafen_psx": "beetle-psx", "desmume": "desmume",
            "bsnes_mercury_performance": "bsnes-mercury-performance"}
THUMBS = "https://thumbnails.libretro.com"
SETTINGS = """# Written by PlumeTV at each start of a game.
input_joypad_driver = "sdl2"
input_autodetect_enable = "true"
input_enable_hotkey_btn = "nul"
input_menu_toggle_gamepad_combo = "{combo}"
input_menu_toggle = "f10"
input_exit_emulator = "escape"
quit_press_twice = "false"
savestate_auto_save = "true"
savestate_auto_load = "true"
savestate_directory = "{saves}"
savefile_directory = "{saves}"
video_fullscreen = "true"
video_smooth = "false"
video_font_enable = "true"
menu_driver = "{menu}"
audio_driver = "{audio}"
pause_nonactive = "false"
config_save_on_exit = "false"
"""


def packages(model):
    heavy = HEAVY.get(model, set())
    return ["retroarch", "retroarch-assets", "libretro-core-info"] + [
        f"libretro-{deb}" for core, deb in sorted(PACKAGES.items())
        if core not in heavy]


def settings(saves, light):
    """menu: the plain one costs nothing to a small board."""
    return SETTINGS.format(
        saves=saves, combo="4",  # Start and Select together
        menu="rgui" if light else "ozone",
        audio="alsa" if light else "pulse")


def cover(path):
    """Picture of the box, by the usual name of the game files."""
    name = re.sub(r"[&*/:`<>?\\|]", "_", path.stem)
    system = CONSOLES[path.suffix.lower()[1:]][2]
    return f"{THUMBS}/{urllib.parse.quote(system)}/Named_Boxarts/" \
           f"{urllib.parse.quote(name)}.png"


def title(path):
    """"Zelda (Europe) (Rev 1) [!]" is Zelda."""
    return re.sub(r"\s*[(\[][^)\]]*[)\]]", "", path.stem).strip() or path.stem


def games(core):
    """{console: [path]} of the "roms" folders of every drive."""
    heavy, found = HEAVY.get(core.state.model, set()), {}
    for base in core.media_roots():
        for name in ("roms", "ROMs", "Roms", "ROMS"):
            folder = Path(base) / name
            if not folder.is_dir():
                continue
            for p in sorted(folder.rglob("*"))[:5000]:
                kind = CONSOLES.get(p.suffix.lower()[1:])
                if kind and kind[0] not in heavy and \
                        not p.name.startswith("."):
                    found.setdefault(kind[1], {})[str(p.resolve())] = p
            if found:
                break
    return {k: list(v.values()) for k, v in sorted(found.items())}


def game(path):
    engine = CONSOLES[path.suffix.lower()[1:]][0]
    return item(title(path), act("rom", path=str(path), engine=engine),
                icon="game", id=str(path), image=cover(path))


def page(core, path, query):
    t, name = core.state.t, core.app_name("retrogaming")
    busy = "install:retrogaming" in core.jobs
    if core.which("retroarch") is None:
        return screen(name, [row("", [item(
            t("installing" if busy else "install"),
            None if busy else act("apt_app", id="retrogaming"),
            icon="download", subtitle="RetroArch · ~150 MB")], "wide")],
            refresh=3 if busy else None)
    found = core.cached("roms", 20, lambda: games(core))
    here = {str(p) for v in found.values() for p in v}
    last = [Path(p) for p in core.state.profile.get("games", [])
            if p in here]
    return screen(name, [row(t("resume"), [game(p) for p in last], "poster")]
                  + [row(k, [game(p) for p in v[:200]], "poster")
                     for k, v in found.items()],
                  subtitle=t("retro_menu") if found else None,
                  empty=t("put_roms"), refresh=None if found else 6)
