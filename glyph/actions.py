"""What a gesture does. Every action is a small dict saved in the config."""
import ctypes
import math
import os
import webbrowser
from pathlib import Path

from . import win32 as w

VK = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "tab": 0x09, "enter": 0x0D, "esc": 0x1B,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21,
    "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "insert": 0x2D,
    "printscreen": 0x2C,
    "play_pause": 0xB3, "next_track": 0xB0, "prev_track": 0xB1, "vol_up": 0xAF, "vol_down": 0xAE, "mute": 0xAD,
}
VK.update({f"f{i}": 0x6F + i for i in range(1, 25)})
VK.update({chr(c): c for c in range(ord("0"), ord("9") + 1)})
VK.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
EXTENDED = {"left", "up", "right", "down", "home", "end", "pageup", "pagedown", "insert", "delete", "win"}

# Plain-language presets that non-tech users pick from a list.
PRESETS = {
    "next_tab": ("Next tab", ["ctrl", "tab"]),
    "prev_tab": ("Previous tab", ["ctrl", "shift", "tab"]),
    "new_tab": ("New tab", ["ctrl", "t"]),
    "close_tab": ("Close tab", ["ctrl", "w"]),
    "reopen_tab": ("Reopen closed tab", ["ctrl", "shift", "t"]),
    "back": ("Back", ["alt", "left"]),
    "forward": ("Forward", ["alt", "right"]),
    "refresh": ("Refresh", ["f5"]),
    "switch_window": ("Switch to last window", ["alt", "tab"]),
    "task_view": ("Show all windows", ["win", "tab"]),
    "show_desktop": ("Show desktop", ["win", "d"]),
    "next_desktop": ("Next virtual desktop", ["ctrl", "win", "right"]),
    "prev_desktop": ("Previous virtual desktop", ["ctrl", "win", "left"]),
    "screenshot": ("Screenshot (snip)", ["win", "shift", "s"]),
    "copy": ("Copy", ["ctrl", "c"]),
    "paste": ("Paste", ["ctrl", "v"]),
    "undo": ("Undo", ["ctrl", "z"]),
    "redo": ("Redo", ["ctrl", "y"]),
    "save": ("Save", ["ctrl", "s"]),
    "find": ("Find", ["ctrl", "f"]),
    "minimize": ("Minimize", ["win", "down"]),
    "maximize": ("Maximize", ["win", "up"]),
    "snap_left": ("Snap left", ["win", "left"]),
    "snap_right": ("Snap right", ["win", "right"]),
    "select_all": ("Select all", ["ctrl", "a"]),
    "search": ("Search", ["win", "s"]),
    "task_manager": ("Task Manager", ["ctrl", "shift", "esc"]),
    "notifications": ("Notifications", ["win", "n"]),
    "close_window": ("Close window", ["alt", "f4"]),
    "file_explorer": ("Open File Explorer", ["win", "e"]),
    "settings": ("Open Windows Settings", ["win", "i"]),
    "play_pause": ("Play / pause music", ["play_pause"]),
    "next_track": ("Next song", ["next_track"]),
    "prev_track": ("Previous song", ["prev_track"]),
    "vol_up": ("Volume up", ["vol_up"]),
    "vol_down": ("Volume down", ["vol_down"]),
    "mute": ("Mute", ["mute"]),
}


def _key(vk, up, extended):
    i = w.INPUT(type=1)
    i.u.ki = w.KEYBDINPUT(wVk=vk, dwFlags=(0x2 if up else 0) | (0x1 if extended else 0))
    return i


def send_keys(keys):
    keys = [k.lower() for k in keys]
    bad = [k for k in keys if k not in VK]
    if bad:
        raise ValueError(f"unknown key(s): {', '.join(bad)}")
    seq = [_key(VK[k], False, k in EXTENDED) for k in keys] + [_key(VK[k], True, k in EXTENDED) for k in reversed(keys)]
    arr = (w.INPUT * len(seq))(*seq)
    w.user32.SendInput(len(seq), arr, ctypes.sizeof(w.INPUT))


def key_down(k):
    arr = (w.INPUT * 1)(_key(VK[k], False, k in EXTENDED))
    w.user32.SendInput(1, arr, ctypes.sizeof(w.INPUT))


def key_up(k):
    arr = (w.INPUT * 1)(_key(VK[k], True, k in EXTENDED))
    w.user32.SendInput(1, arr, ctypes.sizeof(w.INPUT))


class WindowDial:
    """Holds Alt and steps through the Alt+Tab switcher while the finger circles. Lifting picks the window."""
    START = math.radians(270)
    STEP = math.radians(90)

    def __init__(self):
        self.active = False
        self.sign = 1
        self.sent = 0

    def update(self, turn):
        """turn: signed total turning so far. Returns True while the dial is in control."""
        if not self.active:
            if abs(turn) < self.START:
                return False
            self.active, self.sign, self.sent = True, (1 if turn > 0 else -1), 0
            key_down("alt")
        target = self.sign * (1 + int((self.sign * turn - self.START) // self.STEP))
        while self.sent < target:
            send_keys(["tab"])
            self.sent += 1
        while self.sent > target:
            send_keys(["shift", "tab"])
            self.sent -= 1
        return True

    def release(self):
        if self.active:
            key_up("alt")
        self.active = False


def type_text(text):
    seq = []
    raw = text.encode("utf-16-le")
    for u in (int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)):
        for up in (False, True):
            i = w.INPUT(type=1)
            i.u.ki = w.KEYBDINPUT(wVk=0, wScan=u, dwFlags=0x4 | (0x2 if up else 0))
            seq.append(i)
    if seq:
        arr = (w.INPUT * len(seq))(*seq)
        w.user32.SendInput(len(seq), arr, ctypes.sizeof(w.INPUT))


def describe(action):
    t = action.get("type")
    if t == "preset":
        return PRESETS.get(action.get("preset"), ("?",))[0]
    if t == "keys":
        return " + ".join(k.capitalize() for k in action.get("keys", []))
    if t == "open":
        return "Open " + (action.get("label") or Path(action.get("target", "")).stem)
    if t == "url":
        return "Open " + action.get("url", "")
    if t == "text":
        return f'Type "{action.get("text", "")[:24]}"'
    if t == "lock":
        return "Lock the PC"
    if t == "dial":
        return "Window switcher (like Alt+Tab)"
    return "Nothing"


def run(action):
    t = action.get("type")
    if t == "preset":
        send_keys(PRESETS[action["preset"]][1])
    elif t == "keys":
        send_keys(action["keys"])
    elif t == "open":
        target = action["target"]
        if target.lower().startswith("shell:"):
            import subprocess
            subprocess.Popen(["explorer.exe", target])
        else:
            os.startfile(target)
    elif t == "url":
        url = action["url"]
        webbrowser.open(url if "://" in url else "https://" + url)
    elif t == "text":
        type_text(action["text"])
    elif t == "lock":
        w.user32.LockWorkStation()
    elif t == "dial":
        send_keys(["alt", "tab"])  # a circle that ended before the dial engaged: one plain switch


_apps_cache = None


def all_apps():
    """Every app in the Start menu's 'All apps' list, Store apps included. Launched via shell:AppsFolder."""
    global _apps_cache
    if _apps_cache is not None:
        return _apps_cache
    import json
    import subprocess
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
            capture_output=True, timeout=20, creationflags=0x08000000).stdout.decode("utf-8", "replace")
        rows = json.loads(out) if out.strip() else []
        rows = [rows] if isinstance(rows, dict) else rows
        skip = ("uninstall", "readme", "help", "website", "documentation", "release notes")
        apps, seen = [], set()
        for r in rows:
            name = (r.get("Name") or "").strip()
            if not name or name.lower() in seen or any(s in name.lower() for s in skip):
                continue
            seen.add(name.lower())
            apps.append({"label": name, "target": "shell:AppsFolder\\" + r["AppID"]})
        if apps:
            _apps_cache = sorted(apps, key=lambda a: a["label"].lower())
            return _apps_cache
    except Exception:
        pass
    _apps_cache = start_menu_apps()
    return _apps_cache


def start_menu_apps():
    """Fallback app list from Start menu shortcuts."""
    roots = [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
             Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs"]
    seen, apps = set(), []
    skip = ("uninstall", "readme", "help", "website", "documentation", "release notes")
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*.lnk"):
            name = p.stem
            if name.lower() in seen or any(s in name.lower() for s in skip):
                continue
            seen.add(name.lower())
            apps.append({"label": name, "target": str(p)})
    return sorted(apps, key=lambda a: a["label"].lower())
