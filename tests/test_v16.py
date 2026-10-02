"""Tests for the v1.6 fixes:
  1. needs_reboot is decoupled from all_clean — only WU Reset triggers it.
  2. _prewarm_search() warms up the search box after killing SearchHost.
CAUTION: this test monkeypatches sr._run_quiet, sr._prewarm_search,
sr.messagebox.*, and sr.subprocess.Popen so it NEVER kills real Windows
processes, never pops a real dialog, and never actually reboots this PC."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

def s(sid, output, rc=0):
    return {"id": sid, "step": sid, "output": output, "rc": rc}

# ============================================================
# Part 1 — build_summary needs_reboot matrix
# ============================================================

# a) clean run, no wureset at all -> no reboot needed
text, reboot = sr.build_summary([s("flushdns", "ok")])
check(reboot is False, "no wureset step -> needs_reboot False")
check("100% CLEAN" in text, "clean run -> 100% CLEAN text")

# b) issues found elsewhere (SFC fixed corruption) but NO wureset -> still no reboot
text, reboot = sr.build_summary([
    s("sfc", "found corrupt files and successfully repaired")])
check(reboot is False, "SFC repair alone -> needs_reboot False (per Microsoft: not mandatory)")
check("no reboot is needed" in text, "result line says no reboot needed")

# c) CHKDSK found errors, no wureset -> still no reboot from us
text, reboot = sr.build_summary([s("chkdsk", "errors were found")])
check(reboot is False, "CHKDSK errors alone -> needs_reboot False")

# d) WU reset succeeded (standard) -> needs_reboot True
text, reboot = sr.build_summary([
    s("wureset", "WU reset (standard): 2 folder(s) renamed, 0 could not be renamed.")])
check(reboot is True, "WU reset success -> needs_reboot True")
check("a reboot is recommended" in text, "result line recommends reboot")

# e) WU reset skipped (pending servicing reboot) -> needs_reboot True
text, reboot = sr.build_summary([s("wureset", "SKIPPED_PENDING")])
check(reboot is True, "WU reset skipped-pending -> needs_reboot True (one is already pending)")

# f) WU reset FAILED (rc != 0, not skipped) -> nothing succeeded, no reboot to recommend
text, reboot = sr.build_summary([s("wureset", "some error", rc=1)])
check(reboot is False, "WU reset failure -> needs_reboot False (nothing was applied)")

# g) mixed: wureset success + other clean steps -> True overall
text, reboot = sr.build_summary([
    s("flushdns", "ok"),
    s("wureset", "WU reset (AGGRESSIVE): 3 folder(s) renamed, 0 could not be renamed.")])
check(reboot is True, "wureset True propagates even mixed with clean steps")

# ============================================================
# Part 2 — _prewarm_search (direct unit test, no real key events)
# ============================================================

calls = []
def fake_keybd(vk, sc, flags, extra):
    calls.append((vk, flags))
def fake_sleep(sec):
    calls.append(("sleep", sec))

logs = []
sr._prewarm_search(logs.append, sleep_fn=fake_sleep, keybd_event=fake_keybd)
check(len(calls) == 7, "keybd_event x6 + one sleep() call")
check(("sleep", 3) in calls, "sleeps ~3s between opening and closing search")
down_codes = [vk for vk, fl in calls if isinstance(vk, int) and fl == 0]
up_codes = [vk for vk, fl in calls if isinstance(vk, int) and fl == 2]
check(0x5B in down_codes and 0x5B in up_codes, "presses and releases the Windows key")
check(0x53 in down_codes and 0x53 in up_codes, "presses and releases the S key (Win+S)")
check(0x1B in down_codes and 0x1B in up_codes, "presses and releases Escape afterward")
check(any("pre-warmed" in l for l in logs), "logs a pre-warm confirmation")

# failure path must never raise, and must log a graceful fallback
def broken_keybd(*a):
    raise OSError("simulated failure")
logs2 = []
sr._prewarm_search(logs2.append, sleep_fn=fake_sleep, keybd_event=broken_keybd)
check(any("Not a problem" in l or "not a problem" in l.lower() for l in logs2),
      "prewarm failure is caught and logged gracefully, never raises")

# ============================================================
# Part 3 — fix_search wires in the kill + prewarm steps when restart=True
# (taskkill and prewarm are monkeypatched so nothing real happens)
# ============================================================
import winreg

SCRATCH = r"Software\SystemRepairTest\SearchFixV16"
TEST_KEYS = [("HKCU", SCRATCH + r"\Explorer", "DisableSearchBoxSuggestions", 1, "x")]

def cleanup():
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, SCRATCH + r"\Explorer")
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, SCRATCH)
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\SystemRepairTest")
    except OSError:
        pass

cleanup()

quiet_calls = []
def fake_run_quiet(cmd, timeout=180):
    quiet_calls.append(cmd)
    return 0, ""
prewarm_calls = []
def fake_prewarm(log):
    prewarm_calls.append(True)
    log("STUBBED_PREWARM")

real_run_quiet, real_prewarm = sr._run_quiet, sr._prewarm_search
sr._run_quiet = fake_run_quiet
sr._prewarm_search = fake_prewarm
sleep_calls = []
fake_sleep = lambda secs: sleep_calls.append(secs)   # skip the real 2s wait in tests
try:
    logs3, pcts3 = [], []
    out, rc = sr.fix_search(logs3.append, pcts3.append, keys=TEST_KEYS, restart=True,
                            sleep_fn=fake_sleep)
    check(rc == 0, "fix_search with restart=True still returns rc 0")
    # v1.20: restart=True must also restart the Windows Search SERVICE, not
    # just the SearchHost/SearchApp UI processes — see the v1.20 session-
    # notes entry for why a UI-only restart wasn't enough in practice.
    check(any(cmd[:3] == ["net", "stop", "wsearch"] for cmd in quiet_calls),
          "stops the Windows Search (wsearch) service via the (stubbed) net-stop path")
    check(any(cmd[:3] == ["net", "start", "wsearch"] for cmd in quiet_calls),
          "starts the Windows Search (wsearch) service back up via the (stubbed) net-start path")
    check(2 in sleep_calls, "waits ~2s after restarting the service before touching the UI")
    check(any(cmd[:2] == ["taskkill", "/f"] and "SearchHost.exe" in cmd for cmd in quiet_calls),
          "kills SearchHost.exe via the (stubbed) taskkill path")
    check(any("SearchApp.exe" in cmd for cmd in quiet_calls),
          "kills SearchApp.exe via the (stubbed) taskkill path")
    check(len(prewarm_calls) == 1, "prewarm is invoked exactly once when restart=True")
    check(pcts3 and pcts3[-1] == 100, "progress still reaches 100 with restart=True")
    check(any("STUBBED_PREWARM" in l for l in logs3), "prewarm's log line reaches the caller")

    # restart=True, prewarm=False -> service restart + kill still happen, prewarm does not
    quiet_calls.clear(); prewarm_calls.clear()
    out2, rc2 = sr.fix_search(lambda l: None, lambda p: None, keys=TEST_KEYS,
                              restart=True, prewarm=False, sleep_fn=fake_sleep)
    check(rc2 == 0, "restart=True, prewarm=False still succeeds")
    taskkill_calls = [c for c in quiet_calls if c[:2] == ["taskkill", "/f"]]
    check(len(taskkill_calls) == 2, "still kills both processes")
    check(any(c[:3] == ["net", "stop", "wsearch"] for c in quiet_calls),
          "still restarts the wsearch service even with prewarm=False")
    check(len(prewarm_calls) == 0, "prewarm skipped when prewarm=False")
finally:
    sr._run_quiet = real_run_quiet
    sr._prewarm_search = real_prewarm
    cleanup()

# ============================================================
# Part 4 — ask_reboot dialog routing (messagebox + subprocess mocked;
# NEVER opens a real dialog or issues a real shutdown command)
# ============================================================

dialog_calls = []
def fake_askyesno(title, msg, **kw):
    dialog_calls.append(("askyesno", title, msg))
    return False   # simulate the user declining to reboot now
def fake_showinfo(title, msg, **kw):
    dialog_calls.append(("showinfo", title, msg))
def fake_showwarning(title, msg, **kw):
    dialog_calls.append(("showwarning", title, msg))

popen_calls = []
def fake_popen(cmd, **kw):
    popen_calls.append(cmd)
    class _FakeProc:
        pass
    return _FakeProc()

real_askyesno = sr.messagebox.askyesno
real_showinfo = sr.messagebox.showinfo
real_showwarning = sr.messagebox.showwarning
real_popen = sr.subprocess.Popen
sr.messagebox.askyesno = fake_askyesno
sr.messagebox.showinfo = fake_showinfo
sr.messagebox.showwarning = fake_showwarning
sr.subprocess.Popen = fake_popen

try:
    app = sr.RepairApp()
    app.withdraw()

    # Case A: needs_reboot True -> must ask Yes/No, and declining re-enables the UI
    dialog_calls.clear()
    app.ask_reboot("SUMMARY...\nRESULT: issues were found and/or repaired — a reboot is recommended.",
                   True, r"C:\report.txt")
    check(dialog_calls and dialog_calls[0][0] == "askyesno",
          "needs_reboot=True -> asks a real Yes/No reboot question")
    check(app.start_btn["text"] == sr.tr("btn_again", "en"),
          "declining reboot re-enables 'Run again'")
    check(str(app.step_checks[0]["state"]) == "normal",
          "declining reboot re-enables the step checkboxes")
    # a report path was given -> Open Report/Copy Summary appear next to Quit
    # (v1.19 — no popup dialog anymore, see test_v119_report_buttons.py).
    # winfo_ismapped() is always False in a withdrawn window, so check the
    # pack-manager assignment instead.
    check(app.open_report_btn.winfo_manager() == "pack" and
          app.copy_summary_btn.winfo_manager() == "pack",
          "Open Report/Copy Summary appear next to Quit when declining reboot with a report path")

    # Case B: needs_reboot False, clean run -> plain info dialog, NO reboot question
    dialog_calls.clear()
    app.ask_reboot("SUMMARY...\nRESULT: the system is 100% CLEAN — no errors.",
                   False, None)
    check(dialog_calls and dialog_calls[0][0] == "showinfo",
          "needs_reboot=False + clean -> plain info dialog, not a Yes/No question")
    check(not any(c[0] == "askyesno" for c in dialog_calls),
          "no reboot question is ever shown when needs_reboot is False")

    # Case C: needs_reboot False, issues found (e.g. CHKDSK errors alone) -> warning, still no question
    dialog_calls.clear()
    app.ask_reboot("SUMMARY...\nRESULT: issues were found and/or repaired — no reboot is needed.",
                   False, None)
    check(dialog_calls and dialog_calls[0][0] == "showwarning",
          "needs_reboot=False + issues found -> warning dialog, not a Yes/No question")

    # Case D: needs_reboot True and user says YES -> triggers the real reboot command
    # (subprocess.Popen is faked, so nothing actually reboots this PC)
    def fake_askyesno_yes(*a, **k):
        return True
    sr.messagebox.askyesno = fake_askyesno_yes
    popen_calls.clear()
    app.ask_reboot("...RESULT: issues were found and/or repaired — a reboot is recommended.",
                   True, None)
    check(popen_calls and popen_calls[0][0] == "shutdown",
          "accepting the reboot prompt calls the shutdown command (mocked)")
    try:
        destroyed = app.winfo_exists() == 0
    except sr.tk.TclError:
        destroyed = True   # a fully destroyed root raises instead of returning 0
    check(destroyed, "app window is destroyed after accepting the reboot")
finally:
    sr.messagebox.askyesno = real_askyesno
    sr.messagebox.showinfo = real_showinfo
    sr.messagebox.showwarning = real_showwarning
    sr.subprocess.Popen = real_popen

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
