"""Sentences said to the phone: "open Netflix", "louder", "TF1", or
anything to look for. The phone turns the voice into text itself;
nothing is recorded here."""
import re
import urllib.parse

from .widgets import fold

# First words of each order, without accents, in six languages.
WORDS = {
    "open": "ouvre|ouvrir|lance|lancer|demarre|mets|met|regarder|va sur|open|"
            "launch|start|watch|go to|put on|abre|abrir|pon|inicia|offne|"
            "starte|schalte|apri|avvia|metti|abra|inicie|ponha|liga",
    "search": "cherche|chercher|recherche|trouve|trouver|search|search for|"
              "find|look for|busca|buscar|encuentra|suche|suche nach|finde|"
              "cerca|trova|procura|procurar|pesquisa",
    "pause": "pause|mets la pause|mets sur pause|mets pause|met pause|en pause|pausa|pausieren|"
             "metti in pausa",
    "play": "lecture|reprends|reprendre|continue|play|resume|reproducir|"
            "reanudar|weiter|fortsetzen|riprendi|continua|continuar|retoma",
    "stop": "stop|arrete|arreter|quitte|quitter|ferme|close|quit|exit|para|"
            "parar|cierra|stopp|beenden|ferma|chiudi|pare|fecha",
    "louder": "plus fort|monte le son|augmente le son|monte le volume|"
              "louder|volume up|turn it up|mas alto|sube el volumen|lauter|"
              "piu forte|alza il volume|mais alto|aumenta o volume",
    "softer": "moins fort|baisse le son|baisse le volume|plus bas|quieter|"
              "softer|volume down|turn it down|mas bajo|baja el volumen|"
              "leiser|piu piano|abbassa il volume|mais baixo|baixa o volume",
    "mute": "coupe le son|muet|silence|mute|silencio|stumm|ton aus|muto|"
            "silenzio|sem som|mudo",
    "home": "accueil|retour a l'accueil|page d'accueil|home|go home|inicio|"
            "startseite|pagina iniziale|pagina inicial",
    "sleep": "eteins|eteins la tele|eteindre|bonne nuit|turn off|"
             "turn off the tv|good night|apaga|apaga la tele|buenas noches|"
             "ausschalten|gute nacht|spegni|buonanotte|desliga|boa noite"}
SMALL = re.compile(r"^(?:moi |me |mir |mi |la chaine |le film |la serie |"
                   r"le |la |les |l'|l’|the |a |el |los |las |der |die |das |"
                   r"il |lo |gli |o |os |as |sur |on |auf |su |em |en )+")


def understand(text):
    """(order, what it is about). "say" when it is only a name."""
    plain = fold(text).strip(" .!?…").replace("’", "'")
    for order, words in WORDS.items():
        if order not in ("open", "search") and plain in words.split("|"):
            return order, ""
    for order in ("search", "open"):
        for start in sorted(WORDS[order].split("|"), key=len, reverse=True):
            if plain.startswith(start + " "):
                # The words as they were said, accents included.
                rest = text.strip(" .!?…")[len(start) + 1:]
                cut = SMALL.match(fold(rest))
                return order, rest[cut.end():] if cut else rest
    return "say", text.strip(" .!?…")


def same(name):
    """"France 2" and "france2" are one name."""
    return re.sub(r"[^a-z0-9]", "", fold(name))


def find(core, text):
    """The installed app or the channel of this name."""
    want = same(text)
    if not want:
        return None
    apps = [a["id"] for a in core.ordered_apps() if want in (
        same(core.app_name(a["id"])), same(a["name"]))]
    if apps:
        return "open", {"id": apps[0]}
    names = {same(c["name"]): c["id"] for c in reversed(core.channels)}
    for name in (want, want + "hd", "la" + want):
        if name in names:
            return "channel", {"id": names[name]}
    return None


def obey(core, text):
    """What was said, done. Returns the order that was understood."""
    order, about = understand(text)
    if order in ("louder", "softer"):
        core.action("volume", {"delta": 10 if order == "louder" else -10})
    elif order == "mute":
        core.action("volume", {"mute": True})
    elif order == "home":
        core.stop_running()
        core.emit("home")
    elif order == "sleep":
        core.action("standby", {})
    elif order in ("pause", "play"):
        core.play_pause(order)
    elif order == "stop":
        core.stop_running()
        core.emit("refresh")
    else:
        target = find(core, about) if order != "search" else None
        if target:
            core.from_afar(*target)
        else:
            core.stop_running()
            core.emit("go", path="search?q=" + urllib.parse.quote(about))
            order = "search"
    return order
