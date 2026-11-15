"""Turns a one-finger stroke into a gesture name.

Built-in moves (swipes, circles) are read from the geometry, so they work with no setup.
User shapes are matched against recorded samples, $1-style but without rotation,
so direction matters (a clockwise circle is not an anticlockwise one, left is not right).
"""
import math

N = 48
BUILTINS = ["swipe_left", "swipe_right", "swipe_up", "swipe_down", "circle_cw", "circle_ccw"]


def path_length(pts):
    return sum(math.dist(pts[i - 1], pts[i]) for i in range(1, len(pts)))


def resample(pts, n=N):
    pts = [tuple(p) for p in pts]
    if len(pts) < 2:
        return [pts[0]] * n if pts else []
    step = path_length(pts) / (n - 1)
    if step == 0:
        return [pts[0]] * n
    out, acc, i = [pts[0]], 0.0, 1
    while i < len(pts):
        d = math.dist(pts[i - 1], pts[i])
        if acc + d >= step and d > 0:
            t = (step - acc) / d
            q = (pts[i - 1][0] + t * (pts[i][0] - pts[i - 1][0]), pts[i - 1][1] + t * (pts[i][1] - pts[i - 1][1]))
            out.append(q)
            pts.insert(i, q)
            acc = 0.0
        else:
            acc += d
        i += 1
    while len(out) < n:
        out.append(pts[-1])
    return out[:n]


def normalize(pts):
    """Resample, move the centre to (0,0), scale the longer side to 1. Keeps direction and aspect."""
    p = resample(pts)
    xs, ys = [a for a, _ in p], [b for _, b in p]
    size = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    cx, cy = sum(xs) / len(p), sum(ys) / len(p)
    return [((x - cx) / size, (y - cy) / size) for x, y in p]


def distance(a, b):
    return sum(math.dist(p, q) for p, q in zip(a, b)) / len(a)


def turning(pts):
    """Signed total turning angle in radians. Positive = clockwise on screen (y points down)."""
    p = resample(pts, 32)
    total = 0.0
    for i in range(2, len(p)):
        a1 = math.atan2(p[i - 1][1] - p[i - 2][1], p[i - 1][0] - p[i - 2][0])
        a2 = math.atan2(p[i][1] - p[i - 1][1], p[i][0] - p[i - 1][0])
        d = a2 - a1
        while d > math.pi:
            d -= 2 * math.pi
        while d < -math.pi:
            d += 2 * math.pi
        total += d
    return total


class TurnTracker:
    """Running signed turning angle of a live stroke, for the window dial. Ignores jitter below min_step."""

    def __init__(self, min_step=0.02):
        self.min_step = min_step
        self.last = None
        self.heading = None
        self.total = 0.0

    def feed(self, p):
        if self.last is None:
            self.last = p
            return self.total
        if math.dist(self.last, p) < self.min_step:
            return self.total
        h = math.atan2(p[1] - self.last[1], p[0] - self.last[0])
        if self.heading is not None:
            d = h - self.heading
            d = (d + math.pi) % (2 * math.pi) - math.pi
            self.total += d
        self.heading, self.last = h, p
        return self.total


def builtin(pts, min_len=0.12):
    """pts in pad units (pad height = 1). Returns a BUILTINS name or None."""
    if len(pts) < 3:
        return None
    length = path_length(pts)
    if length < min_len:
        return None
    straight = math.dist(pts[0], pts[-1]) / length
    if straight > 0.8:
        dx, dy = pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]
        if abs(dx) >= abs(dy):
            return "swipe_right" if dx > 0 else "swipe_left"
        return "swipe_down" if dy > 0 else "swipe_up"
    turn = turning(pts)
    if abs(turn) >= math.radians(270) and straight < 0.5:
        return "circle_cw" if turn > 0 else "circle_ccw"
    return None


class Recognizer:
    def __init__(self, threshold=0.78):
        self.threshold = threshold
        self.templates = {}  # gesture id -> list of normalized strokes

    def add(self, gid, pts):
        self.templates.setdefault(gid, []).append(normalize(pts))

    def set_templates(self, gid, strokes):
        self.templates[gid] = [normalize(s) for s in strokes if len(s) >= 3]

    def remove(self, gid):
        self.templates.pop(gid, None)

    def score(self, pts, allowed=None):
        """Best (gesture id, score 0..1) over user shapes, or (None, 0). allowed limits which ids compete."""
        if len(pts) < 3 or not self.templates:
            return None, 0.0
        cand = normalize(pts)
        best, best_s = None, 0.0
        for gid, temps in self.templates.items():
            if allowed is not None and gid not in allowed:
                continue
            for t in temps:
                s = max(0.0, 1 - distance(cand, t) / 0.35)
                if s > best_s:
                    best, best_s = gid, s
        return best, best_s

    def recognize(self, pts, allowed=None):
        """User shapes win when they match well, otherwise fall back to built-in moves."""
        gid, s = self.score(pts, allowed)
        if gid and s >= self.threshold:
            return gid, s
        b = builtin(pts)
        if b:
            return b, 1.0
        return None, s
