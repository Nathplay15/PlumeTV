"""Home Assistant: lights and scenes with the remote, a scene when a
film starts or ends, and messages of the home on the TV.

The box talks to the official REST API with a token that the owner
makes in Home Assistant. The other way, Home Assistant posts to
/api/notify of the box with a key shown in Settings."""
import urllib.parse

from .widgets import act, ask, go, item, row, screen

# What a remote can usefully press, and what it does.
KINDS = {"scene": ("turn_on", "star"), "light": ("toggle", "sun"),
         "switch": ("toggle", "power"), "fan": ("toggle", "fog"),
         "cover": ("toggle", "display"), "lock": ("", "lock"),
         "script": ("turn_on", "play"), "input_boolean": ("toggle", "check"),
         "climate": ("toggle", "weather")}
MOMENTS = ("play", "stop")
STATES = {"on": "on", "off": "off", "open": "ha_open", "closed": "ha_closed",
          "locked": "ha_locked", "unlocked": "ha_unlocked"}


class Home:
    def __init__(self, http, base, token):
        base = base.strip().rstrip("/")
        self.base = base if "://" in base else f"http://{base}"
        if urllib.parse.urlsplit(self.base).port is None and \
                self.base.startswith("http://"):
            self.base += ":8123"
        self.http, self.token = http, token.strip()

    def ask(self, path, body=None, timeout=8):
        return self.http.json(f"{self.base}/api/{path}", {
            "Authorization": f"Bearer {self.token}"}, body, timeout)

    def things(self):
        """{kind: [state]} of what can be pressed here."""
        found = {}
        for state in self.ask("states"):
            kind = state["entity_id"].split(".")[0]
            if kind in KINDS and state.get("state") != "unavailable":
                found.setdefault(kind, []).append(state)
        for states in found.values():
            states.sort(key=lambda s: name(s).lower())
        return found

    def press(self, entity):
        kind = entity.split(".")[0]
        do = KINDS[kind][0]
        if not do:
            raise ValueError(f"{kind} is only shown")
        self.ask(f"services/{kind}/{do}", {"entity_id": entity})


def name(state):
    return (state.get("attributes") or {}).get("friendly_name") or \
        state["entity_id"].split(".", 1)[1].replace("_", " ")


def client(core):
    saved = core.state.secrets.get("homeassistant")
    return Home(core.http, saved["base"], saved["token"]) if saved else None


def page(core, path, query):
    t, home = core.state.t, client(core)
    title = "Home Assistant"
    if not home:
        draft = core.drafts.setdefault("homeassistant", {})
        return screen(title, [row(t("sign_in"), [
            item(t("server"), act("draft", ask(t("server"), draft.get(
                "server", core.lan_prefix())), form="homeassistant",
                field="server"), icon="nas",
                subtitle=draft.get("server") or "192.168.1.10:8123"),
            item(t("ha_token"), act("draft", ask(t("ha_token"), secret=True),
                                    form="homeassistant", field="token"),
                 icon="key", subtitle="●" * min(12, len(
                     draft.get("token", "")))),
            item(t("sign_in"), act("ha_login"), icon="check")], "list")],
            subtitle=t("ha_help"))
    chosen = core.state.data.get("homeassistant", {})
    things = home.things()
    if path[:1] == ["moment"] and path[1:2] and path[1] in MOMENTS:
        ready = [*things.get("scene", []), *things.get("script", [])]
        return screen(t(f"ha_{path[1]}"), [row("", [item(
            t("without"), act("ha_moment", moment=path[1], entity=""),
            icon="stop", id="none",
            badge=None if chosen.get(path[1]) else "✓")] + [item(
                name(s), act("ha_moment", moment=path[1],
                             entity=s["entity_id"]), icon="star",
                id=s["entity_id"], badge="✓" if chosen.get(path[1]) ==
                s["entity_id"] else None) for s in ready], "tile")],
            subtitle=None if ready else t("ha_no_scene"))
    names = {s["entity_id"]: name(s) for v in things.values() for s in v}
    rows = [row(t(f"ha_{kind}"), [item(
        name(s), act("ha_press", entity=s["entity_id"]) if do else None,
        icon=icon, id=s["entity_id"], subtitle=None if kind in (
            "scene", "script") else STATES.get(s["state"]) and t(
                STATES[s["state"]]) or s["state"],
        color="#f5a524" if s["state"] == "on" and kind == "light" else None)
        for s in things.get(kind, [])[:60]], "tile")
        for kind, (do, icon) in KINDS.items()]
    rows.append(row(t("ha_films"), [item(
        t(f"ha_{m}"), go(f"app/home-assistant/moment/{m}"), id=m,
        icon="play" if m == "play" else "stop",
        value=names.get(chosen.get(m), t("without"))) for m in MOMENTS]
        + [item(t("ha_messages"), go("app/home-assistant/messages"),
                icon="phone", id="messages"),
           item(t("sign_out"), act("forget", key="homeassistant"),
                icon="lock", id="out")], "list"))
    if path[:1] == ["messages"]:
        return messages(core)
    return screen(title, rows)


def messages(core):
    """What to paste in Home Assistant."""
    from . import device
    t = core.state.t
    return screen(t("ha_messages"), [row("", [item(t("ha_try"), act(
        "ha_try"), icon="play")], "wide")], hero={
            "title": t("ha_messages"), "icon": "phone",
            "text": f"{t('ha_messages_help')}\n"
            f"http://{device.lan_address() or '…'}:8090/api/notify\n"
            f"{t('ha_key')} : {core.notify_key()}"})
