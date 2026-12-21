#!/usr/bin/env python3
"""System backend tests: OTA end-to-end with a fake release server,
player/store/extras logic. No network, no hardware."""
import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from system import extras, ota, player, store as store_mod  # noqa: E402


def make_bundle(version):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for comp in ota.COMPONENTS:
            data = f"{comp} {version}".encode()
            info = tarfile.TarInfo(f"{comp}/file.txt")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        # shell health marker
        data = b"<html></html>"
        info = tarfile.TarInfo("shell/index.html")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
        data = version.encode()
        info = tarfile.TarInfo("VERSION")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class FakeResponse(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class OtaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "opt"
        for comp in ota.COMPONENTS:
            (self.root / comp).mkdir(parents=True)
            (self.root / comp / "file.txt").write_text("old")
        (self.root / "shell" / "index.html").write_text("<html>")
        (self.root / "VERSION").write_text("0.2.0")
        self.bundle = make_bundle("0.3.0")
        digest = hashlib.sha256(self.bundle).hexdigest()
        self.sums = f"{digest}  plumetv-bundle-0.3.0.tar.gz\n".encode()
        releases = [{
            "tag_name": "v0.3.0", "prerelease": False, "draft": False,
            "body": "notes",
            "assets": [
                {"name": "plumetv-bundle-0.3.0.tar.gz",
                 "browser_download_url": "https://x/bundle",
                 "size": len(self.bundle)},
                {"name": "SHA256SUMS",
                 "browser_download_url": "https://x/sums"},
            ]}]
        self.files = {"https://x/bundle": self.bundle,
                      "https://x/sums": self.sums}
        self.releases = releases

        def opener(url):
            if "api.github.com" in url:
                return FakeResponse(json.dumps(self.releases).encode())
            return FakeResponse(self.files[url])

        self.mgr = ota.OtaManager(root=self.root,
                                  state_dir=base / "state",
                                  pubkey=base / "no-key.pem",
                                  opener=opener)

    def tearDown(self):
        self.tmp.cleanup()

    def test_versions(self):
        self.assertEqual(ota.compare_versions("1.0.0", "0.9.9"), 1)
        self.assertEqual(ota.compare_versions("1.0.0-beta", "1.0.0"), -1)
        self.assertEqual(ota.compare_versions("v1.0.0", "1.0.0"), 0)

    def test_channel_filter(self):
        rel = [dict(self.releases[0], prerelease=True)]
        self.assertIsNone(ota.pick_release(rel, "0.2.0", "stable"))
        self.assertIsNotNone(ota.pick_release(rel, "0.2.0", "prerelease"))
        self.assertIsNone(ota.pick_release(rel, "0.3.0", "prerelease"))

    def test_apply_and_rollback(self):
        found = self.mgr.check("stable")
        self.assertEqual(found["version"], "0.3.0")
        result = self.mgr.apply(found)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.mgr.current_version(), "0.3.0")
        self.assertEqual(
            (self.root / "shell" / "file.txt").read_text(), "shell 0.3.0")
        # health ok keeps it
        self.assertEqual(self.mgr.boot_health(True)["action"], "keep")
        # manual rollback restores backup
        self.assertTrue(self.mgr.rollback()["ok"])
        self.assertEqual(self.mgr.current_version(), "0.2.0")

    def test_bad_checksum_refused(self):
        self.files["https://x/sums"] = b"0" * 64 + b"  plumetv-bundle-0.3.0.tar.gz\n"
        found = self.mgr.check("stable")
        result = self.mgr.apply(found)
        self.assertFalse(result["ok"])
        self.assertEqual(self.mgr.current_version(), "0.2.0")

    def test_unhealthy_boots_auto_rollback(self):
        found = self.mgr.check("stable")
        self.assertTrue(self.mgr.apply(found)["ok"])
        self.assertEqual(self.mgr.boot_health(False)["action"], "retry")
        self.assertEqual(self.mgr.boot_health(False)["action"], "retry")
        self.assertEqual(self.mgr.boot_health(False)["action"], "rollback")
        self.assertEqual(self.mgr.current_version(), "0.2.0")

    def test_safe_extract_refuses_traversal(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            info = tarfile.TarInfo("../evil.txt")
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
        evil = Path(self.tmp.name) / "evil.tar.gz"
        evil.write_bytes(buf.getvalue())
        with self.assertRaises(ValueError):
            ota.safe_extract(evil, Path(self.tmp.name) / "out")


class PlayerTest(unittest.TestCase):
    def test_mpv_hwdec_per_model(self):
        self.assertIn("--hwdec=v4l2m2m-copy",
                      player.mpv_command("http://x", "zero"))
        self.assertIn("--hwdec=v4l2request",
                      player.mpv_command("http://x", "pi5"))

    def test_record_copy_no_reencode(self):
        cmd = player.record_command("http://x", "/tmp/a.ts", 60)
        self.assertIn("copy", cmd)
        self.assertEqual(player.recording_filename("France 2", "2026-12-21T20:00"),
                         "France-2-202612212000.ts")

    def test_jellyfin_resume_and_transcode_on_zero(self):
        def opener(req, timeout=0):
            return FakeResponse(json.dumps({"Items": [{
                "Id": "1", "Name": "Film", "Type": "Movie",
                "UserData": {"PlaybackPositionTicks": 600_000_000}}]}
            ).encode())
        client = player.JellyfinClient("http://nas:8096", "tok", "u1",
                                       opener=opener)
        items = client.resume_items()
        self.assertEqual(items[0]["resume_seconds"], 60)
        self.assertIn("VideoCodec=h264", client.playback_url("1", "zero"))
        self.assertIn("Static=true", client.playback_url("1", "pi5"))


class StoreTest(unittest.TestCase):
    def test_web_install_profile_and_uninstall(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = store_mod.Store(root=tmp, data_dir=f"{tmp}/data")
            manifest = {"id": "x-web", "name": "X", "type": "web",
                        "models": ["pi4", "pi5"],
                        "install": {"method": "web-app",
                                    "url": "https://example.com"},
                        "permissions": ["network"], "version": "1"}
            self.assertFalse(st.install(manifest, "zero")["ok"])
            self.assertTrue(st.install(manifest, "pi5")["ok"])
            self.assertTrue(Path(tmp, "data", "x-web", "profile").is_dir())
            self.assertEqual(st.permissions_of("x-web"), ["network"])
            self.assertTrue(st.uninstall("x-web")["ok"])
            self.assertFalse(Path(tmp, "data", "x-web").exists())


class ExtrasTest(unittest.TestCase):
    def test_cast_per_model(self):
        self.assertNotIn("airplay_video", extras.cast_commands("zero"))
        self.assertIn("airplay_video", extras.cast_commands("pi5"))
        self.assertIn("dlna", extras.cast_commands("zero"))

    def test_bluetooth_parse(self):
        devices = extras.parse_bluetooth_devices(
            "Device AA:BB:CC:DD:EE:FF Xbox Controller\nnoise")
        self.assertEqual(devices[0]["name"], "Xbox Controller")

    def test_import_settings(self):
        result = extras.import_settings(
            {"settings": {"theme": "dark", "aiApiKey": "secret",
                          "volume": "loud"}},
            {"theme": "midnight", "volume": 60})
        self.assertEqual(result["settings"]["theme"], "dark")
        self.assertEqual(result["settings"]["volume"], 60)
        self.assertIn("aiApiKey", result["skipped"])

    def test_vpn_and_voice_and_sync(self):
        self.assertTrue(extras.validate_wireguard_config("[Interface]"))
        self.assertEqual(extras.voice_search_query("Recherche Dune"), "dune")
        merged = extras.sync_merge(
            [{"key": "a", "updated": 1}],
            [{"key": "a", "updated": 2, "deleted": True}])
        self.assertEqual(merged, [])

    def test_wallpaper_and_offline(self):
        entries = [{"id": "a", "size_mb": 40, "last_used": 1},
                   {"id": "b", "size_mb": 40, "last_used": 2}]
        self.assertEqual(extras.wallpaper_cache_evictions(entries, 50), ["a"])
        plan = extras.offline_download_plan(
            [{"id": "x", "size_gb": 6, "watched": True},
             {"id": "y", "size_gb": 6, "watched": False}], 8)
        self.assertEqual(plan["keep"], ["y"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
