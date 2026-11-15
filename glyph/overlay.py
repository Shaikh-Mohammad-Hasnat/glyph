"""On-screen parts of a reading.

layer : full-screen dim window. While reading it is brought to the front and takes focus, so scrolls, zooms
        and clicks can't reach the app underneath. Esc cancels. Focus goes back to the previous app at the end.
card  : click-through card above the layer: what has been read so far (chips) + the live trail, then the result.
bubble: small faint circle that stays on screen. Click = start a reading (for mouse users), drag = move it.
"""
import ctypes
import queue
import threading
import time
from ctypes import wintypes as wt

u = ctypes.windll.user32
k32 = ctypes.windll.kernel32
u.GetForegroundWindow.restype = wt.HWND
u.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.c_void_p]
u.SetForegroundWindow.argtypes = [wt.HWND]
u.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
u.BringWindowToTop.argtypes = [wt.HWND]
u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
u.SetFocus.argtypes = [wt.HWND]
u.IsWindow.argtypes = [wt.HWND]
u.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
u.IsWindowVisible.argtypes = [wt.HWND]

GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x80000, 0x20, 0x80, 0x08000000, 0x8
HWND_TOPMOST = wt.HWND(-1)
SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x2, 0x1, 0x10, 0x40
KEY = "#010203"
W, H = 360, 230
BG, FG, MUTED, OK, BAD, ACC = "#17181c", "#f4f4f5", "#a1a1aa", "#4ade80", "#f87171", "#60a5fa"
BUBBLE_IDLE, BUBBLE_HOVER = 0.4, 0.95


def force_foreground(hwnd):
    """SetForegroundWindow is refused for background apps; attaching to the foreground thread's input gets past it."""
    fg = u.GetForegroundWindow()
    if fg == hwnd:
        return True
    fg_thread = u.GetWindowThreadProcessId(fg, None) if fg else 0
    me = u.GetWindowThreadProcessId(hwnd, None)
    attached = bool(fg_thread and fg_thread != me and u.AttachThreadInput(fg_thread, me, True))
    try:
        u.ShowWindow(hwnd, 5)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        u.SetFocus(hwnd)
    finally:
        if attached:
            u.AttachThreadInput(fg_thread, me, False)
    if u.GetForegroundWindow() != hwnd:  # last resort: a synthetic Alt press unlocks SetForegroundWindow
        u.keybd_event(0x12, 0, 0, 0)
        u.keybd_event(0x12, 0, 2, 0)
        u.SetForegroundWindow(hwnd)
    return u.GetForegroundWindow() == hwnd


class Overlay:
    def __init__(self, on_escape=None, on_mouse=None, bubble=False, bubble_pos=None, on_bubble_click=None, on_bubble_move=None):
        self.on_mouse = on_mouse or (lambda *a: None)
        self.bubble_on, self.bubble_pos = bubble, bubble_pos
        self.on_bubble_click = on_bubble_click or (lambda: None)
        self.on_bubble_move = on_bubble_move or (lambda x, y: None)
        self.q = queue.Queue()
        self.enabled = True  # result card
        self.dim = True
        self.on_escape = on_escape or (lambda: None)
        self.prev = None
        self.layer_hwnd = None
        self.ready = threading.Event()
        threading.Thread(target=self._run, name="glyph-overlay", daemon=True).start()
        self.ready.wait(3)

    # ---- called from the engine thread ----
    def grab(self):
        """Bring the reading layer to the front with focus. Safe to call from any thread."""
        if not self.layer_hwnd:
            return False
        fg = u.GetForegroundWindow()
        if fg and fg not in (self.layer_hwnd, self.card_hwnd):
            self.prev = fg
        u.SetWindowPos(self.layer_hwnd, HWND_TOPMOST, self.vx, self.vy, self.vw, self.vh, SWP_SHOWWINDOW)
        ok = force_foreground(self.layer_hwnd)
        u.SetWindowPos(self.card_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        return ok

    def release(self, restore=True):
        """Hide the layer and hand focus back to the app the user was in."""
        if self.layer_hwnd:
            u.ShowWindow(self.layer_hwnd, 0)
        if restore and self.prev and u.IsWindow(self.prev):
            force_foreground(self.prev)
            time.sleep(0.04)  # let the app settle before keys arrive
        self.prev = None

    def event(self, kind, *args):
        self.q.put((kind, args))

    # ---- tk thread ----
    def _run(self):
        import tkinter as tk
        self.root = r = tk.Tk()
        r.withdraw()
        self.vx, self.vy = u.GetSystemMetrics(76), u.GetSystemMetrics(77)
        self.vw, self.vh = u.GetSystemMetrics(78), u.GetSystemMetrics(79)

        lay = self.layer = tk.Toplevel(r)
        lay.title("Glyph is reading")
        lay.overrideredirect(True)
        lay.attributes("-topmost", True)
        lay.attributes("-alpha", 0.28)
        lay.configure(bg="#000000", cursor="crosshair")
        lay.geometry(f"{self.vw}x{self.vh}+{self.vx}+{self.vy}")
        lay.bind("<Escape>", lambda e: self.on_escape())
        aspect = self.vw / max(1, self.vh)
        held = {"b": 0}

        def mouse(kind, e):
            if kind == "down":
                held["b"] = e.num
            elif not held["b"]:
                return
            self.on_mouse(kind, e.x / max(1, self.vw), e.y / max(1, self.vh), held["b"], aspect)
            if kind == "up":
                held["b"] = 0

        lay.bind("<ButtonPress-1>", lambda e: mouse("down", e))
        lay.bind("<ButtonPress-3>", lambda e: mouse("down", e))
        lay.bind("<Motion>", lambda e: mouse("move", e))
        lay.bind("<ButtonRelease-1>", lambda e: mouse("up", e))
        lay.bind("<ButtonRelease-3>", lambda e: mouse("up", e))
        lay.update()
        self.layer_hwnd = int(lay.wm_frame(), 16)
        u.SetWindowLongW(self.layer_hwnd, GWL_EXSTYLE, u.GetWindowLongW(self.layer_hwnd, GWL_EXSTYLE) | WS_EX_TOOLWINDOW)
        u.ShowWindow(self.layer_hwnd, 0)
        self.layer_alpha = lambda on: lay.attributes("-alpha", 0.28 if on else 0.02)  # 0.02, not 0: must still catch clicks

        card = self.card = tk.Toplevel(r)
        card.overrideredirect(True)
        card.attributes("-topmost", True)
        card.attributes("-alpha", 0.96)
        card.attributes("-transparentcolor", KEY)
        card.configure(bg=KEY)
        sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        card.geometry(f"{W}x{H}+{(sw - W) // 2}+{sh - H - 110}")
        self.c = tk.Canvas(card, width=W, height=H, bg=KEY, highlightthickness=0)
        self.c.pack()
        card.update()
        self.card_hwnd = int(card.wm_frame(), 16)
        u.SetWindowLongW(self.card_hwnd, GWL_EXSTYLE, u.GetWindowLongW(self.card_hwnd, GWL_EXSTYLE)
                         | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
        u.ShowWindow(self.card_hwnd, 0)
        self.hide_job, self.visible, self.chips, self.last = None, False, [], []
        self._make_bubble(tk)
        self.ready.set()
        r.after(16, self._pump)
        r.mainloop()

    def _make_bubble(self, tk):
        s = self.bsize = round(46 * u.GetDpiForSystem() / 96)
        b = self.bubble = tk.Toplevel(self.root)
        b.overrideredirect(True)
        b.attributes("-topmost", True)
        b.attributes("-transparentcolor", KEY)
        b.attributes("-alpha", BUBBLE_IDLE)
        b.configure(bg=KEY, cursor="hand2")
        c = tk.Canvas(b, width=s, height=s, bg=KEY, highlightthickness=0)
        c.pack()
        m = max(2, s // 14)
        c.create_oval(m, m, s - m, s - m, fill=BG, outline=ACC, width=max(2, s // 22))
        wave = [(0.3, 0.6), (0.42, 0.36), (0.56, 0.64), (0.7, 0.4)]
        c.create_line(*[v * s for p in wave for v in p], fill=ACC, width=max(2, s // 14), smooth=True, capstyle="round")
        x, y = self._bubble_xy()
        b.geometry(f"{s}x{s}+{x}+{y}")
        b.update()
        self.bubble_hwnd = int(b.wm_frame(), 16)
        u.SetWindowLongW(self.bubble_hwnd, GWL_EXSTYLE, u.GetWindowLongW(self.bubble_hwnd, GWL_EXSTYLE)
                         | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)  # clicking it must not take focus from the user's app
        u.ShowWindow(self.bubble_hwnd, 4 if self.bubble_on else 0)
        st = {}

        def press(e):
            st.update(x=e.x_root, y=e.y_root, wx=b.winfo_x(), wy=b.winfo_y(), drag=False)

        def motion(e):
            if not st:
                return
            dx, dy = e.x_root - st["x"], e.y_root - st["y"]
            if not st["drag"] and abs(dx) + abs(dy) < 6:
                return
            st["drag"] = True
            b.geometry(f"+{st['wx'] + dx}+{st['wy'] + dy}")

        def release(e):
            if not st:
                return
            if st["drag"]:
                self.bubble_pos = [b.winfo_x(), b.winfo_y()]
                self.on_bubble_move(*self.bubble_pos)
            else:  # off the tk thread, like the hotkey: starting a reading moves focus to the layer
                threading.Thread(target=self.on_bubble_click, daemon=True).start()
            st.clear()

        c.bind("<ButtonPress-1>", press)
        c.bind("<B1-Motion>", motion)
        c.bind("<ButtonRelease-1>", release)
        c.bind("<Enter>", lambda e: b.attributes("-alpha", BUBBLE_HOVER))
        c.bind("<Leave>", lambda e: b.attributes("-alpha", BUBBLE_IDLE))
        self.root.after(3000, self._bubble_keep_on_top)

    def _bubble_xy(self):
        s = self.bsize
        if self.bubble_pos:  # keep it on screen if a monitor was unplugged
            x, y = self.bubble_pos
            return (min(max(int(x), self.vx), self.vx + self.vw - s), min(max(int(y), self.vy), self.vy + self.vh - s))
        return u.GetSystemMetrics(0) - s - 28, int(u.GetSystemMetrics(1) * 0.62)

    def _bubble_keep_on_top(self):
        if self.bubble_on and not u.IsWindowVisible(self.layer_hwnd):
            u.SetWindowPos(self.bubble_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        self.root.after(3000, self._bubble_keep_on_top)

    def _show(self):
        if not self.visible:
            u.ShowWindow(self.card_hwnd, 4)
            self.visible = True
        u.SetWindowPos(self.card_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
            self.hide_job = None

    def _hide(self):
        u.ShowWindow(self.card_hwnd, 0)
        self.visible, self.hide_job = False, None

    def _card(self, title, color=FG, sub=""):
        c = self.c
        c.delete("all")
        r = 24
        x0, y0, x1, y1 = 2, 2, W - 2, H - 2
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1,
               x0, y1 - r, x0, y0 + r, x0, y0]
        c.create_polygon(pts, smooth=True, fill=BG, outline="#2a2b31")
        c.create_text(W // 2, H - 44, text=title, fill=color, font=("Segoe UI Semibold", 12), width=W - 30)
        if sub:
            c.create_text(W // 2, H - 20, text=sub, fill=MUTED, font=("Segoe UI", 9), width=W - 30)

    def _chips(self):
        if not self.chips:
            return
        text = "  ›  ".join(self.chips)
        self.c.create_text(W // 2, 22, text=text, fill=ACC, font=("Segoe UI Semibold", 10), width=W - 30)

    def _trail(self, path):
        if len(path) < 2:
            return
        xs, ys = [p[0] for p in path], [p[1] for p in path]
        size = max(max(xs) - min(xs), max(ys) - min(ys)) or 1
        box, ox, oy = 105, W // 2, 96
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        flat = []
        for x, y in path[:: max(1, len(path) // 120)]:
            flat += [ox + (x - cx) / size * box, oy + (y - cy) / size * box]
        if len(flat) >= 4:
            self.c.create_line(*flat, fill=ACC, width=4, capstyle="round", joinstyle="round", smooth=True)
            self.c.create_oval(flat[-2] - 5, flat[-1] - 5, flat[-2] + 5, flat[-1] + 5, fill="#93c5fd", outline="")

    def _reading(self, title="Reading your gesture…"):
        self._show()
        self._card(title, FG, "Touchpad or mouse: tap, swipe or draw  ·  Esc to cancel")
        self._chips()
        self._trail(self.last)

    def _pump(self):
        try:
            while True:
                kind, args = self.q.get_nowait()
                if kind == "hold":
                    self.chips, self.last = [], []
                    self._show()
                    self._card("Lift your fingers to start", FG, "Then tap, swipe or draw")
                elif kind == "start":
                    self.chips, self.last = [], []
                    self.layer_alpha(self.dim)
                    self._reading()
                elif kind == "chips":
                    self.chips, self.last = args[0], []
                    self._reading()
                elif kind == "path" and self.visible:
                    self.last = args[0]
                    self._reading("Drawing…")
                elif kind == "result":
                    text, ok = args
                    if self.enabled:
                        self._show()
                        self._card(("✓  " if ok else "✕  ") + text, OK if ok else BAD)
                        self._chips()
                        self._trail(self.last)
                        self.hide_job = self.root.after(1200, self._hide)
                    else:
                        self._hide()
                elif kind == "hide":
                    self._hide()
                elif kind == "bubble":
                    self.bubble_on = args[0]
                    u.ShowWindow(self.bubble_hwnd, 4 if self.bubble_on else 0)
                elif kind == "bubble_pos":
                    self.bubble_pos = args[0]
                    x, y = self._bubble_xy()
                    self.bubble.geometry(f"+{x}+{y}")
                elif kind == "state" and args[0] == "idle" and self.visible and not self.hide_job:
                    self.hide_job = self.root.after(300, self._hide)  # cancelled or timed out, no result coming
        except queue.Empty:
            pass
        self.root.after(16, self._pump)
