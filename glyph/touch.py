"""Reads finger contacts from a Windows Precision Touchpad via Raw Input."""
import ctypes
import struct
import threading
import time
from dataclasses import dataclass, field
from ctypes import wintypes as wt

from . import win32 as w

PAGE_GENERIC, PAGE_DIGITIZER = 0x01, 0x0D
U_X, U_Y = 0x30, 0x31
U_TIP, U_CONTACT_ID, U_CONTACT_COUNT = 0x42, 0x51, 0x54
U_TOUCHPAD = 0x05


@dataclass
class Contact:
    id: int
    x: float  # 0..1, left to right
    y: float  # 0..1, top to bottom


@dataclass
class Frame:
    t: float
    contacts: list = field(default_factory=list)
    aspect: float = 1.5  # pad width / height
    button: bool = False  # physical click of a clickpad, so taps and real presses can be told apart


def list_touchpads():
    """Handles of HID devices that report as a Precision Touchpad (usage page 0x0D, usage 0x05)."""
    n = wt.UINT()
    entry = 16 if ctypes.sizeof(ctypes.c_void_p) == 8 else 8
    w.user32.GetRawInputDeviceList(None, ctypes.byref(n), entry)
    if not n.value:
        return []
    buf = (ctypes.c_byte * (entry * n.value))()
    got = w.user32.GetRawInputDeviceList(buf, ctypes.byref(n), entry)
    pads = []
    for i in range(max(0, got)):
        handle = ctypes.c_void_p.from_buffer(buf, i * entry).value
        dtype = ctypes.c_uint32.from_buffer(buf, i * entry + ctypes.sizeof(ctypes.c_void_p)).value
        if dtype != w.RIM_TYPEHID:
            continue
        info = (ctypes.c_byte * 32)()
        struct.pack_into("I", info, 0, 32)
        size = wt.UINT(32)
        if w.user32.GetRawInputDeviceInfoW(handle, 0x2000000B, info, ctypes.byref(size)) == 0xFFFFFFFF:
            continue
        page, usage = struct.unpack_from("HH", info, 20)
        if page == PAGE_DIGITIZER and usage == U_TOUCHPAD:
            pads.append(handle)
    return pads


class _Device:
    """HID layout of one touchpad, read once from its preparsed data."""

    def __init__(self, handle):
        size = wt.UINT()
        w.user32.GetRawInputDeviceInfoW(handle, w.RIDI_PREPARSEDDATA, None, ctypes.byref(size))
        self.pp = ctypes.create_string_buffer(size.value)
        w.user32.GetRawInputDeviceInfoW(handle, w.RIDI_PREPARSEDDATA, self.pp, ctypes.byref(size))
        caps = w.HIDP_CAPS()
        if w.hid.HidP_GetCaps(self.pp, ctypes.byref(caps)) != w.HIDP_STATUS_SUCCESS:
            raise OSError("HidP_GetCaps failed")
        n = wt.USHORT(caps.NumberInputValueCaps)
        vcaps = (w.HIDP_VALUE_CAPS * max(1, n.value))()
        w.hid.HidP_GetValueCaps(w.HIDP_INPUT, vcaps, ctypes.byref(n), self.pp)

        self.count_lc = None
        fingers = {}
        for c in vcaps[:n.value]:
            key = (c.UsagePage, c.Usage)
            if key == (PAGE_DIGITIZER, U_CONTACT_COUNT):
                self.count_lc = c.LinkCollection
            elif key == (PAGE_GENERIC, U_X):
                fingers.setdefault(c.LinkCollection, {})["x"] = (c.LogicalMin, c.LogicalMax, c.PhysicalMax - c.PhysicalMin)
            elif key == (PAGE_GENERIC, U_Y):
                fingers.setdefault(c.LinkCollection, {})["y"] = (c.LogicalMin, c.LogicalMax, c.PhysicalMax - c.PhysicalMin)
        self.fingers = sorted(lc for lc, f in fingers.items() if "x" in f and "y" in f)
        if not self.fingers:
            raise OSError("no finger collections")
        self.xr = fingers[self.fingers[0]]["x"]
        self.yr = fingers[self.fingers[0]]["y"]
        pw, ph = self.xr[2], self.yr[2]
        if pw > 0 and ph > 0:
            self.aspect = pw / ph
        else:
            self.aspect = (self.xr[1] - self.xr[0]) / max(1, self.yr[1] - self.yr[0])
        self.max_buttons = max(1, w.hid.HidP_MaxUsageListLength(w.HIDP_INPUT, PAGE_DIGITIZER, self.pp))
        self.pending = []
        self.expected = 0
        self.button = False

    def _value(self, page, lc, usage, report):
        v = wt.ULONG()
        st = w.hid.HidP_GetUsageValue(w.HIDP_INPUT, page, lc, usage, ctypes.byref(v), self.pp, report, len(report))
        return v.value if st == w.HIDP_STATUS_SUCCESS else None

    def _pressed(self, report):
        usages = (wt.USHORT * 8)()
        n = wt.ULONG(8)
        st = w.hid.HidP_GetUsages(w.HIDP_INPUT, 0x09, 0, usages, ctypes.byref(n), self.pp, report, len(report))
        return st == w.HIDP_STATUS_SUCCESS and n.value > 0

    def _tip(self, lc, report):
        usages = (wt.USHORT * self.max_buttons)()
        n = wt.ULONG(self.max_buttons)
        st = w.hid.HidP_GetUsages(w.HIDP_INPUT, PAGE_DIGITIZER, lc, usages, ctypes.byref(n), self.pp, report, len(report))
        return st == w.HIDP_STATUS_SUCCESS and U_TIP in usages[:n.value]

    def parse(self, report):
        """Returns a list of contacts once a full frame has arrived, else None (hybrid mode spreads frames over reports)."""
        count = self._value(PAGE_DIGITIZER, self.count_lc, U_CONTACT_COUNT, report) if self.count_lc is not None else None
        if count is None:
            count = len(self.fingers)
        if count > 0:
            self.pending, self.expected = [], count
            self.button = self._pressed(report)
        if self.expected == 0:
            return None
        for lc in self.fingers[: self.expected - len(self.pending)]:
            x = self._value(PAGE_GENERIC, lc, U_X, report)
            y = self._value(PAGE_GENERIC, lc, U_Y, report)
            cid = self._value(PAGE_DIGITIZER, lc, U_CONTACT_ID, report)
            if x is None or y is None:
                continue
            tip = self._tip(lc, report)
            nx = (x - self.xr[0]) / max(1, self.xr[1] - self.xr[0])
            ny = (y - self.yr[0]) / max(1, self.yr[1] - self.yr[0])
            self.pending.append((tip, Contact(cid if cid is not None else lc, min(1, max(0, nx)), min(1, max(0, ny)))))
        if len(self.pending) >= self.expected:
            done = [c for tip, c in self.pending if tip]
            self.pending, self.expected = [], 0
            return done
        return None


class TouchReader:
    """Runs a hidden window on its own thread and calls on_frame(Frame) for every touchpad frame."""

    def __init__(self, on_frame):
        self.on_frame = on_frame
        self.devices = {}
        self.thread_id = None
        self.error = None
        self.ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="glyph-touch", daemon=True)

    def start(self):
        self._thread.start()
        self.ready.wait(3)
        if self.error:
            raise OSError(self.error)
        return self

    def stop(self):
        if self.thread_id:
            w.user32.PostThreadMessageW(self.thread_id, w.WM_QUIT, 0, 0)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == w.WM_INPUT:
            try:
                self._on_input(lparam)
            except Exception as e:  # never let a bad report kill the message loop
                print("glyph: bad touch report:", e)
        return w.user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _on_input(self, lparam):
        hsize = ctypes.sizeof(w.RAWINPUTHEADER)
        size = wt.UINT()
        w.user32.GetRawInputData(lparam, w.RID_INPUT, None, ctypes.byref(size), hsize)
        buf = ctypes.create_string_buffer(size.value)
        if w.user32.GetRawInputData(lparam, w.RID_INPUT, buf, ctypes.byref(size), hsize) != size.value:
            return
        header = w.RAWINPUTHEADER.from_buffer(buf)
        if header.dwType != w.RIM_TYPEHID:
            return
        dev = self.devices.get(header.hDevice)
        if dev is None:
            dev = self.devices[header.hDevice] = _Device(header.hDevice)
        size_hid, count = struct.unpack_from("II", buf, hsize)
        raw = buf.raw[hsize + 8: hsize + 8 + size_hid * count]
        for i in range(count):
            contacts = dev.parse(raw[i * size_hid:(i + 1) * size_hid])
            if contacts is not None:
                self.on_frame(Frame(time.perf_counter(), contacts, dev.aspect, dev.button))

    def _run(self):
        self.thread_id = w.kernel32.GetCurrentThreadId()
        self._proc = w.WNDPROC(self._wndproc)
        hinst = w.kernel32.GetModuleHandleW(None)
        wc = w.WNDCLASSW(lpfnWndProc=self._proc, hInstance=hinst, lpszClassName="GlyphTouch")
        w.user32.RegisterClassW(ctypes.byref(wc))
        hwnd = w.user32.CreateWindowExW(0, "GlyphTouch", "GlyphTouch", 0, 0, 0, 0, 0, w.HWND_MESSAGE, None, hinst, None)
        if not hwnd:
            self.error = "could not create window"
            self.ready.set()
            return
        rid = w.RAWINPUTDEVICE(PAGE_DIGITIZER, U_TOUCHPAD, w.RIDEV_INPUTSINK, hwnd)
        if not w.user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)):
            self.error = f"RegisterRawInputDevices failed ({ctypes.get_last_error()})"
            self.ready.set()
            return
        self.ready.set()
        msg = wt.MSG()
        while w.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            w.user32.TranslateMessage(ctypes.byref(msg))
            w.user32.DispatchMessageW(ctypes.byref(msg))
