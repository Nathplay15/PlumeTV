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

    def box(self, prompt, done):
        from system.native_ui import TypeBox
        return TypeBox(self.ui, prompt, done)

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

    def test_ok_held_opens_the_options(self):
        self.start()
        ui = self.ui

        def key(kind):
            pygame.event.post(pygame.event.Event(
                kind, key=pygame.K_RETURN, unicode="", mod=0))
        self.assertTrue(ui.spots[ui.focus].item.get("menu"))
        with mock.patch.object(ui, "activate") as opened:
            key(pygame.KEYDOWN)
            ui.step()
            opened.assert_not_called()
            key(pygame.KEYUP)
            ui.step()
            opened.assert_called_once()  # a short press
            key(pygame.KEYDOWN)
            end = time.time() + 1.2
            while time.time() < end:
                ui.step()
            key(pygame.KEYUP)
            ui.step()
            opened.assert_called_once()
        self.assertEqual(len(ui.layers), 1)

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

    def test_every_key_of_a_real_keyboard(self):
        """0.3.0 on a Pi 3: any letter restarted the set-up."""
        self.start(new=True)
        for path in ("welcome", "welcome/wifi", "home", "search"):
            self.go(path)
            for typing in (False, True):
                for name in dir(pygame):
                    if not name.startswith("K_"):
                        continue
                    self.ui.layers.clear()
                    if typing:
                        self.ui.layers.append(self.box(
                            {"title": "Test"}, lambda v: None))
                    key = getattr(pygame, name)
                    for code in (key, 1 << 30 | 261):
                        self.ui.handle(pygame.event.Event(
                            pygame.KEYDOWN, key=code, mod=0,
                            unicode=chr(key) if key < 127 else ""))
                self.ui.frame()

    def test_a_mistake_does_not_restart_the_interface(self):
        self.start()
        with mock.patch.object(self.ui, "step", side_effect=ValueError), \
                mock.patch("traceback.print_exc"), \
                mock.patch("time.sleep"):
            for _ in range(5):
                self.assertTrue(self.ui.turn())
            with self.assertRaises(ValueError):  # not a passing one
                self.ui.turn()

    def test_new_resolution(self):
        self.start()
        opened = []
        real = self.ui.open_display
        with mock.patch.object(self.ui, "open_display", lambda: (
                opened.append(1), real())):
            self.core.emit("display")
            self.ui.on_event({"type": "display"})
            self.until(lambda: opened)
            pygame.display.quit()
            self.until(lambda: len(opened) > 1)
        self.press("down")

    def test_letters_of_the_country(self):
        self.start()
        self.ui.layers.append(self.box({"title": "Test"}, print))
        for scan, mod in ((20, 0), (26, pygame.KMOD_SHIFT), (30, 0),
                          (30, pygame.KMOD_SHIFT), (31, 0), (51, 0),
                          (39, pygame.KMOD_RALT), (100, 0),
                          (4, pygame.KMOD_CAPS), (30, pygame.KMOD_CAPS)):
            self.ui.handle(pygame.event.Event(
                pygame.KEYDOWN, key=pygame.K_q, scancode=scan, mod=mod,
                unicode="?"))
        self.assertEqual(self.ui.layers[-1].text, "aZ&1ém@<Q&")
        self.ui.boot["settings"]["country"] = "US"
        self.ui.handle(pygame.event.Event(
            pygame.KEYDOWN, key=pygame.K_q, scancode=20, mod=0, unicode="q"))
        self.assertEqual(self.ui.layers[-1].text[-1], "q")

    def type_on_screen(self, text):
        kb = self.ui.layers[-1].kb
        for char in text:
            for r, row in enumerate(kb.rows):
                if char in row:
                    kb.at = [r, row.index(char)]
            self.press("ok")

    def test_wifi_password(self):
        self.start(new=True)
        self.go("welcome/wifi")
        self.until(lambda: any(s.item["title"] == "Maison"
                               for s in self.ui.spots))
        self.ui.set_focus(next(n for n, s in enumerate(self.ui.spots)
                               if s.item["title"] == "Maison"))
        self.press("ok")
        box = self.ui.layers[-1]
        self.assertTrue(all(c.isascii() or c in box.kb.GLYPHS
                            for row in box.kb.rows for c in row))
        self.type_on_screen("⇧ab⇧⇧cd⇧e")
        self.assertEqual(box.text, "AbCDe")
        self.type_on_screen("✓")
        # Refused: what was typed comes back to be corrected.
        self.until(lambda: self.ui.layers)
        self.assertEqual(self.ui.layers[-1].text, "AbCDe")
        self.ui.layers[-1].text = "secret"
        self.type_on_screen("✓")
        self.until(lambda: self.ui.stack[-1]["path"] == "welcome/apps")
        self.assertFalse(self.ui.layers)
        # A power cut continues from here.
        self.until(lambda: self.core.boot()["start"] == "welcome/apps")

    def test_keyboard_made_for_a_remote(self):
        self.start()
        box = self.box({"title": "Test", "initial": "192.168.1."}, print)
        kb = box.kb
        self.assertEqual(kb.rows[kb.at[0]][kb.at[1]], "g")
        self.assertIn(".com", kb.rows[-2])
        kb.at = [0, 0]
        kb.key("left")  # around the edges
        self.assertEqual(kb.at, [0, 9])
        kb.key("up")
        self.assertEqual(kb.rows[-1][kb.at[1]], "✓")
        kb.push("éà")
        self.assertTrue(any("ç" in row for row in kb.rows))
        kb.push("abc")
        kb.push("⇧")
        kb.push(".com")
        self.assertEqual(box.text, "192.168.1..com")
        for page in ("123", "éà", "abc"):  # no key out of reach
            kb.push(page)
            seen, todo = set(), [tuple(kb.at)]
            while todo:
                at = todo.pop()
                if at in seen:
                    continue
                seen.add(at)
                for way in ("left", "right", "up", "down"):
                    kb.at = list(at)
                    kb.key(way)
                    todo.append(tuple(kb.at))
            self.assertEqual(len(seen), sum(len(r) for r in kb.rows))

    def test_dialog_shows_each_change(self):
        self.start()
        self.ui.layers.append(self.box({"title": "Test"}, print))
        seen = set()
        for name in ("", "right", "ok", "down", "down", "ok"):
            if name:
                self.ui.press(name)
            self.ui.frame()
            seen.add(pygame.image.tobytes(self.ui.window, "RGB"))
        self.assertEqual(len(seen), 6)
        first = pygame.image.tobytes(self.ui.window, "RGB")
        self.ui.under = self.ui.behind = None  # same as painted afresh
        self.ui.frame()
        self.assertEqual(first, pygame.image.tobytes(self.ui.window, "RGB"))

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

    def test_ideas_and_the_phone(self):
        self.start("pi3")
        self.core.ideas.refresh()
        self.ui.on_event({"type": "refresh"})
        self.until(lambda: any(s.style == "banner" for s in self.ui.spots))
        self.assertEqual(self.ui.scroll, 0)
        for theme_rtl in (False, True):
            self.ui.boot["strings"]["_rtl"] = theme_rtl
            self.ui.cards.wipe()
            self.ui.frame()
        self.ui.boot["strings"]["_rtl"] = False
        self.ui.on_event({"type": "go", "path": "search?q=spring"})
        self.until(lambda: self.ui.search and any(
            r["title"] == "Arte" for r in self.ui.rows))
        # The choice stays when slower services answer.
        self.ui.search["active"] = False
        self.ui.set_focus(2)
        film = self.ui.current_focus()
        self.ui.run_search(True)
        self.until(lambda: not self.ui.search["due"])
        time.sleep(.3)
        self.ui.step()
        self.assertEqual(self.ui.current_focus()["id"], film["id"])
        self.assertFalse(self.ui.search["active"])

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
