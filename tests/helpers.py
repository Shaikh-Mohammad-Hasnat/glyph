import math

from glyph.touch import Contact, Frame


class Clock:
    def __init__(self):
        self.t = 100.0

    def frame(self, pts, dt=0.01, button=False):
        self.t += dt
        return Frame(self.t, [Contact(i, x, y) for i, (x, y) in enumerate(pts)], 1.5, button)


def tap(trig, clock, x=0.5, y=0.5, fingers=1):
    pts = [(x + 0.06 * i, y) for i in range(fingers)]
    for _ in range(5):
        trig.feed(clock.frame(pts))
    trig.feed(clock.frame([]))


def three_tap(trig, clock):
    tap(trig, clock, 0.35, 0.5, 3)


def swipe(trig, clock, direction="left", fingers=1, y=0.5):
    xs = [0.8 - i * 0.03 for i in range(20)] if direction == "left" else [0.2 + i * 0.03 for i in range(20)]
    for x in xs:
        trig.feed(clock.frame([(x + 0.08 * f, y) for f in range(fingers)]))
    trig.feed(clock.frame([]))


def circle(trig, clock, turns=1.0, cw=True, fingers=1, lift=True):
    s = 1 if cw else -1
    n = int(80 * turns)
    for i in range(n + 1):
        a = s * 2 * math.pi * turns * i / n
        cx, cy = 0.5 + 0.25 * math.cos(a), 0.5 + 0.25 * math.sin(a)
        trig.feed(clock.frame([(cx + 0.06 * f, cy) for f in range(fingers)]))
    if lift:
        trig.feed(clock.frame([]))


def wait(trig, clock, s):
    clock.t += s
    trig.tick(clock.t)
