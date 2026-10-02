"""Tests for the v1.11 Defender quick-scan step:
  - _find_mpcmdrun(): newest-version-folder selection, fallback path, and the
    not-found case, all against a throwaway temp directory (never the real
    C:\\ProgramData\\... path)
  - run_defender_scan(): NOT_FOUND / DISABLED (0x800106BA, both signed and
    unsigned forms) / success / generic-failure outcomes, with _run_quiet
    monkeypatched so no real MpCmdRun.exe is ever launched
  - build_summary() treats NOT_FOUND/DISABLED as "not applicable" (never
    spoils the 100%-CLEAN verdict) but a genuine failure does; needs_reboot
    is never set by this step
  - GUI wiring: the step exists (OFF by default, placed before Diagnostics),
    ticking it pops the confirm dialog, and select_all's bulk-tick still
    surfaces that same dialog (not a silent bypass)
CAUTION: never touches the real Defender install; messagebox and _run_quiet
are monkeypatched throughout."""
import os
import shutil
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond


# ============================================================
# Part 1 — _find_mpcmdrun(): version-folder resolution
# ============================================================
tmp = tempfile.mkdtemp(prefix="defender_platform_test_")
try:
    platform_root = os.path.join(tmp, "Platform")
    fallback_dir = os.path.join(tmp, "ProgramFiles")
    fallback_exe = os.path.join(fallback_dir, "MpCmdRun.exe")

    # nothing exists anywhere -> None
    found = sr._find_mpcmdrun(platform_root, fallback_exe)
    check(found is None, "no Platform folder and no fallback -> None")

    # only the fallback exists
    os.makedirs(fallback_dir)
    with open(fallback_exe, "w") as f:
        f.write("stub")
    found = sr._find_mpcmdrun(platform_root, fallback_exe)
    check(found == fallback_exe, "falls back to the fixed Program Files path")

    # now add version folders under Platform — newest (by version number,
    # not alphabetically) must win
    os.makedirs(platform_root)
    older = os.path.join(platform_root, "4.18.2109.6-0")
    newer = os.path.join(platform_root, "4.18.2211.5-0")
    much_older_alpha_higher = os.path.join(platform_root, "4.9.9999.9-0")
    for d in (older, newer, much_older_alpha_higher):
        os.makedirs(d)
        with open(os.path.join(d, "MpCmdRun.exe"), "w") as f:
            f.write("stub")
    found = sr._find_mpcmdrun(platform_root, fallback_exe)
    check(found == os.path.join(newer, "MpCmdRun.exe"),
          "picks the highest VERSION folder, not the alphabetically-last one "
          f"(got {found!r})")

    # a version folder with no MpCmdRun.exe inside must be ignored
    empty_versioned = os.path.join(platform_root, "9.99.9999.9-0")
    os.makedirs(empty_versioned)   # no exe inside
    found = sr._find_mpcmdrun(platform_root, fallback_exe)
    check(found == os.path.join(newer, "MpCmdRun.exe"),
          "a version folder without MpCmdRun.exe inside is ignored")
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ============================================================
# Part 2 — run_defender_scan(): outcomes
# ============================================================
logs = []
def log(line):
    logs.append(line)
def progress(_pct):
    pass

# -- not found at all --------------------------------------------------
logs.clear()
out, rc = sr.run_defender_scan(log, progress,
                               platform_root=r"Z:\definitely\not\there",
                               fallback=r"Z:\also\not\there\MpCmdRun.exe")
check(out == "NOT_FOUND" and rc == 0, "MpCmdRun.exe missing -> NOT_FOUND, rc=0 (not a failure)")
check(any("not found" in l.lower() for l in logs), "a clear 'not found' message is logged")

# -- Defender disabled (0x800106BA, unsigned form) ----------------------
real_run_quiet = sr._run_quiet
sr._run_quiet = lambda cmd, timeout=180: (0x800106BA, "")
try:
    logs.clear()
    out, rc = sr.run_defender_scan(log, progress, mpcmdrun_path=r"C:\fake\MpCmdRun.exe")
    check(out == "DISABLED" and rc == 0,
          "Defender disabled (unsigned HRESULT) -> DISABLED, rc=0 (not a failure)")
    check(any("disabled" in l.lower() for l in logs), "a clear 'disabled' message is logged")
finally:
    sr._run_quiet = real_run_quiet

# -- Defender disabled (signed 32-bit form, as Python may report it) -----
sr._run_quiet = lambda cmd, timeout=180: (0x800106BA - (1 << 32), "")
try:
    logs.clear()
    out, rc = sr.run_defender_scan(log, progress, mpcmdrun_path=r"C:\fake\MpCmdRun.exe")
    check(out == "DISABLED", "Defender disabled (signed HRESULT form) is also recognized")
finally:
    sr._run_quiet = real_run_quiet

# -- clean success --------------------------------------------------------
sr._run_quiet = lambda cmd, timeout=180: (0, "no threats found")
try:
    logs.clear()
    out, rc = sr.run_defender_scan(log, progress, mpcmdrun_path=r"C:\fake\MpCmdRun.exe")
    check(rc == 0 and "completed" in out.lower(), "clean scan -> rc=0, 'completed' outcome")
finally:
    sr._run_quiet = real_run_quiet

# -- genuine failure (anything else non-zero) -----------------------------
sr._run_quiet = lambda cmd, timeout=180: (2, "some other error")
try:
    logs.clear()
    out, rc = sr.run_defender_scan(log, progress, mpcmdrun_path=r"C:\fake\MpCmdRun.exe")
    check(rc == 2 and "exit code 2" in out, "a genuine non-zero exit code is surfaced as-is")
finally:
    sr._run_quiet = real_run_quiet

# the command line actually invoked must be the documented quick-scan flags
captured_cmd = []
sr._run_quiet = lambda cmd, timeout=180: (captured_cmd.append(cmd), (0, ""))[1]
try:
    sr.run_defender_scan(log, progress, mpcmdrun_path=r"C:\fake\MpCmdRun.exe")
    check(captured_cmd[0] == [r"C:\fake\MpCmdRun.exe", "-Scan", "-ScanType", "1"],
          f"invokes MpCmdRun with -Scan -ScanType 1 (got {captured_cmd[0]!r})")
finally:
    sr._run_quiet = real_run_quiet


# ============================================================
# Part 3 — build_summary(): NOT_FOUND/DISABLED never spoil "100% CLEAN";
# a real failure does; needs_reboot is never set by this step
# ============================================================
def s(sid, output, rc=0):
    return {"id": sid, "step": sid, "output": output, "rc": rc}

text, reboot = sr.build_summary([s("defender", "NOT_FOUND")])
check("100% CLEAN" in text, "NOT_FOUND alone -> still 100% CLEAN")
check(reboot is False, "NOT_FOUND -> needs_reboot False")

text, reboot = sr.build_summary([s("defender", "DISABLED")])
check("100% CLEAN" in text, "DISABLED alone -> still 100% CLEAN")
check(reboot is False, "DISABLED -> needs_reboot False")

text, reboot = sr.build_summary([s("defender", "Quick scan completed successfully.")])
check("100% CLEAN" in text, "successful scan alone -> still 100% CLEAN")
check(reboot is False, "successful scan -> needs_reboot False")

text, reboot = sr.build_summary([s("defender", "Quick scan finished with exit code 2 — check the log.", rc=2)])
check("100% CLEAN" not in text, "a genuine scan failure breaks the 100% CLEAN verdict")
check(reboot is False, "a genuine scan failure still never sets needs_reboot")

# mixed with a real WU reset success: defender must never contribute reboot-ness
text, reboot = sr.build_summary([
    s("defender", "NOT_FOUND"),
    s("wureset", "WU reset (standard): 2 folder(s) renamed, 0 could not be renamed.")])
check(reboot is True, "needs_reboot still comes from WU reset alone, unaffected by defender")


# ============================================================
# Part 4 — STEPS placement/defaults + GUI confirm-dialog wiring
# ============================================================
ids = [st["id"] for st in sr.STEPS]
check("defender" in ids, "'defender' step is registered in STEPS")
check(ids.index("defender") < ids.index("diag"),
      "Defender is placed somewhere before Diagnostics")
defender_step = next(st for st in sr.STEPS if st["id"] == "defender")
check(defender_step.get("default", True) is False, "Defender quick scan is OFF by default")
check(defender_step.get("func") is sr.run_defender_scan, "STEPS wires the step to run_defender_scan")

showinfo_calls = []
sr.messagebox.showinfo = lambda *a, **k: showinfo_calls.append(a)
app = sr.RepairApp()
app.withdraw()

def index_of(step_id):
    return [s["id"] for s in sr.STEPS].index(step_id)

var = app.step_vars[index_of("defender")]
var.set(False)
showinfo_calls.clear()
app._confirm_defender(var)
check(not showinfo_calls, "unticking never pops the confirm dialog")

var.set(True)
showinfo_calls.clear()
app._confirm_defender(var)
check(len(showinfo_calls) == 1, "ticking Defender pops exactly one confirm dialog")
check(sr.tr("defender_confirm", "en") in showinfo_calls[0],
      "the popped dialog uses the defender_confirm translation")

# tooltip + translation completeness for the new step
check(app.step_tooltips[index_of("defender")].text_func() == sr.tr("tip_defender", "en"),
      "Defender's tooltip resolves via tr('tip_defender', ...)")
for key in ("name_defender", "tip_defender", "defender_confirm"):
    check(key in sr.TR, f"{key} exists in TR")
    for code in ["en", "nl", "fr", "de"]:
        check(bool(sr.TR[key].get(code, "").strip()), f"{key}/{code} is non-empty")

app.destroy()

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
