"""Phase 0 check. Prints live touchpad contacts and saves each touch (finger down to all fingers up) as JSON.

  python tools/record.py                 live view only
  python tools/record.py circle_cw       also saves every touch into samples/circle_cw/
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from glyph.touch import TouchReader, list_touchpads  # noqa: E402

name = sys.argv[1] if len(sys.argv) > 1 else None
out = Path(__file__).resolve().parents[1] / "samples" / name if name else None
if out:
    out.mkdir(parents=True, exist_ok=True)

session = []


def on_frame(f):
    global session
    if f.contacts:
        session.append({"t": f.t, "c": [[c.id, round(c.x, 4), round(c.y, 4)] for c in f.contacts]})
        pts = "  ".join(f"#{c.id}({c.x:.2f},{c.y:.2f})" for c in f.contacts)
        print(f"\r{len(f.contacts)} finger(s): {pts:<70}", end="", flush=True)
        return
    if not session:
        return
    dur = session[-1]["t"] - session[0]["t"]
    fingers = max(len(s["c"]) for s in session)
    print(f"\n-- touch ended: {fingers} finger(s), {dur:.2f}s, {len(session)} frames")
    if out:
        t0 = session[0]["t"]
        for s in session:
            s["t"] = round(s["t"] - t0, 4)
        i = len(list(out.glob("*.json")))
        (out / f"{i:03}.json").write_text(json.dumps({"aspect": f.aspect, "frames": session}))
        print(f"   saved {name}/{i:03}.json")
    session = []


if not list_touchpads():
    sys.exit("No Precision Touchpad found.")
reader = TouchReader(on_frame).start()
print("Touch the touchpad. Ctrl+C to stop." + (f" Saving to samples/{name}/" if out else ""))
try:
    while True:
        time.sleep(0.2)
except KeyboardInterrupt:
    reader.stop()
