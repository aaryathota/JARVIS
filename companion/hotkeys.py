"""
Keyboard shortcuts that work in any window. Uses RegisterHotKey on its own thread, so a shortcut another program
already holds is reported instead of silently failing, and a spare is used.
"""

import ctypes
import threading
import time
from ctypes import wintypes

_MODS = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}
_KEYS = {"space": 0x20, "tab": 9, "enter": 13, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
         "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
         "\\": 0xDC, **{f"f{n}": 0x6F + n for n in range(1, 13)}}
SPARES = {"key_talk": ["ctrl+alt+k", "ctrl+alt+m"], "key_panel": ["ctrl+alt+p", "ctrl+alt+o"],
          "key_toggle": ["ctrl+alt+w", "ctrl+alt+b"]}


def parse(combo):
    """'ctrl+alt+j' -> (modifiers, key code), or None. Needs a modifier, so normal typing is never captured."""
    *mods, key = [p.strip() for p in combo.lower().split("+")] or [""]
    code = _KEYS.get(key) or (ord(key.upper()) if len(key) == 1 and key.isascii() and key.isalnum() else None)
    if not code or not mods or any(m not in _MODS for m in mods) or mods == ["shift"]:
        return None
    return sum(_MODS[m] for m in set(mods)), code


def show(combo):
    return "+".join(p.strip().capitalize() for p in combo.split("+"))


class Hotkeys:
    """on(name) when pressed; on_up(name) when the key is let go after being held"""

    def __init__(self, on, on_up):
        self.on, self.on_up = on, on_up
        self.active = {}                   # setting name -> combination that works right now
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.thread_id = 0
        self._wanted, self._no_spare, self._applied = {}, (), threading.Event()
        started = threading.Event()
        threading.Thread(target=self._run, args=(started,), name="hotkeys", daemon=True).start()
        started.wait(3)

    def set(self, wanted, no_spare=()):
        """{setting name: combination}. Returns what is active after trying spares."""
        self._wanted, self._no_spare = dict(wanted), no_spare
        self._applied.clear()
        self.user.PostThreadMessageW(self.thread_id, 0x8000, 0, 0)
        self._applied.wait(2)
        return dict(self.active)

    def _register(self):
        names = list(SPARES)
        for number in range(len(names)):
            self.user.UnregisterHotKey(None, number + 1)
        self.active = {}
        for number, name in enumerate(names):
            first = self._wanted.get(name, "")
            # Ctrl+Alt+J normally belongs to the JARVIS shortcut, which wakes/sleeps the robot too: no spare needed
            for combo in [first] + ([] if name in self._no_spare else SPARES[name]):
                keys = parse(combo) if combo else None
                if keys and combo not in self.active.values() and self.user.RegisterHotKey(None, number + 1, keys[0] | 0x4000, keys[1]):
                    self.active[name] = combo
                    break

    def _run(self, started):
        message = wintypes.MSG()
        self.user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)     # makes this thread's message queue
        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        started.set()
        while self.user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x8000:
                self._register()
                self._applied.set()
            elif message.message == 0x0312:                              # WM_HOTKEY
                name = list(SPARES)[message.wParam - 1]
                self.on(name)
                if name == "key_talk":
                    threading.Thread(target=self._watch_release, args=(parse(self.active[name])[1],), daemon=True).start()

    def _watch_release(self, key):
        began = time.monotonic()
        while self.user.GetAsyncKeyState(key) & 0x8000 and time.monotonic() - began < 60:
            time.sleep(0.02)
        if time.monotonic() - began > 0.4:       # held = walkie-talkie; a quick tap listens until you stop speaking
            self.on_up("key_talk")
