#!/usr/bin/env python3
"""plumetvctl — PlumeTV system command line (OTA, store, cast, BT).

Used by systemd units and Settings; safe to run by hand over SSH.
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, "/opt/plumetv")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from system import extras, ota, player, store as store_mod  # noqa: E402


def _print(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="plumetvctl")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ota-status")
    p.add_argument("--root", default="/opt/plumetv")
    p.add_argument("--state-dir", default="/var/lib/plumetv/ota")

    p = sub.add_parser("ota-check")
    p.add_argument("--channel", choices=["stable", "prerelease"],
                   default="stable")
    p.add_argument("--root", default="/opt/plumetv")
    p.add_argument("--state-dir", default="/var/lib/plumetv/ota")

    p = sub.add_parser("ota-apply")
    p.add_argument("--channel", choices=["stable", "prerelease"],
                   default="stable")
    p.add_argument("--root", default="/opt/plumetv")
    p.add_argument("--state-dir", default="/var/lib/plumetv/ota")

    p = sub.add_parser("ota-rollback")
    p.add_argument("--root", default="/opt/plumetv")
    p.add_argument("--state-dir", default="/var/lib/plumetv/ota")

    p = sub.add_parser("ota-health")
    p.add_argument("--root", default="/opt/plumetv")
    p.add_argument("--state-dir", default="/var/lib/plumetv/ota")

    p = sub.add_parser("store-list")
    p.add_argument("--data-dir", default="/var/lib/plumetv/apps")

    p = sub.add_parser("cast-commands")
    p.add_argument("--model", default="zero")

    p = sub.add_parser("play")
    p.add_argument("url")
    p.add_argument("--model", default="zero")

    p = sub.add_parser("record")
    p.add_argument("url")
    p.add_argument("dest")
    p.add_argument("--duration", type=int)

    args = parser.parse_args(argv)

    if args.cmd.startswith("ota-"):
        mgr = ota.OtaManager(root=args.root, state_dir=args.state_dir)
        if args.cmd == "ota-status":
            _print(mgr.status())
        elif args.cmd == "ota-check":
            found = mgr.check(args.channel)
            _print({"available": found,
                    "version": mgr.current_version()})
        elif args.cmd == "ota-apply":
            found = mgr.check(args.channel)
            if not found:
                _print({"ok": True, "up_to_date": True,
                        "version": mgr.current_version()})
                return 0
            result = mgr.apply(found, progress=lambda done, total:
                               print(f"\r{done}/{total}", end="",
                                     file=sys.stderr))
            _print(result)
            return 0 if result.get("ok") else 1
        elif args.cmd == "ota-rollback":
            _print(mgr.rollback())
        elif args.cmd == "ota-health":
            healthy = os.path.exists(
                os.path.join(args.root, "shell", "index.html"))
            _print(mgr.boot_health(healthy))
        return 0
    if args.cmd == "store-list":
        _print(store_mod.Store(data_dir=args.data_dir).installed())
    elif args.cmd == "cast-commands":
        _print(extras.cast_commands(args.model))
    elif args.cmd == "play":
        return subprocess.call(player.mpv_command(args.url, args.model))
    elif args.cmd == "record":
        return subprocess.call(player.record_command(
            args.url, args.dest, args.duration))
    return 0


if __name__ == "__main__":
    sys.exit(main())
