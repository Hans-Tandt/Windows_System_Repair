"""Tests for the v1.20 search-fix update: restarting the Windows Search
(WSearch) SERVICE, not just the SearchHost/SearchApp UI processes.

Real-world report: even with the v1.16 registry fix applied (web content +
cloud content search both disabled), the search pane was still going blank
and only recovering after a wait — i.e. restarting the UI shell alone
wasn't enough. Restarting the underlying service too is the standard,
Microsoft-documented, safe next step (net stop/start wsearch — no data
loss, the index just resumes) that a UI-only restart doesn't cover.

CAUTION: sr._run_quiet is monkeypatched throughout, so no real service is
ever stopped/started and no real process is ever killed; the registry
keys=TEST_KEYS use a SCRATCH subtree exactly like test_v14.py/test_v16.py."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import winreg
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

SCRATCH = r"Software\SystemRepairTest\SearchServiceRestartV120"
TEST_KEYS = [("HKCU", SCRATCH + r"\Explorer", "DisableSearchBoxSuggestions", 1, "x")]

def cleanup():
    for sub in (SCRATCH + r"\Explorer", SCRATCH):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
        except OSError:
            pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\SystemRepairTest")
    except OSError:
        pass

cleanup()

calls = []
def fake_run_quiet(cmd, timeout=180):
    calls.append(list(cmd))
    return 0, ""
sleep_calls = []
fake_sleep = lambda secs: sleep_calls.append(secs)

real_run_quiet = sr._run_quiet
sr._run_quiet = fake_run_quiet
try:
    logs, pcts = [], []
    out, rc = sr.fix_search(logs.append, pcts.append, keys=TEST_KEYS, restart=True,
                            prewarm=False, sleep_fn=fake_sleep)
    check(rc == 0, "returns rc 0")

    # ---- exact ordering: stop -> start -> sleep -> taskkill x2 ------------
    cmd_kinds = []
    for c in calls:
        if c[:3] == ["net", "stop", "wsearch"]:
            cmd_kinds.append("stop")
        elif c[:3] == ["net", "start", "wsearch"]:
            cmd_kinds.append("start")
        elif c[:2] == ["taskkill", "/f"]:
            cmd_kinds.append("kill:" + c[3])
    check(cmd_kinds[:2] == ["stop", "start"],
          f"the service is stopped, then started, before anything else search-related (got {cmd_kinds})")
    check("kill:SearchHost.exe" in cmd_kinds and "kill:SearchApp.exe" in cmd_kinds,
          f"both UI processes are still killed after the service restart (got {cmd_kinds})")
    check(cmd_kinds.index("stop") < cmd_kinds.index("kill:SearchHost.exe"),
          "the service restart happens BEFORE the UI process restart, not after")

    # ---- the exact command lines used (net stop needs /y to not prompt) ---
    stop_cmd = next(c for c in calls if c[:3] == ["net", "stop", "wsearch"])
    check(stop_cmd == ["net", "stop", "wsearch", "/y"],
          f"net stop wsearch uses /y so it never prompts for confirmation (got {stop_cmd})")
    start_cmd = next(c for c in calls if c[:3] == ["net", "start", "wsearch"])
    check(start_cmd == ["net", "start", "wsearch"], f"net start wsearch (got {start_cmd})")

    # ---- a real pause between restarting the service and touching the UI -
    check(sleep_calls == [2], f"sleeps ~2s after the service restart, before the UI restart (got {sleep_calls})")

    # ---- log + summary mention the service, not just "the search process" -
    check(any("Windows Search service" in l for l in logs),
          "the log explains the service is being restarted, not just the window")
    check("Windows Search service" in out, "the final summary also mentions the service restart")

    # ---- progress ordering: service restart happens at/before 75%, before
    # the process-kill's 90% and prewarm's 100% ------------------------------
    check(75 in pcts, "progress reports 75% right after the service restart")
    check(pcts[-1] == 100, "progress still reaches 100")
finally:
    sr._run_quiet = real_run_quiet
    cleanup()

# ---- restart=False never touches the service at all (matches the existing
# "just apply the registry keys, no side effects" contract for that mode) --
calls2 = []
sr._run_quiet = lambda cmd, timeout=180: (calls2.append(list(cmd)), (0, ""))[1]
try:
    sr.fix_search(lambda l: None, lambda p: None, keys=TEST_KEYS, restart=False)
    check(not calls2, "restart=False never calls net stop/start wsearch or taskkill at all")
finally:
    sr._run_quiet = real_run_quiet
    cleanup()

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
