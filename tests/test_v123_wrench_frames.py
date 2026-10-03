"""Tests for the v1.23 wrench: pre-rendered 3D frames (original artwork, see the
comment above WRENCH_FRAMES_B64) replace the hand-drawn vector wrench.

CAUTION: constructs the real (withdrawn) window; no real repair, dialogs,
or Windows state is touched; threading.Thread is stubbed for the start()
integration check so no real worker/subprocess launches."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

# ============================================================
# Part 1 — the embedded frame data
# ============================================================
F = sr.WRENCH_FRAMES_B64
check(set(F) == {"spin", "sway_gold", "sway_steel", "sway_green", "pulse"},
      f"all five frame sets are present ({sorted(F)})")
check(len(F["spin"]) == 32, "one full turn is 32 frames")
for name in ("sway_gold", "sway_steel", "sway_green"):
    check(len(F[name]) == 5, f"{name} has 5 sway frames (-2..+2)")
check(len(F["pulse"]) == 6, "pulse has 6 crossfade frames")
check(all(isinstance(b, str) and len(b) > 500 for fs in F.values() for b in fs),
      "every frame is a non-trivial base64 string")

app = sr.RepairApp()
app.withdraw()
P = app._wrench_photos
check({k: len(v) for k, v in P.items()} == {k: len(v) for k, v in F.items()},
      "every embedded frame decoded into a PhotoImage")
sizes = {(im.width(), im.height()) for ims in P.values() for im in ims}
check(len(sizes) == 1, f"all frames share one size ({sizes})")
w, h = next(iter(sizes))
check(h >= 250 and w >= 60, f"frame size is sensible for the wrench box ({w}x{h})")

front = P["spin"][0]
check(front.transparency_get(0, 0), "frame corner is transparent (background was cut out)")
check(not front.transparency_get(w // 2, h // 2), "frame centre is solid (the wrench itself)")
opaque = sum(1 for y in range(0, h, 6) for x in range(0, w, 3) if not front.transparency_get(x, y))
check(opaque > 40, f"the cut-out has real body, not a sliver ({opaque} opaque samples)")

# ============================================================
# Part 2 — widget: one image item, idle sway in muted grey
# ============================================================
cv = app.wrench_canvas
check(len(cv.find_all()) == 1 and cv.type(cv.find_all()[0]) == "image",
      "the canvas holds exactly one image item")
check(app._wrench_job is None, "not spinning initially")
check(app._breathe_job is not None, "idle sway starts on construction")
check(app._breathe_set == "sway_steel", "idle sway uses the muted steel frames")

app._stop_breathing()
seen = []
app._breathe_step = 0
for _ in range(len(app._SWAY_ORDER)):
    idx = app._SWAY_ORDER[app._breathe_step % len(app._SWAY_ORDER)]
    app._set_wrench_image("sway_steel", idx)
    seen.append(cv.itemcget(app._wrench_image_id, "image"))
    app._breathe_step += 1
names = [str(im) for im in P["sway_steel"]]
check(set(seen) == set(names), "the sway cycle visits all five steel frames")
check(app._SWAY_ORDER[0] == 2 and seen[0] == names[2],
      "the sway starts on the centre (front) frame, so there is no jump")

app._on_wrench_canvas_configure(type("E", (), {"width": 150, "height": 340})())
x, y = cv.coords(app._wrench_image_id)
check((x, y) == (75, 170), f"the image recentres when the box is resized ({x}, {y})")

# ============================================================
# Part 3 — spinning
# ============================================================
app._start_breathing("sway_steel")
app._start_wrench_spin()
check(app._breathe_job is None, "starting the spin stops the idle sway")
check(app._wrench_job is not None, "spinning schedules a job")
shown0 = cv.itemcget(app._wrench_image_id, "image")
check(shown0 == str(P["spin"][0]), "the spin starts on the front-facing frame")
idx0 = app._wrench_frame_idx
app._spin_wrench()
check(app._wrench_frame_idx == (idx0 + 1) % 32, "each tick advances one frame")
shown1 = cv.itemcget(app._wrench_image_id, "image")
check(shown1 == str(P["spin"][1]) and shown1 != shown0, "the picture changes as it turns")
for _ in range(40):
    app._spin_wrench()
check(0 <= app._wrench_frame_idx < 32, "the frame index wraps around after a full turn")

# stop with issues found (amber): parks on the gold front frame and sways in gold
app._stop_wrench_spin(sr.ACCENT)
check(app._wrench_job is None, "stopping cancels the spin job")
check(app._wrench_frame_idx == 0, "stopping parks on the front frame")
check(app._breathe_job is not None and app._breathe_set == "sway_gold",
      "a non-clean stop resumes the sway in gold")
app._stop_wrench_spin(sr.ACCENT)
check(True, "stopping when already stopped does not raise")

# stop with the muted colour: back to the idle grey
app._start_wrench_spin()
app._stop_wrench_spin(sr.MUTED)
check(app._breathe_set == "sway_steel", "a muted stop goes back to the grey wrench")

# ============================================================
# Part 4 — clean finish: gold -> green crossfade, then green sway
# ============================================================
app._start_wrench_spin()
app._stop_wrench_spin(sr.GOOD)
check(app._pulse_job is not None, "a clean stop starts the crossfade job")
check(app._breathe_job is None, "no sway while the crossfade runs")
check(cv.itemcget(app._wrench_image_id, "image") == str(P["pulse"][0]),
      "the crossfade starts at once with its first, almost-gold frame")
steps = []
i = 0
while app._pulse_job is not None and i < 20:
    app.after_cancel(app._pulse_job)
    app._pulse_job = None
    app._pulse_wrench(i)
    steps.append(cv.itemcget(app._wrench_image_id, "image"))
    i += 1
check(steps[0] == str(P["pulse"][0]), "the crossfade shows its first intermediate frame")
check(steps[-1] == str(P["sway_green"][2]), "the crossfade settles on the green wrench")
check(app._breathe_job is not None and app._breathe_set == "sway_green",
      "the sway resumes in green once the crossfade is done")
app._stop_breathing()

# starting a new run in the middle of a crossfade cancels it
app._stop_wrench_spin(sr.GOOD)
app._start_wrench_spin()
check(app._pulse_job is None and app._wrench_job is not None,
      "starting a spin during the crossfade cancels it")
app._stop_wrench_spin(sr.ACCENT)
app._stop_breathing()

# ============================================================
# Part 5 — start() kicks off the spin, without launching a real run
# ============================================================
class FakeThread:
    def __init__(self, target=None, args=(), daemon=None): pass
    def start(self): pass
real_thread = sr.threading.Thread
sr.threading.Thread = FakeThread
try:
    app.step_vars[0].set(True)
    app.start()
    check(app._wrench_job is not None, "start() begins the wrench spin")
finally:
    sr.threading.Thread = real_thread
app.destroy()

# ============================================================
# Part 6 — the old vector drawing is really gone
# ============================================================
for sym in ("WRENCH_HANDLE", "WRENCH_HEAD", "WRENCH_GEAR_TICKS", "_rotate_points", "_project_points"):
    check(not hasattr(sr, sym), f"{sym} no longer exists")
check(not hasattr(sr.RepairApp, "_draw_wrench"), "_draw_wrench no longer exists")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
