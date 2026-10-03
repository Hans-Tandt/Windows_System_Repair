"""Tests for the v1.24 Stop button.

Real but harmless child processes (a Python one-liner that sleeps) are used to
prove a running command is really killed; the Defender scanner kill is only
checked by recording the command, never executed (killing an image by name in a
test would be dangerous).
CAUTION: constructs the real (withdrawn) window; messagebox/save_report are
stubbed so no dialog pops and no report file is written."""
import os
import queue
import subprocess
import sys
import threading
import time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

PY = sys.executable
# the runner reads 64-byte chunks, so the first line is exactly 64 bytes (62 chars + CR LF)
SLEEP60 = [PY, "-u", "-c", "import time\nprint('hello' + 'x' * 57, flush=True)\ntime.sleep(60)"]
QUICK = [PY, "-c", "print('quick')"]

def wait_for(cond, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False

# ============================================================
# Part 1 — RunControl
# ============================================================
child = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"],
                         creationflags=subprocess.CREATE_NO_WINDOW)
ctl = sr.RunControl()
check(not ctl.stop_requested and not ctl.killed, "a fresh RunControl has nothing requested")
ctl.attach_process(child)
ctl.request_stop()
check(wait_for(lambda: child.poll() is not None), "request_stop kills the attached command")
check(ctl.stop_requested and ctl.killed, "stop_requested and killed are both set")

# stop pressed before the command was attached: it is killed the moment it appears
ctl2 = sr.RunControl()
ctl2.request_stop()
check(ctl2.stop_requested and not ctl2.killed, "stopping with nothing running kills nothing")
child2 = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"],
                          creationflags=subprocess.CREATE_NO_WINDOW)
ctl2.attach_process(child2)
check(wait_for(lambda: child2.poll() is not None), "a command attached after Stop is killed at once")

# the Defender scanner is killed by image name (command only recorded, never run)
ctl3 = sr.RunControl()
recorded = []
ctl3._kill = recorded.append
ctl3.set_kill_image("MpCmdRun.exe")
ctl3.request_stop()
check(recorded == [["taskkill", "/IM", "MpCmdRun.exe", "/F"]],
      f"a step with a stop image is cancelled by killing that image only ({recorded})")
ctl4 = sr.RunControl()
recorded4 = []
ctl4._kill = recorded4.append
ctl4.request_stop()
check(recorded4 == [], "a step without a stop image is never killed")

# ============================================================
# Part 2 — run_command_stream can be cancelled
# ============================================================
ctl = sr.RunControl()
lines, result = [], {}
t = threading.Thread(target=lambda: result.update(r=sr.run_command_stream(SLEEP60, lines.append, ctl)),
                     daemon=True)
t.start()
check(wait_for(lambda: any(l.startswith("hello") for l in lines)),
      "the command's output is streamed while it runs")
t0 = time.time()
ctl.request_stop()
t.join(20)
check(not t.is_alive() and time.time() - t0 < 15, "the streaming call returns promptly after Stop")
out, rc = result["r"]
check(out.startswith("hello") and rc != 0, f"it returns what was printed so far and a non-zero code (rc={rc})")
check(ctl.killed, "the control records that a command was cancelled")

# without a control nothing changes
out, rc = sr.run_command_stream(QUICK, lambda l: None)
check(out == "quick" and rc == 0, "run_command_stream still works without a control")

# ============================================================
# Part 3 — the worker
# ============================================================
def run_worker(steps, ctl, stop_after=None, timeout=40):
    q = queue.Queue()
    th = threading.Thread(target=sr.worker, args=(q, steps, ctl), daemon=True)
    t0 = time.time()
    th.start()
    if stop_after is not None:
        threading.Timer(stop_after, ctl.request_stop).start()
    th.join(timeout)
    msgs = []
    while not q.empty():
        msgs.append(q.get())
    return msgs, time.time() - t0, th.is_alive()

def finished(msgs):
    return [m for m in msgs if m[0] == "finished"][0]

def started_steps(msgs):
    return [m[1] for m in msgs if m[0] == "step"]

# (a) a normal run is untouched
steps = [{"id": "x1", "name": "One", "cmd": QUICK}, {"id": "x2", "name": "Two", "cmd": QUICK}]
msgs, _, alive = run_worker(steps, sr.RunControl())
f = finished(msgs)
check(not alive and len(f) == 4 and f[3] is False, "a normal run reports stopped=False")
check(started_steps(msgs) == [0, 1], "a normal run starts every step")
check("STOPPED" not in f[1], "a normal run's summary never mentions a stop")

# (b) Stop pressed while a settings-type step runs: it finishes, the rest is skipped
ctl = sr.RunControl()
def settings_step(log, progress):
    ctl.request_stop()            # the user presses Stop while this step is running
    return "applied", 0
steps = [{"id": "x1", "name": "Settings step", "func": settings_step},
         {"id": "x2", "name": "Never runs", "cmd": QUICK}]
msgs, _, alive = run_worker(steps, ctl)
f = finished(msgs)
check(not alive and f[3] is True, "stopping between steps reports stopped=True")
check(started_steps(msgs) == [0], "the step after the Stop request is never started")
check("1 of 2 step(s) completed" in f[1], "the step that was running finished and is counted")
check("Cancelled while running" not in f[1], "a step that was allowed to finish is not reported as cancelled")
check("100% CLEAN" not in f[1] and "RUN STOPPED BY USER" in f[1],
      "a stopped run never claims to be clean")

# (c) Stop pressed during a long command: it is killed, later steps skipped
ctl = sr.RunControl()
steps = [{"id": "x1", "name": "Long command", "cmd": SLEEP60},
         {"id": "x2", "name": "Never runs", "cmd": QUICK}]
msgs, took, alive = run_worker(steps, ctl, stop_after=1.5)
f = finished(msgs)
check(not alive and took < 20, f"the run ends soon after Stop instead of waiting 60 s ({took:.1f}s)")
check(f[3] is True and "Cancelled while running: Long command" in f[1],
      "the cancelled command is named in the summary")
check("0 of 2 step(s) completed" in f[1], "a cancelled command is not counted as completed")
check(started_steps(msgs) == [0], "no later step starts")
check(any(m[0] == "log" and "Cancelled by you" in m[1] for m in msgs), "the log says it was cancelled")

# (d) Stop pressed during the very last step: that step finishes, nothing was skipped
ctl = sr.RunControl()
def last_step(log, progress):
    ctl.request_stop()
    return "applied", 0
msgs, _, alive = run_worker([{"id": "x1", "name": "Only", "func": last_step}], ctl)
f = finished(msgs)
check(f[3] is False and "STOPPED" not in f[1], "Stop during the last step changes nothing: the run was complete")

# (e) Stop requested before anything starts
ctl = sr.RunControl()
ctl.request_stop()
msgs, _, alive = run_worker([{"id": "x1", "name": "A", "cmd": QUICK}], ctl)
f = finished(msgs)
check(f[3] is True and started_steps(msgs) == [], "a Stop before the first step starts nothing")
check("0 of 1 step(s) completed" in f[1], "and says so")

# (f) only the Defender step names a scanner to kill
withimg = [s["id"] for s in sr.STEPS if s.get("stop_image")]
check(withimg == ["defender"], f"only the Defender scan can be killed by image ({withimg})")
for sid in ("wureset", "search", "tempfiles", "emptydirs", "startup_watch", "diag"):
    step = [s for s in sr.STEPS if s["id"] == sid][0]
    check("func" in step and not step.get("stop_image"),
          f"{sid}: a settings/cleanup step that is never cut off half-way")

# ============================================================
# Part 4 — build_summary
# ============================================================
text, reboot = sr.build_summary([], stopped=True, cancelled="DISM", total=3)
check("RUN STOPPED BY USER — 0 of 3 step(s) completed." in text and "Cancelled while running: DISM." in text,
      "build_summary lists the stop and the cancelled step")
check("100% CLEAN" not in text, "build_summary(stopped=True) is never 100% clean")
plain, _ = sr.build_summary([])
check("STOPPED" not in plain, "build_summary without a stop is unchanged")

# ============================================================
# Part 5 — the window
# ============================================================
import tkinter.messagebox as mb
asked = []
answer = [False]
sr.messagebox.askyesno = lambda *a, **k: (asked.append(a), answer[0])[1]
shown = []
sr.messagebox.showwarning = lambda *a, **k: shown.append(a)
sr.messagebox.showinfo = lambda *a, **k: shown.append(a)
sr.save_report = lambda *a, **k: None          # never write a report file from a test

app = sr.RepairApp()
app.withdraw()
check(str(app.stop_btn["state"]) == "disabled", "the Stop button starts disabled")
check("Stop" in app.stop_btn["text"], "it is labelled Stop")

class FakeThread:
    def __init__(self, target=None, args=(), daemon=None): self.args = args
    def start(self): pass
real_thread = sr.threading.Thread
sr.threading.Thread = FakeThread
try:
    app.step_vars[0].set(True)
    app.start()
finally:
    sr.threading.Thread = real_thread
check(str(app.stop_btn["state"]) == "normal", "Start enables the Stop button")
check(isinstance(app._control, sr.RunControl) and not app._stop_requested,
      "Start creates a fresh RunControl")

answer[0] = False
app._on_stop()
check(len(asked) == 1 and not app._control.stop_requested, "answering No in the confirm box changes nothing")
check(str(app.stop_btn["state"]) == "normal", "the button stays usable after No")

answer[0] = True
app._on_stop()
check(app._control.stop_requested and app._stop_requested, "answering Yes asks the worker to stop")
check(str(app.stop_btn["state"]) == "disabled" and app.stop_btn["text"] == sr.tr("btn_stopping", "en"),
      "the button shows 'Stopping…' and cannot be pressed twice")
check(app.step_label["text"] == sr.tr("status_stopping", "en"), "the status line says it is stopping")
n = len(asked)
app._on_stop()
check(len(asked) == n, "pressing Stop again does not ask again")

# the worker reports a stopped run
summary, _ = sr.build_summary([], stopped=True, cancelled="DISM", total=3)
app.q.put(("finished", summary, False, True))
app.poll()
check(not app.running, "the run is over")
check(str(app.stop_btn["state"]) == "disabled" and app.stop_btn["text"] == sr.tr("btn_stop", "en"),
      "the Stop button goes back to idle")
check(app.step_label["text"] == sr.tr("result_stopped", "en"), "the header says the repair was stopped")
check(app.pct_label["text"] != "100 %", "a stopped run does not show 100 %")
check(app._breathe_set == "sway_gold", "the wrench parks in gold, not green")
check(shown and sr.tr("result_stopped", "en") in shown[-1][1], "the final dialog says the repair was stopped")

# a stopped run can be started again, with a fresh control
sr.threading.Thread = FakeThread
try:
    app.start()
finally:
    sr.threading.Thread = real_thread
check(str(app.stop_btn["state"]) == "normal" and not app._stop_requested and not app._control.stop_requested,
      "Run again starts clean: Stop is available again")
app._stop_wrench_spin(sr.ACCENT)
app._stop_breathing()

# pressing Stop when nothing runs does nothing
app.running = False
n = len(asked)
app._on_stop()
check(len(asked) == n, "Stop does nothing when no run is active")

# ---- languages -------------------------------------------------------
for key in ("btn_stop", "btn_stopping", "stop_confirm", "status_stopping", "result_stopped"):
    en = sr.tr(key, "en")
    for lang in ("nl", "fr", "de"):
        v = sr.tr(key, lang)
        check(v and v != key and v != en, f"{key} is translated in {lang}")
app.lang = "nl"
app.retranslate()
check(app.stop_btn["text"] == sr.tr("btn_stop", "nl"), "the Stop button follows a language switch")
for lang, word in (("en", "Stop"), ("nl", "Stoppen"), ("fr", "Arrêter"), ("de", "Stoppen")):
    check(word in sr.tr("info_body", lang), f"the Info panel mentions Stop in {lang}")

app.destroy()
print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
