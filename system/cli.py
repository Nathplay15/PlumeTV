#!/usr/bin/env python3
"""plumetvctl: maintenance from a console or SSH.

  plumetvctl status | check | update | rollback | logs | reset-pin
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from system import ota  # noqa: E402
from system.state import State  # noqa: E402


def main(argv=None, manager=None, data_dir="/var/lib/plumetv"):
    parser = argparse.ArgumentParser(prog="plumetvctl")
    parser.add_argument("cmd", choices=["status", "check", "update",
                                        "rollback", "logs", "reset-pin"])
    cmd = parser.parse_args(argv).cmd
    manager = manager or ota.OtaManager()
    if cmd == "logs":
        return subprocess.call(["journalctl", "-b", "-u", "plumetv-*",
                                "--no-pager", "-n", "200"])
    state = State(data_dir)
    channel = state.settings["updateChannel"]
    if cmd == "reset-pin":  # must be done with plumetv-core stopped
        for key in [k for k in state.secrets
                    if k == "parental" or k.startswith("pin:")]:
            state.set_secret(key, None)
        out = {"ok": True}
    elif cmd == "status":
        out = {**manager.status(), "model": state.model}
    elif cmd == "check":
        out = {"available": manager.check(channel)}
    elif cmd == "update":
        found = manager.check(channel)
        out = manager.apply(found) if found else {"ok": True,
                                                  "up_to_date": True}
    else:
        out = manager.rollback()
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if out.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
