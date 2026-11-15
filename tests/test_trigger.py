import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import Clock, circle, swipe, tap, three_tap, wait  # noqa: E402
from glyph.trigger import ARMED, DRAWING, IDLE, RECORD, Trigger, zone_name  # noqa: E402


def make(mode="three_tap"):
    log = {"tokens": [], "end": [], "samples": []}
    t = Trigger(mode, on_tokens=lambda toks: log["tokens"].append([dict(x) for x in toks]),
                on_end=lambda toks: log["end"].append(toks), on_sample=lambda toks: log["samples"].append(toks))
    return t, log, Clock()


def test_zone_names():
    assert zone_name(0.9, 0.5) == "right" and zone_name(0.1, 0.1) == "top-left" and zone_name(0.5, 0.5) == "center"


def test_normal_use_never_reads():
    t, log, c = make()
    swipe(t, c)
    tap(t, c)
    tap(t, c, fingers=2)
    assert t.state == IDLE and not log["tokens"]


def test_three_tap_then_tap_tap_swipe_is_one_reading():
    t, log, c = make()
    three_tap(t, c)
    assert t.state == ARMED
    tap(t, c, 0.92, 0.5)
    c.t += 0.1
    tap(t, c, 0.92, 0.52)
    swipe(t, c, "left")
    last = log["tokens"][-1]
    assert [x["type"] for x in last] == ["tap", "stroke"]
    assert last[0]["count"] == 2 and last[0]["x"] > 0.85 and last[1]["fingers"] == 1
    wait(t, c, 0.7)
    assert t.state == IDLE and len(log["end"]) == 1


def test_taps_in_different_places_are_separate_steps():
    t, log, c = make()
    three_tap(t, c)
    tap(t, c, 0.1, 0.5)
    tap(t, c, 0.9, 0.5)
    assert [x["count"] for x in log["tokens"][-1]] == [1, 1]


def test_two_finger_stroke_counts_fingers():
    t, log, c = make()
    three_tap(t, c)
    swipe(t, c, "right", fingers=2)
    tok = log["tokens"][-1][0]
    assert tok["type"] == "stroke" and tok["fingers"] == 2


def test_nothing_after_start_times_out():
    t, log, c = make()
    three_tap(t, c)
    wait(t, c, 2.0)
    assert t.state == IDLE and not log["end"]


def test_cursor_and_scroll_frozen_while_reading_when_mouse_off():
    t, log, c = make()
    t.mouse_input = False
    three_tap(t, c)
    assert t.should_swallow("move", c.t) and t.should_swallow("wheel", c.t)
    t.feed(c.frame([(0.5, 0.5)]))
    assert t.state == DRAWING and t.should_swallow("down", c.t) and t.should_swallow("up", c.t)


def test_real_click_while_waiting_gives_mouse_back_when_mouse_off():
    t, log, c = make()
    t.mouse_input = False
    three_tap(t, c)
    assert t.should_swallow("down", c.t + 0.05)  # click artifact of the tap itself
    assert t.should_swallow("up", c.t + 0.05)
    assert t.should_swallow("down", c.t + 0.6) is False
    assert t.state == IDLE
    assert t.should_swallow("up", c.t + 0.6) is False  # never swallow an up whose down went through


def test_corner_hold_waits_after_lift():
    """The bug: holding the corner used to end the gesture on lift. Now it starts reading and waits."""
    t, log, c = make("corner_hold")
    for _ in range(50):
        t.feed(c.frame([(0.05, 0.92)]))
    assert t.state == DRAWING
    t.feed(c.frame([]))
    assert t.state == ARMED and not log["tokens"]
    wait(t, c, 0.5)
    assert t.state == ARMED
    swipe(t, c, "left")
    assert log["tokens"][-1][0]["type"] == "stroke"


def test_corner_hold_can_also_draw_without_lifting():
    t, log, c = make("corner_hold")
    for _ in range(50):
        t.feed(c.frame([(0.05, 0.05)]))
    for i in range(20):
        t.feed(c.frame([(0.05 + i * 0.03, 0.05)]))
    t.feed(c.frame([]))
    assert log["tokens"][-1][0]["type"] == "stroke"


def test_hold_in_middle_does_nothing():
    t, log, c = make("corner_hold")
    for _ in range(60):
        t.feed(c.frame([(0.5, 0.5)]))
    t.feed(c.frame([]))
    assert t.state == IDLE


def test_record_splits_samples_on_pause():
    t, log, c = make()
    t.record(True)
    tap(t, c, 0.9, 0.5)
    swipe(t, c)
    wait(t, c, 1.0)
    circle(t, c)
    wait(t, c, 1.0)
    assert t.state == RECORD and [len(s) for s in log["samples"]] == [2, 1]


def test_paused_ignores_everything():
    t, log, c = make()
    t.paused = True
    three_tap(t, c)
    assert t.state == IDLE


def test_three_finger_hold_starts_and_waits():
    t, log, c = make(["three_hold"])
    for _ in range(60):
        t.feed(c.frame([(0.4, 0.5), (0.5, 0.5), (0.6, 0.5)]))
    assert t.state == IDLE  # still holding: nothing is read yet
    for i in range(10):  # fingers slide while lifting: must not become a step
        t.feed(c.frame([(0.4, 0.5 + i * 0.02), (0.5, 0.5 + i * 0.02), (0.6, 0.5 + i * 0.02)]))
    t.feed(c.frame([]))
    assert t.state == ARMED and not log["tokens"]
    swipe(t, c, "left")
    assert log["tokens"][-1][0]["type"] == "stroke"


def test_four_finger_tap_and_modes_are_independent():
    t, log, c = make(["four_tap"])
    three_tap(t, c)
    assert t.state == IDLE
    tap(t, c, 0.3, 0.5, 4)
    assert t.state == ARMED


def test_several_modes_at_once():
    t, log, c = make(["three_tap", "corner_hold"])
    three_tap(t, c)
    assert t.state == ARMED
    t.cancel()
    for _ in range(60):
        t.feed(c.frame([(0.05, 0.05)]))
    assert t.state == DRAWING


def test_keyboard_shortcut_start():
    t, log, c = make(["hotkey"])
    t.start_now()
    assert t.state == ARMED
    t.paused = True
    t.cancel()
    t.start_now()
    assert t.state == IDLE
