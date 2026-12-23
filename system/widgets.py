"""Tiny vocabulary shared by both front-ends.

The core describes screens as JSON; the web shell (Pi 4/5) and the
native shell (Pi Zero/Zero 2/3) only draw them. An item opens
{"screen": path} or runs {"action": name, "args": {...}}, optionally
after a "prompt" (text entry) or a "confirm" question.
"""


def go(path):
    return {"screen": path}


def act(name, prompt=None, confirm=None, **args):
    out = {"action": name, "args": args}
    if prompt:
        out["prompt"] = prompt
    if confirm:
        out["confirm"] = confirm
    return out


def ask(title, initial="", secret=False, digits=False, show=False):
    """secret: a password; show: readable while it is typed."""
    return {"title": title, "initial": initial, "secret": secret,
            "digits": digits, "show": show}


def item(title, open=None, **kw):
    """kw: subtitle, image, icon, color, badge, progress, value, menu,
    id, control. Empty values are dropped to keep the JSON small."""
    out = {"title": str(title), "open": open, **kw}
    out.setdefault("id", str(title))
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def row(title, items, style="app"):
    """style: app | poster | channel | wide | list | photo"""
    return {"title": title, "items": items, "style": style}


def screen(title, rows=None, **kw):
    """kw: subtitle, hero, empty, layout (rows | text | slideshow),
    text, icon, refresh (seconds)."""
    return {"title": title, "rows": [r for r in rows or [] if r["items"]],
            "layout": "rows", **{k: v for k, v in kw.items()
                                 if v is not None}}
