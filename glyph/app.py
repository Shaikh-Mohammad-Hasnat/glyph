"""Glyph desktop app: engine + tray icon + reading layer + settings window."""
import ctypes
import os
import sys
import threading
import winreg
from pathlib import Path

from . import actions, config, sequence
from .engine import Engine
from .win32 import open_window_apps, single_instance

UI = Path(__file__).resolve().parent / "ui" / "index.html"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
OPTIONS = {"triggers", "timeout", "gap", "threshold", "overlay", "dim", "mouse", "bubble", "theme", "autostart", "onboarded"}
SETTING_KEYS = OPTIONS - {"onboarded"}


def launch_command():
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        return f'"{sys.executable}" --tray'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pyw if pyw.exists() else sys.executable}" -m glyph --tray'


def set_autostart(on):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "Glyph", 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(k, "Glyph")
            except FileNotFoundError:
                pass


def icon_image(size=64, paused=False):
    from PIL import Image, ImageDraw
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=s // 4, fill=(113, 113, 122) if paused else (37, 99, 235))
    w = s // 11
    d.arc((s * 0.22, s * 0.22, s * 0.78, s * 0.78), 200, 500, fill="white", width=w)
    d.ellipse((s * 0.62 - w, s * 0.30 - w, s * 0.62 + w, s * 0.30 + w), fill="white")
    return img.resize((size, size), Image.LANCZOS)


def _public(g):
    """Gesture as the page needs it: no raw samples except one preview path per drawn step."""
    steps = []
    for st in g["steps"]:
        x = {k: v for k, v in st.items() if k != "samples"}
        if st["type"] == "draw" and st.get("samples"):
            x["preview"] = st["samples"][0]
        steps.append(x)
    return {**{k: v for k, v in g.items() if k != "steps"}, "steps": steps,
            "does": actions.describe(g["action"]), "how": sequence.describe(g["steps"])}


class Api:
    """Everything the settings page can call (window.pywebview.api.*)."""

    def __init__(self, app):
        self._app = app

    @property
    def _e(self):
        return self._app.engine

    def get_all(self):
        e = self._e
        return {
            "cfg": {k: v for k, v in e.cfg.items() if k != "gestures"},
            "gestures": [_public(g) for g in e.cfg["gestures"]],
            "supported": e.supported, "error": e.error, "state": e.state(),
            "history": e.history, "paused": e.trigger.paused, "hotkey_ok": e.hotkey_ok,
            "presets": [{"id": k, "label": v[0]} for k, v in actions.PRESETS.items()],
            "builtins": config.BUILTIN_NAMES,
        }

    def set_option(self, key, value):
        if key not in OPTIONS:
            return False
        if key == "triggers":
            value = [v for v in value if v in config.TRIGGERS] or ["three_tap"]
        self._e.cfg[key] = value
        if key == "autostart":
            set_autostart(bool(value))
        if self._app.overlay and key in ("overlay", "dim"):
            setattr(self._app.overlay, "enabled" if key == "overlay" else "dim", bool(value))
        if self._app.overlay and key == "bubble":
            self._app.overlay.event("bubble", bool(value))
        self._e.save()
        return True

    def _find(self, gid):
        return next((g for g in self._e.cfg["gestures"] if g["id"] == gid), None)

    def update_gesture(self, gid, fields):
        g = self._find(gid)
        if not g:
            return False
        for k in ("name", "action", "app", "enabled"):
            if k in fields:
                g[k] = fields[k]
        self._e.save()
        return True

    def delete_gesture(self, gid):
        g = self._find(gid)
        if g and g["kind"] == "builtin" and not g.get("app"):
            return False  # ready-made moves can be switched off, not deleted
        self._e.cfg["gestures"] = [x for x in self._e.cfg["gestures"] if x["id"] != gid]
        self._e.save()
        return True

    def copy_for_app(self, gid, app):
        """Same gesture, different job inside one app."""
        g = self._find(gid)
        if not g:
            return None
        new = {**g, "id": f"{g['id'].split('@')[0]}@{app}@{os.urandom(2).hex()}", "app": app,
               "steps": [dict(s) for s in g["steps"]]}
        self._e.cfg["gestures"].append(new)
        self._e.save()
        return new["id"]

    def duplicate_gesture(self, gid):
        g = self._find(gid)
        if not g:
            return None
        new = config.new_custom(g["name"] + " (copy)", [dict(s) for s in g["steps"]], dict(g["action"]), g.get("app", ""))
        self._e.cfg["gestures"].append(new)
        self._e.save()
        return new["id"]

    def reset_settings(self):
        base = config.defaults()
        for k in SETTING_KEYS:
            self._e.cfg[k] = base[k]
        set_autostart(bool(base["autostart"]))
        if self._app.overlay:
            self._app.overlay.enabled, self._app.overlay.dim = base["overlay"], base["dim"]
            self._app.overlay.event("bubble", base["bubble"])
            self._app.overlay.event("bubble_pos", None)
        self._e.cfg["bubble_pos"] = None
        self._e.save()
        return True

    def export_gestures(self):
        import json
        import webview
        r = self._app.window.create_file_dialog(webview.SAVE_DIALOG, save_filename="glyph-gestures.json",
                                                file_types=("Glyph gestures (*.json)",))
        if not r:
            return None
        path = r[0] if isinstance(r, (list, tuple)) else r
        mine = [g for g in self._e.cfg["gestures"] if g["kind"] == "custom"]
        Path(path).write_text(json.dumps({"glyph": 1, "gestures": mine}, indent=1), encoding="utf-8")
        return len(mine)

    def import_gestures(self):
        import json
        import webview
        r = self._app.window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Glyph gestures (*.json)",))
        if not r:
            return None
        path = r[0] if isinstance(r, (list, tuple)) else r
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            incoming = [g for g in data.get("gestures", []) if g.get("steps") and g.get("action")]
        except (OSError, ValueError, AttributeError):
            return -1
        for g in incoming:
            self._e.cfg["gestures"].append(config.new_custom(str(g.get("name", "Imported gesture")), g["steps"],
                                                             g["action"], str(g.get("app", ""))))
        self._e.save()
        return len(incoming)

    # ---- practice (Try it page) ----
    def set_practice(self, on):
        self._e.practice = bool(on)
        if not on and self._e.trigger.state in ("armed", "drawing"):
            self._e.trigger.cancel()
        return True

    def practice_mouse(self, events, aspect):
        """Mouse drawing on the Try it stage. Starts a reading if none is running, then replays the drag."""
        t = self._e.trigger
        if t.state == "idle":
            t.start_now()
        self._e.record_mouse(events, float(aspect))
        return True

    # ---- recording wizard ----
    def record_start(self):
        self._e.record_start()
        return True

    def record_poll(self):
        e = self._e
        return {"count": len(e.samples), "path": self._app.live_path, "touching": e.trigger.touching(),
                "live": [sequence.describe_step(s) for s in sequence.token_steps(e.live_tokens)],
                "live_steps": sequence.token_steps(e.live_tokens),
                "samples": [sequence.describe(sequence.token_steps(s)) for s in e.samples]}

    def record_resume(self):
        """Back from step 2 to step 1: keep the tries already recorded."""
        self._e.trigger.record(True)
        return len(self._e.samples)

    def escape(self):
        self._e.escape()
        return True

    def record_remove(self, index):
        if 0 <= int(index) < len(self._e.samples):
            self._e.samples.pop(int(index))
        return len(self._e.samples)

    def record_update(self, gid):
        """Save the recorded tries as the new steps of an existing gesture (Re-record)."""
        g = self._find(gid)
        samples = self._e.record_stop()
        steps, problem = sequence.build(samples)
        if not g or not steps:
            return False
        g["steps"] = steps
        self._e.save()
        return True

    def record_mouse(self, events, aspect):
        self._e.record_mouse(events, float(aspect))
        return len(self._e.samples)

    def record_undo(self):
        if self._e.samples:
            self._e.samples.pop()
        return len(self._e.samples)

    def record_cancel(self):
        self._e.record_stop()
        return True

    def record_check(self):
        """Would these tries make a usable gesture? Also warns about clashes with existing gestures."""
        e = self._e
        s = e.samples
        if len(s) < 2:
            return {"ok": False, "problem": None, "how": "", "consistency": 1, "clash": None}
        steps, problem = sequence.build(s)
        clash = None
        if steps:
            g = e.matcher.best([x for x in e.cfg["gestures"] if x.get("enabled", True)], s[-1], "")
            clash = g["name"] if g else None
        preview = _public({"steps": steps, "action": {}, "id": "", "name": ""})["steps"] if steps else []
        return {"ok": steps is not None, "problem": problem, "how": sequence.describe(steps) if steps else "",
                "steps": preview, "consistency": sequence.consistency(s), "clash": clash}

    def record_save(self, name, action, app):
        samples = self._e.record_stop()
        steps, problem = sequence.build(samples)
        if not steps:
            return False
        g = config.new_custom(name.strip() or sequence.describe(steps), steps, action, app)
        self._e.cfg["gestures"].append(g)
        self._e.save()
        return g["id"]

    # ---- helpers for the action picker ----
    def test_action(self, action):
        try:
            threading.Timer(1.2, actions.run, [action]).start()
            return actions.describe(action)
        except Exception as e:
            return f"Error: {e}"

    def start_menu_apps(self):
        return actions.all_apps()

    def browse_program(self):
        import webview
        r = self._app.window.create_file_dialog(webview.OPEN_DIALOG, file_types=("Programs (*.exe;*.lnk;*.bat)", "All files (*.*)"))
        if not r:
            return None
        path = r[0] if isinstance(r, (list, tuple)) else r
        return {"label": Path(path).stem, "target": path}

    def window_apps(self):
        return open_window_apps()

    def set_paused(self, on):
        self._app.set_paused(bool(on))
        return on

    def touchpad_settings(self):
        os.startfile("ms-settings:devices-touchpad")

    def live(self):
        e = self._e
        return {"state": e.state(), "path": self._app.live_path, "chips": self._app.chips,
                "steps": sequence.token_steps(e.trigger.tokens),
                "last": e.history[0] if e.history else None, "history_len": len(e.history)}

    def history(self):
        return self._e.history

    def hide(self):
        self._app.window.hide()


class App:
    def __init__(self, tray_only):
        self.tray_only = tray_only
        self.live_path = []
        self.chips = []
        self.overlay = None
        self.engine = Engine(listener=self._event)
        self.window = None
        self.icon = None

    def _event(self, kind, *args):
        if kind == "path":
            self.live_path = [[round(x, 3), round(y, 3)] for x, y in args[0][-400:]]
        elif kind in ("start", "sample"):
            self.live_path, self.chips = [], []
        elif kind == "chips":
            self.chips, self.live_path = args[0], []
        if self.overlay and self.engine.state() != "record" and not self.engine.practice:
            self.overlay.event(kind, *args)

    def set_paused(self, on):
        self.engine.trigger.paused = on
        self.engine.trigger.cancel()
        if self.icon:
            self.icon.icon = icon_image(paused=on)
            self.icon.title = "Glyph (paused)" if on else "Glyph"
            self.icon.update_menu()

    def _bubble_click(self):
        if self.engine.state() == "idle":
            self.engine.trigger.start_now()

    def _bubble_move(self, x, y):
        self.engine.cfg["bubble_pos"] = [x, y]
        self.engine.save()

    def show(self, *_):
        self.window.show()
        self.window.restore()

    def quit(self, *_):
        self.engine.stop()
        if self.icon:
            self.icon.stop()
        self._quitting = True
        self.window.destroy()

    _quitting = False

    def _on_closing(self):
        if self._quitting:
            return True
        self.window.hide()
        return False

    def _tray(self):
        import pystray
        menu = pystray.Menu(
            pystray.MenuItem("Open Glyph", self.show, default=True),
            pystray.MenuItem("Pause gestures", lambda *_: self.set_paused(not self.engine.trigger.paused),
                             checked=lambda _: self.engine.trigger.paused),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self.quit),
        )
        self.icon = pystray.Icon("Glyph", icon_image(), "Glyph", menu)
        self.icon.run_detached()

    def run(self):
        import webview
        from .overlay import Overlay
        cfg = self.engine.cfg
        self.overlay = Overlay(on_escape=lambda: self.engine.escape(), on_mouse=self.engine.trigger.mouse,
                               bubble=cfg.get("bubble", True), bubble_pos=cfg.get("bubble_pos"),
                               on_bubble_click=self._bubble_click, on_bubble_move=self._bubble_move)
        self.overlay.enabled = self.engine.cfg.get("overlay", True)
        self.overlay.dim = self.engine.cfg.get("dim", True)
        self.engine.focus = self.overlay
        if getattr(sys, "frozen", False) and not os.environ.get("GLYPH_INSTANCE"):  # keep Windows' startup list in step with the setting; dev runs and test copies stay out of it
            try:
                set_autostart(bool(self.engine.cfg.get("autostart", True)))
            except OSError:
                pass
        self.engine.start()
        threading.Thread(target=actions.all_apps, daemon=True).start()  # warm the app list for the picker
        first = not self.engine.cfg.get("onboarded")
        # html= instead of a file path: pywebview would serve the file over http and WebView2 caches it, so updates showed the old page
        self.window = webview.create_window("Glyph", html=UI.read_text(encoding="utf-8"), js_api=Api(self), width=1040, height=720,
                                            min_size=(820, 600), hidden=self.tray_only and not first,
                                            background_color="#f7f7f8")
        self.window.events.closing += self._on_closing
        self._tray()
        webview.start(private_mode=False, storage_path=str(config.DIR / "webview"))


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    if not single_instance():
        ctypes.windll.user32.MessageBoxW(None, "Glyph is already running. Look for its icon near the clock.", "Glyph", 0x40)
        return
    App(tray_only="--tray" in sys.argv).run()
