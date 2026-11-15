"""Glues touch input, trigger, sequence matching, focus layer, mouse guard and actions together."""
import threading
import time

from . import actions, config
from .recognize import TurnTracker
from .sequence import Matcher, applicable, describe_step, token_steps
from .trigger import Trigger, IDLE, ARMED, DRAWING, RECORD
from .win32 import foreground_exe


class _NoFocus:
    def grab(self):
        return False

    def release(self, restore=True):
        pass


class Engine:
    def __init__(self, cfg=None, listener=None, focus=None):
        self.cfg = cfg or config.load()
        self.listener = listener or (lambda *a: None)
        self.focus = focus or _NoFocus()
        self.matcher = Matcher()
        self.trigger = Trigger(on_state=self._state, on_path=self._path, on_tokens=self._tokens,
                               on_end=self._ended, on_sample=self._sample, on_live=self._live)
        self.trigger.on_hold = lambda: self.listener("hold")
        self.samples = []
        self.live_tokens = []
        self.history = []
        self.supported = False
        self.error = ""
        self.reader = self.guard = None
        self.exe = ""
        self.dial = actions.WindowDial()
        self.dial_used = self.dial_checked = False
        self.turn = TurnTracker()
        self.fed = 0
        self._rebuild()

    # ---- lifecycle ----
    def start(self):
        from .guard import MouseGuard
        from .touch import TouchReader, list_touchpads
        self.supported = bool(list_touchpads())
        if self.supported:
            try:
                self.reader = TouchReader(self.trigger.feed).start()
            except OSError as e:
                self.supported, self.error = False, str(e)
        else:
            self.error = "No Precision Touchpad found on this PC."
        if not self.supported:  # mouse-only PC: the keyboard shortcut is the only way to start
            self.trigger.modes.add("hotkey")
        self.guard = MouseGuard(self.trigger.should_swallow).start()
        threading.Thread(target=self._ticker, name="glyph-tick", daemon=True).start()
        threading.Thread(target=self._hotkey_loop, name="glyph-hotkey", daemon=True).start()
        return self

    hotkey_ok = None

    def _hotkey_loop(self):
        """Ctrl+Alt+G starts a reading. RegisterHotKey, not a keyboard hook: Glyph never sees other keys."""
        import ctypes
        from ctypes import wintypes as wt
        u = ctypes.windll.user32
        self.hotkey_ok = bool(u.RegisterHotKey(None, 1, 0x0001 | 0x0002 | 0x4000, ord("G")))  # alt|ctrl|norepeat
        msg = wt.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and "hotkey" in self.trigger.modes:
                self.trigger.start_now()

    def stop(self):
        self.dial.release()
        self.focus.release(restore=False)
        for x in (self.reader, self.guard):
            if x:
                x.stop()

    def _ticker(self):
        while True:
            time.sleep(0.04)
            self.trigger.tick()

    # ---- config ----
    def _rebuild(self):
        self.matcher.threshold = self.cfg.get("threshold", 0.78)
        self.matcher.load(self.cfg["gestures"])
        t = self.trigger
        t.modes = set(self.cfg.get("triggers") or ["three_tap"])
        if not self.supported and self.reader is None and self.guard is not None:
            t.modes.add("hotkey")
        t.mouse_input = self.cfg.get("mouse", True)
        t.timeout = self.cfg.get("timeout", 1.5)
        t.gap = self.cfg.get("gap", 0.6)

    def save(self):
        config.save(self.cfg)
        self._rebuild()

    def _candidates(self):
        return applicable(self.cfg["gestures"], self.exe)

    # ---- trigger callbacks ----
    def _state(self, s):
        prev, self._prev = self._prev, s
        if s == ARMED and prev == IDLE:  # a reading starts: take focus so nothing leaks to the app below
            self.exe = "" if self.practice else foreground_exe()
            self.dial_used = False
            if not self.practice:  # practising inside Glyph's own window: no dim layer, nothing to protect
                self.focus_held = True
                self.focus.grab()
            self.listener("start")
        if s == DRAWING:
            self.turn, self.fed = TurnTracker(), 0
            self.dial_checked = False
        if s == IDLE and prev in (ARMED, DRAWING):
            if self.dial.active:
                self.dial.release()
            if self.focus_held:
                self.focus_held = False
                self.focus.release(restore=True)
        self.listener("state", s)

    focus_held = False
    practice = False  # Try it page: match and report, but never run the action
    _prev = IDLE

    def _path(self, path):
        if self.trigger.state == RECORD:
            self.listener("path", list(path))
            return
        if self.trigger.state == DRAWING and not self.trigger.tokens:
            self._dial_step(path)
            if self.dial_used:
                return
        self.listener("path", list(path))

    def _dial_step(self, path):
        for p in path[self.fed:]:
            self.turn.feed(p)
        self.fed = len(path)
        total = self.turn.total
        if not self.dial.active:
            if abs(total) < actions.WindowDial.START or self.dial_checked:
                return
            self.dial_checked = True
            shape = "circle_cw" if total > 0 else "circle_ccw"
            s = self.trigger.session or self.trigger.msession
            fingers = s.max_fingers if s else 1
            g = self._single_move(shape, fingers)
            if not g or g["action"].get("type") != "dial" or self.practice:
                return
            self.dial_used = True
            self.focus.release(restore=True)  # Alt+Tab must start from the user's app
            self.focus_held = False
            self.listener("hide")
        self.dial.update(total)

    def _single_move(self, shape, fingers):
        best = None
        for g in self._candidates():
            st = g["steps"]
            if len(st) == 1 and st[0]["type"] == "move" and st[0]["shape"] == shape and st[0]["fingers"] == fingers:
                if (g.get("app") or "").lower() == self.exe:
                    return g
                best = best or g
        return best

    def _tokens(self, tokens):
        if self.dial_used:
            self.dial_used = False
            self.trigger.finish()
            self._log("Circle", "Switched window", True, quiet=True)
            return
        self.listener("chips", [describe_step(s) for s in token_steps(tokens)])
        verdict, g = self.matcher.decide(self._candidates(), tokens, self.exe)
        if verdict == "fire":
            self.trigger.finish()
            self._run(g)
        elif verdict == "fail":
            self.trigger.finish()
            self._log(None, "No gesture matches that", False)

    def _ended(self, tokens):
        g = self.matcher.best(self._candidates(), tokens, self.exe)
        if g:
            self._run(g)
        else:
            self._log(None, "No gesture matches that", False)

    def _run(self, g):
        if self.focus_held:  # finish() normally released already
            self.focus_held = False
            self.focus.release(restore=True)
        label = actions.describe(g["action"])
        if self.practice:
            self._log(g["name"], label, True)
            return
        try:
            actions.run(g["action"])
            self._log(g["name"], label, True)
        except Exception as e:
            self._log(g["name"], f"{label} failed: {e}", False)

    def _log(self, gesture, text, ok, quiet=False):
        self.history.insert(0, {"t": time.strftime("%H:%M:%S"), "gesture": gesture or "", "text": text, "ok": ok})
        del self.history[30:]
        if not quiet:
            self.listener("result", text, ok)

    def escape(self):
        if self.trigger.state in (ARMED, DRAWING):
            self.trigger.cancel()
            self._log(None, "Cancelled", False)

    # ---- recording wizard ----
    def _sample(self, tokens):
        self.samples.append(tokens)
        self.live_tokens = []
        self.listener("sample", len(self.samples))

    def _live(self, tokens):
        self.live_tokens = list(tokens)

    def record_mouse(self, events, aspect):
        """Mouse drawing from the wizard's stage, replayed through the same code as live mouse input.
        events: [[kind, x, y, button, seconds_before_now], ...]"""
        now = time.perf_counter()
        for kind, x, y, button, ago in events:
            self.trigger.mouse(kind, x, y, button, aspect, now - ago)

    def record_start(self):
        self.samples, self.live_tokens = [], []
        self.trigger.record(True)

    def record_stop(self):
        self.trigger.record(False)
        return self.samples

    def state(self):
        return self.trigger.state


__all__ = ["Engine", "IDLE", "ARMED", "DRAWING", "RECORD"]
