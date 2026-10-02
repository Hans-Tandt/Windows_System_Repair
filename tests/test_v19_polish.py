"""Tests for v1.9 visual/animation polish:
  - dynamic header status text (running step + live %, final result headline)
  - wrench idle "breathing" loop and the amber->green finish pulse
CAUTION: constructs the real (withdrawn) window; no real repair, dialogs,
or Windows state is touched."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

# ---- _lerp_color -----------------------------------------------------
check(sr._lerp_color("#f0a020", "#3ecf7a", 0.0) == "#f0a020", "lerp at t=0 is the start colour")
check(sr._lerp_color("#f0a020", "#3ecf7a", 1.0) == "#3ecf7a", "lerp at t=1 is the end colour")
mid = sr._lerp_color("#000000", "#ffffff", 0.5)
check(mid == "#7f7f7f" or mid == "#808080", f"lerp at t=0.5 is roughly midway (got {mid})")

app = sr.RepairApp()
app.withdraw()

# ---- dynamic header status: running step + live percentage -----------
app.current_step = 1
app.selected_count = 4
app._current_step_disp = "System file check"
text0 = app._step_status_text(0)
check("2/4" in text0 and "System file check" in text0 and "0%" in text0,
      f"status text at 0% ({text0!r})")
text_mid = app._step_status_text(57)
check("57%" in text_mid, f"status text updates with percentage ({text_mid!r})")

# ---- idle breathing: starts on construction, stoppable/restartable ----
check(app._breathe_job is not None, "idle breathing starts automatically on construction")
app._start_wrench_spin()
check(app._breathe_job is None, "starting the spin stops idle breathing")
app._stop_wrench_spin(sr.ACCENT)   # non-clean finish: no pulse, breathing resumes directly
check(app._breathe_job is not None, "breathing resumes after a non-clean stop")
check(app._wrench_angle == 0, "wrench parks at angle 0")

# ---- clean-finish colour pulse: amber -> green, then breathing resumes ---
app._start_wrench_spin()
app._stop_wrench_spin(sr.GOOD)
check(app._pulse_job is not None, "a clean stop starts the colour-pulse job, not breathing directly")
check(app._breathe_job is None, "breathing is not running while the pulse is in progress")
# drive the pulse to completion synchronously (avoid depending on real timing):
# cancel each scheduled tick and re-invoke it immediately with the next step.
i = 1
while app._pulse_job is not None and i < 20:
    app.after_cancel(app._pulse_job)
    app._pulse_job = None
    app._pulse_wrench_color(sr.ACCENT, sr.GOOD, 8, sr.GOOD, i=i)
    i += 1
fills = {app.wrench_canvas.itemcget(i, "fill") for i in app.wrench_canvas.find_all()}
check(sr.GOOD in fills, f"pulse settles on the GOOD colour (canvas fills: {fills})")
check(app._breathe_job is not None, "breathing resumes once the pulse has settled")

app.destroy()
print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
