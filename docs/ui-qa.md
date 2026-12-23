# Interface rules

- Every item can be reached with the arrows; Back always ends on Home.
- The focused item is always visible, and moving during a refresh
  never moves the focus back.
- Nothing is shown that does nothing.
- An error is a sentence, not a code.

`tests/test_system.py` follows every link, `tests/test_native_ui.py`
walks the light interface with the arrows, `tests/test_web_ui.js` does
it in Chromium. `python3 tests/demo_server.py pi5` runs the interface
on a computer with a pretend network.
