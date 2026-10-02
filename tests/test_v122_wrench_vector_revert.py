"""Tests for the v1.22 wrench revert: back to the hand-drawn vector wrench
(replaces the v1.14-v1.21 photo-based version, dropped before the first
public release because the source video's rights/provenance were unclear).
Replaces the deleted `test_v114_wrench_photos.py`; covers the same ground
the pre-v1.14 `test_wrench.py`/`test_v113_wrench_redesign.py` did, verified
fresh against the restored code rather than reconstructed from memory.

CAUTION: constructs the real (withdrawn) window; no real repair, dialogs,
or Windows state is touched; threading.Thread is stubbed for the start()
integration check so no real worker/subprocess launches."""
import math
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

# ============================================================
# Part 1 — pure rotation/projection math
# ============================================================
pts = sr._rotate_points([(10, 0)], 0, 50, 50, 1.0)
check(abs(pts[0] - 60) < 1e-9 and abs(pts[1] - 50) < 1e-9,
      "angle 0: point (10,0) lands at (cx+10, cy)")
pts90 = sr._rotate_points([(10, 0)], math.pi / 2, 50, 50, 1.0)
check(abs(pts90[0] - 50) < 1e-6 and abs(pts90[1] - 60) < 1e-6,
      "angle 90deg: point (10,0) rotates to (cx, cy+10)")
pts_scaled = sr._rotate_points([(10, 0)], 0, 0, 0, 2.0)
check(abs(pts_scaled[0] - 20) < 1e-9, "scale factor is applied")

proj0 = sr._project_points([(10, 4)], xscale=1.0, yscale=1.0, cx=50, cy=50)
check(abs(proj0[0] - 60) < 1e-9 and abs(proj0[1] - 54) < 1e-9,
      "project at full width (xscale=1): point unchanged relative to center")
proj_edge = sr._project_points([(10, 4)], xscale=0.0, yscale=1.0, cx=50, cy=50)
check(abs(proj_edge[0] - 50) < 1e-9 and abs(proj_edge[1] - 54) < 1e-9,
      "project at quarter-turn (xscale=0): x collapses onto the center line, y untouched")
proj_back = sr._project_points([(10, 4)], xscale=-1.0, yscale=1.0, cx=50, cy=50)
check(abs(proj_back[0] - 40) < 1e-9 and abs(proj_back[1] - 54) < 1e-9,
      "project past the turn (xscale=-1): x mirrors to the other side, y still untouched")

# ============================================================
# Part 2 — geometry: asymmetric head, compact gear ticks, narrower highlight
# ============================================================
xs = [p[0] for p in sr.WRENCH_HEAD]
check(len(sr.WRENCH_HEAD) >= 8, "WRENCH_HEAD has enough points for an asymmetric jaw silhouette")
check(max(xs) - min(xs) > 20, "head silhouette is meaningfully wider than a thin ring")
check(min(xs) < -8 and max(xs) > 11,
      "head extends asymmetrically on both sides of the handle (fixed jaw vs moving jaw)")
top_y = min(p[1] for p in sr.WRENCH_HEAD)
moving_jaw_pts = [p for p in sr.WRENCH_HEAD if p[0] > 8]
check(all(p[1] > top_y + 3 for p in moving_jaw_pts),
      "the moving-jaw side never reaches as high as the fixed jaw's peak")

check(len(sr.WRENCH_GEAR_TICKS) >= 3, "at least 3 gear ticks exist")
for (x0, y0), (x1, y1) in sr.WRENCH_GEAR_TICKS:
    check(y0 == y1, f"gear tick is horizontal ({(x0, y0)}-{(x1, y1)})")
    check(0 < (x1 - x0) < 10, f"gear tick is short, not a full-width ladder ({(x0, y0)}-{(x1, y1)})")

handle_xs = [p[0] for p in sr.WRENCH_HANDLE]
highlight_xs = [p[0] for p in sr.WRENCH_HANDLE_HIGHLIGHT]
check(max(highlight_xs) - min(highlight_xs) < max(handle_xs) - min(handle_xs),
      "the highlight strip is narrower than the handle it sits on")

# ============================================================
# Part 3 — widget-level drawing: shading, foreshortening, spin/stop lifecycle
# ============================================================
app = sr.RepairApp()
app.withdraw()
check(hasattr(app, "wrench_canvas"), "wrench_canvas widget exists")
check(app._wrench_job is None, "not spinning initially")

app._stop_breathing()   # so the idle wobble can't redraw over our test frames
app._draw_wrench(0, sr.ACCENT)
fills = [app.wrench_canvas.itemcget(i, "fill") for i in app.wrench_canvas.find_all()
         if app.wrench_canvas.type(i) in ("polygon", "line")]
check(sr.ACCENT in fills, "the base colour itself is used (handle/head)")
lighter = sr._lerp_color(sr.ACCENT, "#ffffff", 0.45)
darker = sr._lerp_color(sr.ACCENT, "#000000", 0.35)
check(lighter in fills, "the handle highlight uses the lighter tint")
check(darker in fills, "the gear ticks use the darker tint")
expected_min = 2 + 1 + len(sr.WRENCH_GEAR_TICKS) + 2   # handle+highlight+head+ticks+2 ring ovals
check(len(app.wrench_canvas.find_all()) == expected_min,
      f"canvas item count matches the shape's part count (expected {expected_min}, "
      f"got {len(app.wrench_canvas.find_all())})")

# spinning: angle actually advances
app._start_wrench_spin()
check(app._wrench_job is not None, "spinning sets a scheduled job")
angle_before = app._wrench_angle
app._spin_wrench()   # simulate one more tick manually
check(app._wrench_angle != angle_before, "angle advances each tick")
items_spinning = app.wrench_canvas.find_all()
check(len(items_spinning) >= 4, "spinning frame still draws shaft+head+ring")

# the shape must visibly narrow at the quarter-turn (edge-on) and be at full
# width at phase 0 and pi (front/back) — proves genuine foreshortening, not
# a flat 2D rotation. NOTE: a withdrawn (headless) window's canvas never
# reports a real winfo_width() (stays at Tk's default of 1) — _draw_wrench's
# ">1 else 150" fallback applies consistently across all three measurements
# below, which is all a ratio comparison needs.
def _bbox_width():
    xs_ = []
    for item in app.wrench_canvas.find_all():
        x0, _y0, x1, _y1 = app.wrench_canvas.bbox(item)
        xs_ += [x0, x1]
    return max(xs_) - min(xs_)

app._draw_wrench(0, sr.ACCENT)
width_front = _bbox_width()
app._draw_wrench(math.pi / 2, sr.ACCENT)
width_edge = _bbox_width()
app._draw_wrench(math.pi, sr.ACCENT)
width_back = _bbox_width()
check(width_edge < width_front * 0.35,
      "at the quarter-turn the wrench is much narrower (edge-on), not just rotated")
check(width_back > width_front * 0.8,
      "a half turn later it's back to roughly full width (front vs. mirrored back)")

# stop and confirm reset to angle 0 with the requested colour
app._stop_wrench_spin(sr.ACCENT)   # non-GOOD: draws directly, no pulse
check(app._wrench_job is None, "stopping cancels the scheduled job")
check(app._wrench_angle == 0, "stopping parks the wrench back at angle 0")

# stop must be idempotent
app._stop_wrench_spin(sr.ACCENT)
check(True, "stopping when already stopped does not raise")

# ============================================================
# Part 4 — breathing: starts at the neutral scale, no visible jump
# ============================================================
# _start_breathing() ticks once immediately (synchronously), which advances
# _breathe_phase past 0 before returning -- so what matters isn't the phase
# variable's value afterward, but that the FIRST tick actually drew at the
# neutral scale (wobble=1.0), i.e. no visible size jump versus a plain,
# unwobbled draw at the same phase.
app._stop_breathing()
app._draw_wrench(0, sr.MUTED)
baseline_width = _bbox_width()
app._start_breathing(sr.MUTED)   # ticks once synchronously as part of starting
first_tick_width = _bbox_width()
check(abs(baseline_width - first_tick_width) < 0.5,
      f"breathing's first tick draws at the neutral scale, no visible jump "
      f"(baseline={baseline_width:.2f}, first tick={first_tick_width:.2f})")
app._stop_breathing()

# ============================================================
# Part 5 — clean-finish colour pulse settles exactly on GOOD, then breathes
# ============================================================
app._start_wrench_spin()
app._stop_wrench_spin(sr.GOOD)
check(app._pulse_job is not None, "a clean stop starts the colour-pulse job, not breathing directly")
check(app._breathe_job is None, "breathing is not running while the pulse is in progress")
i = 1
while app._pulse_job is not None and i < 20:
    app.after_cancel(app._pulse_job)
    app._pulse_job = None
    app._pulse_wrench_color(sr.ACCENT, sr.GOOD, 8, sr.GOOD, i=i)
    i += 1
fills_after = {app.wrench_canvas.itemcget(i, "fill") for i in app.wrench_canvas.find_all()}
check(sr.GOOD in fills_after, f"pulse settles on the exact GOOD colour (canvas fills: {fills_after})")
check(app._breathe_job is not None, "breathing resumes once the pulse has settled")
app._stop_breathing()

# ============================================================
# Part 6 — start() kicks off the spin, without launching a real run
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
# Part 7 — the removed photo mechanism is truly gone, not just unreachable
# ============================================================
check(not hasattr(sr, "WRENCH_FRAMES_B64"), "WRENCH_FRAMES_B64 no longer exists")
check(not hasattr(sr, "_decode_wrench_frames"), "_decode_wrench_frames() no longer exists")
check(not hasattr(sr.RepairApp, "_set_wrench_frame"), "_set_wrench_frame no longer exists")
check(not hasattr(sr.RepairApp, "_on_wrench_canvas_configure"),
      "_on_wrench_canvas_configure no longer exists")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
