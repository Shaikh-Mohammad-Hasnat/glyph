import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from glyph.recognize import Recognizer, builtin  # noqa: E402

R = random.Random(7)


def jitter(pts, amt=0.008):
    return [(x + R.uniform(-amt, amt), y + R.uniform(-amt, amt)) for x, y in pts]


def line(a, b, n=30):
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


def circle(cw=True, r=0.25, turns=1.0, start=0.0, n=60):
    s = 1 if cw else -1
    return [(0.8 + r * math.cos(start + s * 2 * math.pi * turns * i / n),
             0.5 + r * math.sin(start + s * 2 * math.pi * turns * i / n)) for i in range(n + 1)]


def shape(points, scale=1.0, dx=0.0, dy=0.0):
    out = []
    for a, b in zip(points, points[1:]):
        out += line(a, b, 15)
    return [(x * scale + dx, y * scale + dy) for x, y in out]


LETTER_C = [(0.6, 0.2), (0.3, 0.2), (0.2, 0.5), (0.3, 0.8), (0.6, 0.8)]
LETTER_Z = [(0.2, 0.2), (0.6, 0.2), (0.2, 0.7), (0.6, 0.7)]
LETTER_L = [(0.3, 0.1), (0.3, 0.7), (0.7, 0.7)]
LETTER_V = [(0.2, 0.2), (0.4, 0.7), (0.6, 0.2)]


def test_swipes():
    assert builtin(jitter(line((0.3, 0.5), (1.2, 0.55)))) == "swipe_right"
    assert builtin(jitter(line((1.2, 0.5), (0.3, 0.45)))) == "swipe_left"
    assert builtin(jitter(line((0.7, 0.8), (0.72, 0.2)))) == "swipe_up"
    assert builtin(jitter(line((0.7, 0.2), (0.7, 0.8)))) == "swipe_down"


def test_circles_any_start_and_size():
    for start in (0, 1.5, 3, 4.5):
        for r in (0.12, 0.3):
            assert builtin(jitter(circle(True, r, start=start))) == "circle_cw"
            assert builtin(jitter(circle(False, r, start=start))) == "circle_ccw"


def test_tiny_movement_is_nothing():
    assert builtin(jitter(line((0.5, 0.5), (0.52, 0.5)), 0.002)) is None


def test_letters_match_with_noise_scale_and_offset():
    rec = Recognizer()
    for name, pts in [("C", LETTER_C), ("Z", LETTER_Z), ("L", LETTER_L), ("V", LETTER_V)]:
        for _ in range(3):
            rec.add(name, jitter(shape(pts)))
    for name, pts in [("C", LETTER_C), ("Z", LETTER_Z), ("L", LETTER_L), ("V", LETTER_V)]:
        for scale, dx in ((0.6, 0.1), (1.4, -0.2), (1.0, 0.4)):
            gid, s = rec.recognize(jitter(shape(pts, scale, dx, 0.05), 0.012))
            assert gid == name, (name, gid, s)


def test_custom_is_direction_sensitive():
    rec = Recognizer()
    rec.add("L", shape(LETTER_L))
    gid, s = rec.score(list(reversed(shape(LETTER_L))))
    assert s < rec.threshold


def test_unknown_scribble_rejected():
    rec = Recognizer()
    for _ in range(3):
        rec.add("C", jitter(shape(LETTER_C)))
    scribble = shape([(0.2, 0.2), (0.7, 0.3), (0.3, 0.5), (0.8, 0.6), (0.25, 0.9), (0.6, 0.1)])
    gid, _ = rec.recognize(scribble)
    assert gid != "C"


def test_custom_wins_over_builtin_when_trained():
    rec = Recognizer()
    for _ in range(3):
        rec.add("my_line", jitter(line((0.3, 0.5), (1.2, 0.5))))
    assert rec.recognize(jitter(line((0.3, 0.5), (1.2, 0.52))))[0] == "my_line"
