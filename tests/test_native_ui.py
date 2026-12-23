"""The Pi Zero / Zero 2 / Pi 3 interface, on an invisible screen."""
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
try:
    from PIL import features
    import pygame
except ImportError:
    pygame = None
from demo_server import demo_core  # noqa: E402
from system import server, session  # noqa: E402


@unittest.skipUnless(pygame, "pygame or Pillow not installed")
class NativeTest(unittest.TestCase):
    def start(self, model="zero", new=False, language="fr"):
        from system import native_ui
        self.core = demo_core(model, new, language=language)
        srv = server.make_server(self.core, ("127.0.0.1", 0),
                                 server.TvHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        patch = mock.patch.object(
            session, "API", f"http://127.0.0.1:{srv.server_address[1]}")
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(pygame.display.quit)
        self.ui = native_ui.UI(model=model, size=(1280, 720))
        self.ui.start()
        self.until(lambda: self.ui.view)

    def until(self, test, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            self.ui.poke()
            self.assertTrue(self.ui.step())
            if test():
                return
        self.fail(f"timeout on {self.ui.stack}")

    def press(self, *names):
        for name in names:
            self.ui.press(name)
            self.ui.step()

    def go(self, path):
        self.ui.view = None
        self.ui.stack = [{"path": path}]
        self.ui.tab = None
        self.ui.show()
        self.until(lambda: self.ui.view)

    def focused(self):
        return self.ui.spots[self.ui.focus].item

    def test_every_item_is_reachable(self):
        """Breadth-first walk with the arrows only."""
        self.start()
        for path in ("home", "store", "settings", "settings/sound", "live",
                     "app/meteo"):
            self.go(path)
            seen, todo = {self.ui.focus}, [self.ui.focus]
            while todo:
                at = todo.pop()
                for way in ("up", "down", "left", "right"):
                    self.ui.focus = at
                    for row in self.ui.rows:
                        row.pop("last", None)
                    n = self.ui.neighbour(way)
                    if n is not None and n not in seen:
                        seen.add(n)
                        todo.append(n)
            self.assertEqual(len(seen), len(self.ui.spots), path)

    def test_back_always_ends_on_home(self):
        self.start()
        self.press("up")
        self.assertIsNotNone(self.ui.tab)
        self.go("settings")
        self.press("ok")
        self.until(lambda: len(self.ui.stack) == 2)
        self.press("back", "back")
        self.assertEqual(self.ui.stack, [{"path": "home"}])

    def test_slow_picture_does_not_repeat_a_key(self):
        self.start()
        ui, seen = self.ui, []
        ui.dirty = False

        def key(kind):
            pygame.event.post(pygame.event.Event(
                kind, key=pygame.K_RIGHT, unicode="", mod=0))
        with mock.patch.object(ui, "press", seen.append):
            key(pygame.KEYDOWN)
            ui.step()
            time.sleep(.5)  # released while a picture was drawn
            key(pygame.KEYUP)
            ui.step()
            self.assertEqual(seen, ["right"])
            key(pygame.KEYDOWN)
            end = time.time() + .7
            while time.time() < end:
                ui.step()
            key(pygame.KEYUP)
            ui.step()
        self.assertGreater(len(seen), 2)  # held down: goes on

    def test_screen_mode_suits_a_small_board(self):
        from system.native_ui import small_mode
        self.assertEqual(small_mode([(5120, 2160), (1920, 1080),
                                     (1280, 768), (640, 480)]), (1280, 768))
        self.assertEqual(small_mode([(3840, 2160), (1920, 1080)]),
                         (1920, 1080))

    def test_range_toggle_and_choice(self):
        self.start()
        self.go("settings/sound")
        self.ui.set_focus(0)
        before = self.core.state.settings["volume"]
        self.press("right")
        self.until(lambda: self.core.state.settings["volume"] == before + 5)
        self.until(lambda: not self.ui.busy)
        self.press("down", "down", "ok")
        self.assertEqual(len(self.ui.layers), 1)
        self.press("back")
        self.assertFalse(self.ui.layers)

    def test_search_keyboard(self):
        self.start()
        self.go("search")
        for char in "arte":
            for r, row in enumerate(self.ui.search["kb"].rows):
                if char in row:
                    self.ui.search["kb"].at = [r, row.index(char)]
            self.press("ok")
        self.assertEqual(self.ui.search["text"], "arte")
        self.until(lambda: any(s.item["title"].startswith("Arte")
                               for s in self.ui.spots))

    def test_first_start(self):
        self.start(new=True)
        self.assertTrue(self.ui.view["wizard"])
        self.press("back")  # cannot leave by accident
        self.assertTrue(self.ui.view["wizard"])
        self.press("ok")
        self.until(lambda: self.ui.stack[-1]["path"] != "welcome")

    def test_player_gets_the_screen_then_gives_it_back(self):
        self.start()
        ui = self.ui

        def player():
            ui.before()
            self.free = not pygame.display.get_init()
            ui.after()
        thread = threading.Thread(target=player)
        thread.start()
        self.until(lambda: not thread.is_alive())
        self.assertTrue(self.free)
        self.assertTrue(pygame.display.get_init())

    def test_saver_alarm_volume_and_events_draw(self):
        self.start()
        for event in ({"type": "volume", "volume": 40, "muted": False},
                      {"type": "toast", "text": "✓ Bonjour"},
                      {"type": "sleep"}, {"type": "key", "key": "ok"}):
            self.ui.on_event(event)
            self.ui.frame()
        self.assertIsNone(self.ui.saver)
        with mock.patch("subprocess.Popen", side_effect=OSError):
            self.ui.on_event({"type": "alarm", "text": "7:00"})
        self.ui.frame()
        self.press("ok")
        self.assertFalse(self.ui.layers)
        self.ui.saver = {"x": .5, "y": .5}
        self.ui.frame()

    def test_every_language_draws(self):
        self.start()
        for lang in self.core.languages():
            code = lang if isinstance(lang, str) else lang["code"]
            self.core.state.settings["language"] = code
            self.ui.boot = session.api("/api/boot")
            self.ui.measure()
            self.ui.frame()

    @unittest.skipUnless(pygame and features.check("raqm"), "no raqm")
    def test_arabic_mirrors(self):
        self.start(language="ar")
        first = self.ui.focus
        self.press("left")
        self.assertEqual(self.ui.focus, first + 1)


if __name__ == "__main__":
    unittest.main()
