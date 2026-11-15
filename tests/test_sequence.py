import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import Clock, circle, swipe, tap, three_tap, wait  # noqa: E402
from glyph import actions, config, engine, sequence  # noqa: E402


def T(x, y, count=1, fingers=1):
    return {"type": "tap", "x": x, "y": y, "count": count, "fingers": fingers}


def S(direction="left", fingers=1):
    xs = [1.2 - i * 0.04 for i in range(20)] if direction == "left" else [0.3 + i * 0.04 for i in range(20)]
    return {"type": "stroke", "path": [(x, 0.5) for x in xs], "fingers": fingers}


def letter_z(dx=0.0, scale=1.0):
    z = [(0.2, 0.2), (0.6, 0.2), (0.2, 0.7), (0.6, 0.7)]
    pts = []
    for a, b in zip(z, z[1:]):
        pts += [(a[0] + (b[0] - a[0]) * i / 15, a[1] + (b[1] - a[1]) * i / 15) for i in range(16)]
    return [(x * scale + dx, y * scale) for x, y in pts]


def test_build_tap_tap_swipe():
    samples = [[T(0.9, 0.5, 2), S()], [T(0.93, 0.45, 2), S()], [T(0.88, 0.55, 2), S()]]
    steps, problem = sequence.build(samples)
    assert problem is None and steps[0]["type"] == "tap" and steps[0]["count"] == 2 and steps[1] == {"type": "move", "shape": "swipe_left", "fingers": 1}
    assert sequence.describe(steps) == "Tap twice (right), then swipe left"


def test_build_rejects_inconsistent_tries():
    assert sequence.build([[T(0.9, 0.5, 2), S()], [T(0.9, 0.5, 1), S()]])[0] is None
    assert sequence.build([[T(0.9, 0.5), S()], [S()]])[0] is None
    assert sequence.build([[T(0.9, 0.5)], [T(0.1, 0.5)]])[0] is None
    assert sequence.build([[S(fingers=2)], [S(fingers=1)]])[0] is None


def test_drawn_shape_becomes_draw_step_and_matches():
    tok = lambda: {"type": "stroke", "path": letter_z(), "fingers": 2}  # noqa: E731
    steps, _ = sequence.build([[tok()], [tok()]])
    assert steps[0]["type"] == "draw" and steps[0]["fingers"] == 2
    g = config.new_custom("Z", steps, {"type": "url", "url": "zoom.us"})
    m = sequence.Matcher()
    m.load([g])
    assert m.full(g, [{"type": "stroke", "path": letter_z(0.2, 1.3), "fingers": 2}])
    assert not m.full(g, [{"type": "stroke", "path": letter_z(0.2, 1.3), "fingers": 1}])  # finger count matters


def test_decide_waits_while_a_longer_gesture_is_possible():
    cfg = config.defaults()
    m = sequence.Matcher()
    m.load(cfg["gestures"])
    gs = cfg["gestures"]
    assert m.decide(gs, [S()], "")[0] == "fire"  # plain swipe left: nothing longer starts with a swipe
    assert m.decide(gs, [T(0.93, 0.5, 1)], "")[0] == "wait"  # could still become tap-twice-swipe
    assert m.decide(gs, [T(0.93, 0.5, 2)], "")[0] == "wait"
    v, g = m.decide(gs, [T(0.93, 0.5, 2), S()], "")
    assert v == "fire" and g["id"] == "c_default"
    assert m.decide(gs, [T(0.1, 0.5, 1)], "")[0] == "fail"  # nothing starts with a left tap


def test_app_specific_copy_wins():
    cfg = config.defaults()
    g = dict(cfg["gestures"][2], id="swipe_left@chrome", app="chrome.exe", action={"type": "preset", "preset": "close_tab"})
    cfg["gestures"].append(g)
    m = sequence.Matcher()
    m.load(cfg["gestures"])
    assert m.best(sequence.applicable(cfg["gestures"], "chrome.exe"), [S()], "chrome.exe")["id"] == "swipe_left@chrome"
    assert m.best(sequence.applicable(cfg["gestures"], "code.exe"), [S()], "code.exe")["id"] == "swipe_left"


def test_migrate_v2_config():
    old = {"version": 2, "edge_taps": True, "gestures": [
        {"id": "swipe_left", "kind": "builtin", "builtin": "swipe_left", "name": "Swipe left", "action": {"type": "preset", "preset": "back"}, "app": "", "enabled": True, "samples": []},
        {"id": "e1", "kind": "edge", "edge": "right", "builtin": "swipe_left", "name": "x", "action": {"type": "lock"}, "app": "", "enabled": True},
        {"id": "c1", "kind": "custom", "builtin": None, "name": "Z", "action": {"type": "lock"}, "app": "", "enabled": True, "samples": [[[0, 0], [1, 1], [2, 0]]]}]}
    new = config.migrate(old)
    assert new["version"] == 3 and "edge_taps" not in new
    assert [len(g["steps"]) for g in new["gestures"]] == [1, 2, 1]
    assert new["gestures"][1]["steps"][0]["count"] == 2 and new["gestures"][2]["steps"][0]["type"] == "draw"


class FakeFocus:
    def __init__(self):
        self.log = []

    def grab(self):
        self.log.append("grab")
        return True

    def release(self, restore=True):
        self.log.append("release")


def make_engine(monkeypatch):
    ran = []
    monkeypatch.setattr(engine.actions, "run", ran.append)
    monkeypatch.setattr(engine, "foreground_exe", lambda: "chrome.exe")
    f = FakeFocus()
    e = engine.Engine(config.defaults(), focus=f)
    return e, ran, f, Clock()


def test_engine_tap_tap_swipe_fires_with_focus(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    t = e.trigger
    three_tap(t, c)
    assert f.log == ["grab"]
    tap(t, c, 0.93, 0.5)
    c.t += 0.1
    tap(t, c, 0.93, 0.5)
    swipe(t, c, "left")
    assert ran == [{"type": "preset", "preset": "file_explorer"}]
    assert f.log == ["grab", "release"]  # focus handed back before the action ran


def test_engine_plain_swipe_fires_immediately(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    three_tap(e.trigger, c)
    swipe(e.trigger, c, "left")
    assert ran == [{"type": "preset", "preset": "back"}] and e.trigger.state == "idle"


def test_engine_unknown_fails_and_releases(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    three_tap(e.trigger, c)
    tap(e.trigger, c, 0.1, 0.1)
    assert ran == [] and e.history[0]["ok"] is False and f.log == ["grab", "release"]


def test_engine_escape_cancels(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    three_tap(e.trigger, c)
    e.escape()
    assert e.trigger.state == "idle" and f.log == ["grab", "release"]


def test_engine_dial(monkeypatch):
    log = []
    monkeypatch.setattr(actions, "key_down", lambda k: log.append(("down", k)))
    monkeypatch.setattr(actions, "key_up", lambda k: log.append(("up", k)))
    monkeypatch.setattr(actions, "send_keys", lambda ks: log.append(tuple(ks)))
    e, ran, f, c = make_engine(monkeypatch)
    three_tap(e.trigger, c)
    circle(e.trigger, c, turns=1.5, lift=False)
    assert e.dial.active and ("down", "alt") in log and "release" in f.log  # focus back to the app before Alt+Tab
    e.trigger.feed(c.frame([]))
    assert not e.dial.active and log[-1] == ("up", "alt") and e.trigger.state == "idle" and ran == []


def test_window_dial_steps(monkeypatch):
    log = []
    monkeypatch.setattr(actions, "key_down", lambda k: log.append(("down", k)))
    monkeypatch.setattr(actions, "key_up", lambda k: log.append(("up", k)))
    monkeypatch.setattr(actions, "send_keys", lambda ks: log.append(tuple(ks)))
    d = actions.WindowDial()
    assert d.update(math.radians(200)) is False and log == []
    d.update(math.radians(275))
    assert log == [("down", "alt"), ("tab",)]
    d.update(math.radians(275 + 185))
    assert log[-2:] == [("tab",), ("tab",)]
    d.update(math.radians(275))
    assert log[-2:] == [("shift", "tab"), ("shift", "tab")]
    d.release()
    assert log[-1] == ("up", "alt")


def mouse_drag(t, pts, button=1, t0=200.0, dt=0.01):
    t.mouse("down", *pts[0], button, 16 / 9, t0)
    for i, p in enumerate(pts[1:], 1):
        t.mouse("move", *p, button, 16 / 9, t0 + i * dt)
    t.mouse("up", *pts[-1], button, 16 / 9, t0 + len(pts) * dt)
    return t0 + len(pts) * dt


def test_mouse_click_click_drag_matches_touchpad_gesture(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    e.trigger.start_now()
    tm = mouse_drag(e.trigger, [(0.95, 0.5)], t0=300.0)
    tm = mouse_drag(e.trigger, [(0.95, 0.5)], t0=tm + 0.1)
    mouse_drag(e.trigger, [(0.8 - i * 0.03, 0.5) for i in range(20)], t0=tm + 0.1)
    assert ran == [{"type": "preset", "preset": "file_explorer"}]


def test_mouse_moves_freely_but_pad_finger_is_frozen(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    t = e.trigger
    t.start_now()
    assert t.should_swallow("move") is False
    assert t.should_swallow("down") is False  # mouse click reaches the reading layer
    t.feed(c.frame([(0.5, 0.5)]))
    assert t.should_swallow("move") is True
    t.session = None
    t.mouse_input = False
    assert t.should_swallow("move") is True  # mouse input off: everything frozen while reading


def test_right_button_counts_as_two_fingers(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    got = []
    e.trigger.on_tokens = lambda toks: got.append([dict(x) for x in toks])
    e.trigger.start_now()
    mouse_drag(e.trigger, [(0.2 + i * 0.03, 0.5) for i in range(20)], button=3)
    assert got[-1][0]["fingers"] == 2


def test_mouse_ignored_when_not_reading(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    mouse_drag(e.trigger, [(0.8 - i * 0.03, 0.5) for i in range(20)])
    assert ran == [] and e.trigger.state == "idle"


def test_wizard_records_mouse(monkeypatch):
    e, ran, f, c = make_engine(monkeypatch)
    e.record_start()
    ev = [["down", 0.9, 0.5, 1, 0.5], ["up", 0.9, 0.5, 1, 0.45], ["down", 0.8, 0.5, 1, 0.4]]
    ev += [["move", 0.8 - i * 0.03, 0.5, 1, 0.4 - i * 0.01] for i in range(20)] + [["up", 0.2, 0.5, 1, 0.1]]
    e.record_mouse(ev, 1.6)
    assert [t["type"] for t in e.trigger.tokens] == ["tap", "stroke"]
