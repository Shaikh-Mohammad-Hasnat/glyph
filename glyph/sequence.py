"""Matches a reading (list of tokens) against gestures (list of steps).

Steps:
  {type:'tap',  x, y, count, fingers}
  {type:'move', shape, fingers}          shape = swipe_left/right/up/down, circle_cw/ccw
  {type:'draw', samples, fingers}        a user-drawn shape, matched by template
"""
import math

from .recognize import builtin, distance, normalize
from .trigger import zone_name

TAP_RADIUS = 0.3
MOVE_SCORE = 0.9


def shape_of(tok):
    if "shape" not in tok:
        tok["shape"] = builtin(tok["path"])
    return tok["shape"]


def norm_of(tok):
    if "norm" not in tok:
        tok["norm"] = normalize(tok["path"])
    return tok["norm"]


class Matcher:
    def __init__(self, threshold=0.78):
        self.threshold = threshold
        self.templates = {}

    def load(self, gestures):
        self.templates = {}
        for g in gestures:
            for i, st in enumerate(g.get("steps", [])):
                if st["type"] == "draw":
                    self.templates[(g["id"], i)] = [normalize(s) for s in st.get("samples", []) if len(s) >= 3]

    def draw_score(self, key, tok):
        temps = self.templates.get(key) or []
        if not temps:
            return 0.0
        n = norm_of(tok)
        return max(max(0.0, 1 - distance(n, t) / 0.35) for t in temps)

    def step(self, g, i, tok, partial=False):
        """Score of token vs step i, 0 if no match. partial: allow a tap whose count is still growing."""
        st = g["steps"][i]
        if tok["type"] == "tap":
            if st["type"] != "tap" or tok["fingers"] != st["fingers"]:
                return 0.0
            if math.dist((tok["x"], tok["y"]), (st["x"], st["y"])) > TAP_RADIUS:
                return 0.0
            if tok["count"] == st["count"] or (partial and tok["count"] < st["count"]):
                return 1.0
            return 0.0
        if st["type"] == "tap" or tok["fingers"] != st["fingers"]:
            return 0.0
        if st["type"] == "move":
            return MOVE_SCORE if shape_of(tok) == st["shape"] else 0.0
        s = self.draw_score((g["id"], i), tok)
        return s if s >= self.threshold else 0.0

    def full(self, g, tokens):
        steps = g.get("steps", [])
        if len(steps) != len(tokens):
            return 0.0
        scores = [self.step(g, i, t) for i, t in enumerate(tokens)]
        return sum(scores) / len(scores) if all(scores) else 0.0

    def could_continue(self, g, tokens):
        """True if more input could still turn this reading into g."""
        steps = g.get("steps", [])
        if len(tokens) > len(steps) or not tokens:
            return False
        for i, t in enumerate(tokens[:-1]):
            if not self.step(g, i, t):
                return False
        last = len(tokens) - 1
        if len(steps) > len(tokens):
            return bool(self.step(g, last, tokens[last], partial=True))
        st, t = steps[last], tokens[last]
        return t["type"] == "tap" and st["type"] == "tap" and t["count"] < st["count"] and bool(self.step(g, last, t, partial=True))

    def best(self, gestures, tokens, exe):
        found = []
        for g in gestures:
            s = self.full(g, tokens)
            if s:
                app = (g.get("app") or "").lower()
                found.append((1 if app and app == exe else 0, s, g))
        found.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return found[0][2] if found else None

    def decide(self, gestures, tokens, exe):
        """('fire', g) when sure, ('fail', None) when nothing can match, ('wait', None) otherwise."""
        g = self.best(gestures, tokens, exe)
        more = any(self.could_continue(x, tokens) for x in gestures)
        if g and not more:
            return "fire", g
        if not g and not more:
            return "fail", None
        return "wait", None


def applicable(gestures, exe):
    return [g for g in gestures if g.get("enabled", True) and (g.get("app") or "").lower() in ("", exe)]


SHAPE_TEXT = {"swipe_left": "swipe left", "swipe_right": "swipe right", "swipe_up": "swipe up",
              "swipe_down": "swipe down", "circle_cw": "circle clockwise", "circle_ccw": "circle anticlockwise"}


def describe_step(st):
    f = st.get("fingers", 1)
    pre = f"{f}-finger " if f > 1 else ""
    if st["type"] == "tap":
        times = {1: "", 2: " twice", 3: " 3 times"}.get(st["count"], f" {st['count']} times")
        return f"{pre}tap{times} ({zone_name(st['x'], st['y'])})".strip()
    if st["type"] == "move":
        return pre + SHAPE_TEXT.get(st["shape"], st["shape"])
    return pre + "drawn shape"


def describe(steps):
    s = ", then ".join(describe_step(x) for x in steps)
    return s[:1].upper() + s[1:]


def token_steps(tokens):
    """Tokens as display steps (for live chips)."""
    out = []
    for t in tokens:
        if t["type"] == "tap":
            out.append({"type": "tap", "x": t["x"], "y": t["y"], "count": t["count"], "fingers": t["fingers"]})
        else:
            sh = shape_of(t)
            out.append({"type": "move", "shape": sh, "fingers": t["fingers"]} if sh else {"type": "draw", "fingers": t["fingers"]})
    return out


def build(samples):
    """Steps from 2+ recorded samples. Returns (steps, problem) with a plain-language problem or None."""
    if len(samples) < 2:
        return None, "Do the gesture at least 2 times."
    n = len(samples[0])
    if any(len(s) != n for s in samples):
        return None, "Your tries had a different number of steps. Do it exactly the same way each time."
    steps = []
    for i in range(n):
        col = [s[i] for s in samples]
        kinds = {t["type"] for t in col}
        fingers = {t["fingers"] for t in col}
        if len(kinds) > 1 or len(fingers) > 1:
            return None, f"Step {i + 1} was different between tries (tap vs swipe, or finger count)."
        if col[0]["type"] == "tap":
            counts = {t["count"] for t in col}
            if len(counts) > 1:
                return None, f"Step {i + 1}: you tapped a different number of times."
            x = sum(t["x"] for t in col) / len(col)
            y = sum(t["y"] for t in col) / len(col)
            if max(math.dist((t["x"], t["y"]), (x, y)) for t in col) > TAP_RADIUS:
                return None, f"Step {i + 1}: your taps landed in different places."
            steps.append({"type": "tap", "x": round(x, 3), "y": round(y, 3), "count": col[0]["count"], "fingers": col[0]["fingers"]})
        else:
            shapes = {shape_of(t) for t in col}
            if len(shapes) == 1 and None not in shapes:
                steps.append({"type": "move", "shape": shapes.pop(), "fingers": col[0]["fingers"]})
            else:
                steps.append({"type": "draw", "fingers": col[0]["fingers"],
                              "samples": [[list(p) for p in t["path"]] for t in col]})
    return steps, None


def consistency(samples):
    """0..1, how alike the drawn strokes are across tries (1 when there is nothing to compare)."""
    if len(samples) < 2:
        return 1.0
    scores = []
    for i in range(len(samples[0])):
        col = [s[i] for s in samples if i < len(s)]
        if col[0]["type"] != "stroke" or any(t["type"] != "stroke" for t in col):
            continue
        norms = [norm_of(t) for t in col]
        for a in range(len(norms)):
            for b in range(a + 1, len(norms)):
                scores.append(max(0.0, 1 - distance(norms[a], norms[b]) / 0.35))
    return round(sum(scores) / len(scores), 2) if scores else 1.0
