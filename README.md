# Glyph

**Your touchpad, as a shortcut pad.** Tap, swipe or draw a small move on your Windows laptop touchpad (or with the mouse) and Glyph opens an app, switches windows, runs a keyboard shortcut and more.

![Glyph gestures page](docs/gestures.png)

**Example:** rest three fingers on the touchpad and lift → tap the right edge twice → swipe left → File Explorer opens. A small card shows what Glyph read and what it did:

<p align="center"><img src="docs/overlay.png" width="460" alt="Result card after a gesture, next to the floating mouse button"></p>

## What it does

- **Start a gesture, then do it.** You first give Glyph a start signal (by default: rest three fingers on the pad for a moment and lift them). The screen dims slightly while Glyph is reading, then you do your gesture.
- **Gestures are made of steps.** Where you tap and how many times, with one or two fingers, then a swipe, a circle or any shape you draw. Example: *tap the right edge twice, then swipe left* → open File Explorer.
- **Record your own.** Do the gesture three times, pick what it should do, done. Glyph tells you if your tries were too different.
- **Circle = window switcher.** Draw a circle and Glyph opens the Alt+Tab switcher; every quarter turn moves one window, lifting your finger picks it.
- **Works with the mouse too.** While Glyph is reading, a click counts as a tap and a drag as a swipe or shape (left button = 1 finger, right button = 2). Mouse-only PCs can start with **Ctrl+Alt+G** or the floating button.
- **Floating mouse button.** A small faint circle that stays on screen. Click it to start a gesture with the mouse, drag it anywhere you like. Turn it off in Settings.
- **Different job in different apps.** The same gesture can do one thing in Chrome and another everywhere else.
- **Try it page.** Practise your gestures safely: Glyph shows what it understood but doesn't run anything.

### Things a gesture can do
Open any installed app (Store apps included, with search) or any program file · open a website · press a keyboard shortcut · type text · window switcher · back / forward · Task View · show desktop · snap window left / right · minimise / maximise · search · notifications · Task Manager · lock the PC · and more.

### Ways to start a gesture
Three-finger hold (then lift) · three-finger tap · four-finger tap · two-finger tap · hold one finger in a corner · Ctrl+Alt+G · the floating mouse button. Pick one or several in Settings; Glyph tells you which Windows touchpad setting to change if a method clashes with one.

## Screenshots

| | |
|---|---|
| ![Record a new gesture](docs/new-gesture.png) | ![Choose what it does](docs/choose-action.png) |
| **New gesture:** do it three times; Glyph shows where you tapped and how you moved, and checks your tries match. | **Choose what it does:** open any installed app, a website, a shortcut and more, everywhere or only in one app. |
| ![Try it page](docs/try-it.png) | ![First-run setup](docs/setup.png) |
| **Try it:** practise safely, nothing runs. Shows what Glyph understood. | **One-minute setup:** pick how you start a gesture. |
| ![Start methods](docs/settings.png) | ![Options](docs/settings-options.png) |
| **Start methods:** pick one or more; Glyph tells you which Windows setting to change. | **Options:** start with Windows, mouse, floating button, timing, theme. |

## Download and install

1. Download the latest `Glyph-vX.Y.Z.zip` (or `GlyphSetup.exe`) from the **Releases** page.
2. Unzip it anywhere and run `Glyph.exe`. No Python or anything else needed.
3. Windows SmartScreen may warn you because the app isn't code-signed yet: click **More info → Run anyway**.
4. A one-minute setup walks you through it. After that Glyph lives in the tray (near the clock) and starts with Windows (on by default, switch it off in Settings → Start Glyph with Windows).

**Requirements:** Windows 10 or 11. For touchpad gestures, a Precision Touchpad (Settings → Bluetooth & devices → Touchpad shows the touchpad options). Without one, Glyph still works with the mouse.

## Privacy

- Glyph has **no network code**: nothing is uploaded, no accounts, no analytics, no API keys.
- It reads only touchpad contacts and, while it is reading a gesture, mouse clicks and moves. **It never reads your keyboard** (no keyboard hook; Ctrl+Alt+G is a normal Windows hotkey) and never takes screenshots.
- Your settings and gestures stay on your PC in `%APPDATA%\Glyph\config.json`. Export / Import in Settings lets you back them up.

## Build from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m pytest -q          # unit tests
.\.venv\Scripts\python -m glyph              # run from source
powershell -File build\build.ps1             # dist\Glyph\Glyph.exe (PyInstaller folder build)
ISCC.exe build\installer.iss                 # dist\GlyphSetup.exe (needs Inno Setup 6)
```

`python tools\record.py` prints the raw touchpad contacts, handy for checking a new touchpad.

### How it works

| File | Job |
|---|---|
| `glyph/touch.py` | Reads finger contacts from the Precision Touchpad (Windows Raw Input + HID parsing) |
| `glyph/trigger.py` | Start signal → reading → taps / strokes, for touch and mouse |
| `glyph/guard.py` | Mouse hook so touchpad moves don't reach other apps while reading |
| `glyph/recognize.py` | Swipes, circles and drawn shapes (template matching) |
| `glyph/sequence.py` | Matches the steps you did against your gestures |
| `glyph/actions.py` | Shortcuts, apps, websites, typing, window switcher |
| `glyph/engine.py`, `glyph/app.py` | Glue, tray icon, settings window (pywebview) |
| `glyph/overlay.py` | Reading layer, result card and floating mouse button |
| `glyph/ui/index.html` | The whole settings UI in one file |

Built with Python, pywebview (WebView2), pystray, Pillow and ctypes. Packaged with PyInstaller as a folder build without UPX, which antivirus tools flag far less often than one-file builds.

## Status

Early but usable. Tested on an ASUS laptop with a Precision Touchpad. Known gaps: not code-signed yet, touchpad behaviour can differ between laptop brands. Bug reports with your laptop model are very welcome.

## License

MIT, see [LICENSE](LICENSE).
