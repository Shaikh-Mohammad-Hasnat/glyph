"""Low-level mouse hook that freezes the cursor while a gesture is being drawn.
Mouse only: Glyph never hooks the keyboard."""
import ctypes
import threading
from ctypes import wintypes as wt

from . import win32 as w

WH_MOUSE_LL = 14
WM_MOUSEMOVE = 0x0200
DOWNS = {0x0201, 0x0204, 0x0207, 0x020B}
UPS = {0x0202, 0x0205, 0x0208, 0x020C}
LLMHF_INJECTED = 0x01


class MouseGuard:
    def __init__(self, should_swallow):
        self.should_swallow = should_swallow  # ('move' | 'down' | 'up') -> bool, must return fast
        self.thread_id = None
        self._thread = threading.Thread(target=self._run, name="glyph-guard", daemon=True)
        self.ready = threading.Event()

    def start(self):
        self._thread.start()
        self.ready.wait(3)
        return self

    def stop(self):
        if self.thread_id:
            w.user32.PostThreadMessageW(self.thread_id, w.WM_QUIT, 0, 0)

    def _proc(self, code, wparam, lparam):
        if code == 0:
            info = ctypes.cast(lparam, ctypes.POINTER(w.MSLLHOOKSTRUCT)).contents
            if not info.flags & LLMHF_INJECTED:
                try:
                    kind = ("move" if wparam == WM_MOUSEMOVE else "down" if wparam in DOWNS else "up" if wparam in UPS
                            else "wheel" if wparam in (0x020A, 0x020E) else None)
                    if kind and self.should_swallow(kind):
                        return 1
                except Exception:
                    pass
        return w.user32.CallNextHookEx(None, code, wparam, lparam)

    def _run(self):
        self.thread_id = w.kernel32.GetCurrentThreadId()
        self._cb = w.HOOKPROC(self._proc)
        self.hook = w.user32.SetWindowsHookExW(WH_MOUSE_LL, self._cb, w.kernel32.GetModuleHandleW(None), 0)
        self.ready.set()
        msg = wt.MSG()
        while w.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        if self.hook:
            w.user32.UnhookWindowsHookEx(self.hook)
