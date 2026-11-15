"""Settings and gestures, saved as JSON in %APPDATA%\\Glyph.

A gesture is a list of steps (taps, swipes/circles, drawn shapes) plus an action.
kind 'builtin' = a ready-made one-step move (can't be deleted), 'custom' = made by the user.
"""
import json
import os
import uuid
from pathlib import Path

DIR = Path(os.environ.get("GLYPH_HOME") or Path(os.environ.get("APPDATA", Path.home())) / "Glyph")
FILE = DIR / "config.json"
VERSION = 3

BUILTIN_NAMES = {
    "swipe_left": "Swipe left", "swipe_right": "Swipe right", "swipe_up": "Swipe up", "swipe_down": "Swipe down",
    "circle_cw": "Circle clockwise", "circle_ccw": "Circle anticlockwise",
}
EDGE_POS = {"left": (0.06, 0.5), "right": (0.94, 0.5), "top": (0.5, 0.08), "bottom": (0.5, 0.92)}


def _move(shape, fingers=1):
    return {"type": "move", "shape": shape, "fingers": fingers}


def builtin_gesture(shape, action, app=""):
    return {"id": shape + (("@" + app) if app else ""), "kind": "builtin", "name": BUILTIN_NAMES[shape],
            "steps": [_move(shape)], "action": action, "app": app, "enabled": True}


def new_custom(name, steps, action, app=""):
    return {"id": "c_" + uuid.uuid4().hex[:8], "kind": "custom", "name": name, "steps": steps,
            "action": action, "app": app, "enabled": True}


def defaults():
    p = lambda k: {"type": "preset", "preset": k}  # noqa: E731
    x, y = EDGE_POS["right"]
    tap_swipe = new_custom("Tap right twice, swipe left",
                           [{"type": "tap", "x": x, "y": y, "count": 2, "fingers": 1}, _move("swipe_left")],
                           p("file_explorer"))
    tap_swipe["id"] = "c_default"
    return {
        "version": VERSION,
        "triggers": ["three_hold", "three_tap"],
        "timeout": 1.5,
        "gap": 0.6,
        "threshold": 0.78,
        "overlay": True,
        "dim": True,
        "mouse": True,
        "bubble": True,
        "bubble_pos": None,
        "theme": "system",
        "autostart": True,
        "onboarded": False,
        "gestures": [
            builtin_gesture("circle_cw", {"type": "dial"}),
            builtin_gesture("circle_ccw", {"type": "dial"}),
            builtin_gesture("swipe_left", p("back")),
            builtin_gesture("swipe_right", p("forward")),
            builtin_gesture("swipe_up", p("task_view")),
            builtin_gesture("swipe_down", p("show_desktop")),
            tap_swipe,
        ],
    }


def migrate(cfg):
    """Older configs (v1/v2: builtin/custom/edge kinds) to step lists."""
    if cfg.get("version", 1) >= VERSION:
        return cfg
    out = []
    for g in cfg.get("gestures", []):
        kind = g.get("kind")
        if kind == "builtin":
            steps = [_move(g["builtin"])]
        elif kind == "custom":
            steps = [{"type": "draw", "fingers": 1, "samples": g.get("samples", [])}]
        elif kind == "edge":
            x, y = EDGE_POS.get(g.get("edge"), (0.5, 0.5))
            steps = [{"type": "tap", "x": x, "y": y, "count": 2, "fingers": 1}, _move(g["builtin"])]
            kind = "custom"
        else:
            continue
        out.append({"id": g["id"], "kind": kind, "name": g.get("name", "Gesture"), "steps": steps,
                    "action": g.get("action", {}), "app": g.get("app", ""), "enabled": g.get("enabled", True)})
    cfg["gestures"] = out
    cfg.pop("edge_taps", None)
    cfg["version"] = VERSION
    return cfg


TRIGGERS = ["three_tap", "three_hold", "four_tap", "two_tap", "corner_hold", "hotkey"]


def load():
    try:
        data = migrate(json.loads(FILE.read_text(encoding="utf-8")))
        if "trigger" in data:  # single start method before v0.3
            data["triggers"] = [data.pop("trigger")]
        base = defaults()
        base.update(data)
        return base
    except (OSError, ValueError, KeyError):
        return defaults()


def save(cfg):
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    os.replace(tmp, FILE)
