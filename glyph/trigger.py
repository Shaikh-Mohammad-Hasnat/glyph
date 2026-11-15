"""Turns raw touch frames into gesture readings.

IDLE --start signal--> READING. While reading, every touch becomes a token:
  tap    {type:'tap', x, y, count, fingers}   (quick taps in the same spot add to count)
  stroke {type:'stroke', path, fingers}       (one or two fingers moving)
A reading ends after a short pause with no touch, or earlier when the engine has a sure match.
States: IDLE, ARMED (reading, no finger down), DRAWING (reading, finger down), RECORD (wizard).
"""
import math
import time

IDLE, ARMED, DRAWING, RECORD = "idle", "armed", "drawing", "record"

TAP_MAX_S = 0.35
TAP_MAX_MOVE = 0.06
HOLD_S = 0.45
HOLD_MAX_MOVE = 0.04
CORNER = 0.2
MULTI_TAP_S = 0.45
MULTI_TAP_DIST = 0.2
QUIET_S = 0.3
MIN_STROKE = 0.06
RECORD_GAP = 0.9


def zone_name(x, y):
    col = "left" if x < 0.33 else "right" if x > 0.67 else "center"
    row = "top" if y < 0.33 else "bottom" if y > 0.67 else "middle"
    if row == "middle":
        return col
    if col == "center":
        return row
    return f"{row}-{col}"


class _Session:
    def __init__(self, t, contacts, aspect, button):
        self.t0 = self.t1 = t
        self.aspect = aspect
        self.max_fingers = len(contacts)
        self.n = len(contacts)
        self.first = {c.id: (c.x, c.y) for c in contacts}
        self.move = 0.0
        self.pressed = button
        self.held = False  # this touch was the corner hold that started the reading
        cx, cy = _centroid(contacts)
        self.start = (cx, cy)
        self.path = [(cx * aspect, cy)]

    def update(self, t, contacts, button):
        self.t1 = t
        self.pressed = self.pressed or button
        n = len(contacts)
        for c in contacts:
            fx, fy = self.first.setdefault(c.id, (c.x, c.y))
            self.move = max(self.move, math.hypot((c.x - fx) * self.aspect, c.y - fy))
        cx, cy = _centroid(contacts)
        if n > self.max_fingers:
            self.max_fingers = n
            if t - self.t0 < 0.15:  # second finger landing late: restart the path from the new centre
                self.path = [(cx * self.aspect, cy)]
                self.start = (cx, cy)
        if n == self.n:
            self.path.append((cx * self.aspect, cy))
        self.n = n

    def is_tap(self):
        return self.t1 - self.t0 <= TAP_MAX_S and self.move <= TAP_MAX_MOVE and not self.pressed


class _MouseSession:
    """A mouse press-drag-release while reading. Same shape as a touch session so tokens come out alike.
    x, y are 0..1 across the screen; the path is scaled so screen height = 1 (like the pad)."""
    TAP_MOVE = 0.015

    def __init__(self, t, x, y, aspect, fingers):
        self.t0 = self.t1 = t
        self.aspect = aspect
        self.max_fingers = self.n = fingers
        self.start = (x, y)
        self.path = [(x * aspect, y)]
        self.move = 0.0
        self.pressed = self.held = False

    def update(self, t, x, y):
        self.t1 = t
        self.move = max(self.move, math.hypot((x - self.start[0]) * self.aspect, y - self.start[1]))
        self.path.append((x * self.aspect, y))

    def is_tap(self):
        return self.t1 - self.t0 <= 0.5 and self.move <= self.TAP_MOVE


class Trigger:
    def __init__(self, modes=("three_tap",), timeout=1.0, gap=0.6, on_state=None, on_path=None,
                 on_tokens=None, on_end=None, on_sample=None, on_live=None):
        self.modes = {modes} if isinstance(modes, str) else set(modes)
        self.timeout = timeout
        self.gap = gap
        self.on_state = on_state or (lambda s: None)
        self.on_path = on_path or (lambda p: None)
        self.on_tokens = on_tokens or (lambda toks: None)  # after each new/updated token while reading
        self.on_end = on_end or (lambda toks: None)  # reading ended by a pause
        self.on_sample = on_sample or (lambda toks: None)  # RECORD: one complete sample
        self.on_live = on_live or (lambda toks: None)  # RECORD: tokens so far
        self.on_hold = lambda: None  # three-finger hold recognised, waiting for the lift
        self.state = IDLE
        self.session = None
        self.msession = None
        self.mouse_input = True
        self.tokens = []
        self.armed_at = 0.0
        self.last_touch_end = 0.0
        self.last_pad_end = -9.0
        self.quiet_until = 0.0
        self.paused = False
        self.button = False
        self._held = 0
        self._last_was_gesture = False

    def _set(self, state):
        if state != self.state:
            self.state = state
            self.on_state(state)

    # ---- input ----
    def feed(self, frame):
        if self.paused and self.state != RECORD:
            self.session = None
            return
        t, contacts = frame.t, frame.contacts
        self.button = getattr(frame, "button", False)
        if contacts:
            if self.session is None:
                self.session = _Session(t, contacts, frame.aspect, self.button)
                self._on_start()
            else:
                self.session.update(t, contacts, self.button)
                self._on_move()
        elif self.session is not None:
            s, self.session = self.session, None
            self.quiet_until = t + QUIET_S
            self.last_touch_end = self.last_pad_end = t
            self._on_finish_touch(s)

    def mouse(self, kind, x, y, button=1, aspect=16 / 9, t=None):
        """Mouse input while reading (or recording): 'down' / 'move' / 'up' with x, y as 0..1 of the screen.
        Left button counts as one finger, right button as two."""
        t = time.perf_counter() if t is None else t
        if not self.mouse_input or self.state not in (ARMED, DRAWING, RECORD) or self.session is not None:
            return
        if kind == "down":
            self.msession = _MouseSession(t, x, y, aspect, 2 if button == 3 else 1)
            self._last_was_gesture = False
            if self.state == ARMED:
                self._set(DRAWING)
        elif self.msession is None:
            return
        elif kind == "move":
            self.msession.update(t, x, y)
            if self.msession.move > _MouseSession.TAP_MOVE:
                self.on_path(self.msession.path)
        elif kind == "up":
            s, self.msession = self.msession, None
            s.update(t, x, y)
            self.last_touch_end = t
            self._on_finish_touch(s)

    def _busy(self):
        return self.session is not None or self.msession is not None

    def tick(self, now=None):
        now = time.perf_counter() if now is None else now
        s = self.session
        if self.state == ARMED and not self._busy():
            if not self.tokens and now - self.armed_at > self.timeout:
                self.cancel()
            elif self.tokens and now - self.last_touch_end > self.gap:
                toks = self.tokens
                self.finish()
                self.on_end(toks)
        elif self.state == RECORD and not self._busy() and self.tokens and now - self.last_touch_end > RECORD_GAP:
            toks, self.tokens = self.tokens, []
            self.on_sample(toks)
        elif (self.state == IDLE and s and not s.held and "three_hold" in self.modes and s.max_fingers == 3
              and s.n == 3 and now - s.t0 >= HOLD_S and s.move <= HOLD_MAX_MOVE):
            s.held = True  # reading starts only once these fingers are lifted (see _on_finish_touch)
            self.on_hold()
        elif (self.state == IDLE and s and "corner_hold" in self.modes and s.max_fingers == 1
              and now - s.t0 >= HOLD_S and s.move <= HOLD_MAX_MOVE and self._in_corner(*s.start)):
            self._arm(now)
            self._set(DRAWING)  # finger still down: keep it as the first stroke if it moves
            s.path = s.path[-1:]
            s.t0, s.move, s.first = now, 0.0, {}
            s.held = True

    def start_now(self):
        """Start reading from outside the touchpad (the keyboard shortcut)."""
        if self.state == IDLE and not self.paused:
            self._arm(time.perf_counter())

    def cancel(self):
        self.tokens = []
        self.msession = None
        self._set(IDLE)

    def finish(self):
        """End the reading now (the engine found its match or gave up)."""
        self.tokens = []
        self.msession = None
        self._last_was_gesture = True
        self._set(IDLE)

    def record(self, on):
        self.tokens = []
        self._set(RECORD if on else IDLE)

    def touching(self):
        return self._busy()

    # ---- mouse guard asks this; must be cheap ----
    def should_swallow(self, kind, now=None):
        """kind: 'move', 'down', 'up' or 'wheel'. An 'up' is swallowed only if its 'down' was."""
        now = time.perf_counter() if now is None else now
        if kind == "up":
            if self._held > 0:
                self._held -= 1
                return True
            return False
        st = self.state
        if kind == "down":
            if self._swallow_down(now):
                self._held += 1
                return True
            return False
        if st in (ARMED, DRAWING):
            if kind == "move" and self.mouse_input:
                return self.session is not None  # a finger on the pad is frozen; a real mouse moves freely
            return True
        if st == RECORD:
            return self.session is not None or now < self.quiet_until
        return now < self.quiet_until and self._last_was_gesture

    def _swallow_down(self, now):
        st = self.state
        if st in (ARMED, DRAWING):
            if self.session is not None:
                return True
            if now - self.last_pad_end < QUIET_S:
                return True  # the click Windows makes from a tap we just read
            if self.mouse_input:
                return False  # a mouse click: let it reach the reading layer, it becomes part of the gesture
            self.cancel()  # mouse input off: a real click gives the mouse back
            return False
        if st == RECORD:
            return self.session is not None or now < self.quiet_until
        return now < self.quiet_until and self._last_was_gesture

    # ---- internals ----
    def _in_corner(self, x, y):
        return (x < CORNER or x > 1 - CORNER) and (y < CORNER or y > 1 - CORNER)

    def _arm(self, t):
        self._last_was_gesture = True
        self.armed_at = t
        self.last_touch_end = t
        self.tokens = []
        self._set(ARMED)

    def _on_start(self):
        self._last_was_gesture = False
        if self.state == ARMED:
            self._set(DRAWING)

    def _on_move(self):
        s = self.session
        if self.state in (DRAWING, RECORD) and s.move > TAP_MAX_MOVE:
            self.on_path(s.path)
        elif self.state == IDLE and self.modes & {"corner_hold", "three_hold"}:
            self.tick(s.t1)

    def _token(self, s):
        if s.is_tap() and not s.held:
            return {"type": "tap", "x": round(s.start[0], 3), "y": round(s.start[1], 3), "count": 1,
                    "fingers": s.max_fingers, "t": s.t1}
        if _length(s.path) >= MIN_STROKE:
            return {"type": "stroke", "path": [(round(x, 4), round(y, 4)) for x, y in s.path], "fingers": s.max_fingers}
        return None  # a hold or a wobble: not part of the gesture

    def _add(self, tok):
        last = self.tokens[-1] if self.tokens else None
        if (tok["type"] == "tap" and last and last["type"] == "tap" and last["fingers"] == tok["fingers"]
                and tok["t"] - last["t"] <= MULTI_TAP_S and math.dist((tok["x"], tok["y"]), (last["x"], last["y"])) <= MULTI_TAP_DIST):
            last["count"] += 1
            last["t"] = tok["t"]
        else:
            self.tokens.append(tok)

    def _on_finish_touch(self, s):
        if self.state == RECORD:
            tok = self._token(s)
            if tok:
                self._add(tok)
                self.on_live(self.tokens)
            return
        if self.state == DRAWING:
            self._set(ARMED)
            tok = self._token(s)
            if tok:
                self._add(tok)
                self.on_tokens(self.tokens)
            return
        if self.state != IDLE:
            return
        if s.held:  # three-finger hold: fingers are off the pad now, so start reading clean
            self._arm(s.t1)
            return
        tap_mode = {2: "two_tap", 3: "three_tap", 4: "four_tap"}.get(s.max_fingers)
        if tap_mode in self.modes and s.t1 - s.t0 <= TAP_MAX_S and s.move <= TAP_MAX_MOVE:
            self._arm(s.t1)


def _centroid(contacts):
    return sum(c.x for c in contacts) / len(contacts), sum(c.y for c in contacts) / len(contacts)


def _length(p):
    return sum(math.dist(p[i - 1], p[i]) for i in range(1, len(p)))
