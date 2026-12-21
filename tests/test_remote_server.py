#!/usr/bin/env python3
"""Tests for tools/remote_server.py (stdlib only)."""
import json
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import remote_server  # noqa: E402


def request(base, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        base + path, data=data,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, res.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), remote_server.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, body = request(base, "/")
        assert status == 200 and "PlumeTV" in body, body
        print("OK   remote page served")

        status, _ = request(base, "/api/key", {"key": "ArrowUp"})
        assert status == 200
        status, _ = request(base, "/api/key", {"key": "Enter"})
        assert status == 200
        status, body = request(base, "/api/keys")
        assert json.loads(body)["keys"] == ["ArrowUp", "Enter"], body
        print("OK   keys queued and drained in order")

        status, _ = request(base, "/api/key", {"key": "rm -rf /"})
        assert status == 400
        print("OK   non-allow-listed key rejected")

        status, _ = request(base, "/api/text", {"text": "bonjour 🎬"})
        assert status == 200
        status, body = request(base, "/api/keys")
        assert json.loads(body)["texts"] == ["bonjour 🎬"], body
        print("OK   typed text queued for the TV keyboard")

        status, _ = request(base, "/api/text", {"text": "x" * 501})
        assert status == 400
        print("OK   oversized text rejected")

        status, _ = request(base, "/nope")
        assert status == 404
        print("OK   unknown path 404")
    finally:
        server.shutdown()
    print("\nRemote server tests passed.")


if __name__ == "__main__":
    main()
