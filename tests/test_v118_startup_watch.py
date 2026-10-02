"""Tests for the v1.18 Startup Watch step: detecting new auto-starting
Windows Services and Scheduled Tasks (the two categories Windows' own
"startup app notifications" doesn't cover) via a baseline/diff, the way
Hans described from the ThioJoe "Background App Notifier" video/tool he
referenced — reimplemented independently in Python (no code copied; that
tool is AGPLv3, see SESSION_NOTES.md v1.17/v1.18).

CAUTION: services are scanned against a SCRATCH registry subtree (never the
real HKLM\\SYSTEM\\CurrentControlSet\\Services); scheduled tasks are scanned
via a monkeypatched sr._run_quiet (never the real schtasks.exe); the
baseline file is written to a throwaway temp path (never the real
%APPDATA%\\SystemRepairAssistant\\startup_baseline.json)."""
import os
import shutil
import sys
import tempfile
import winreg

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond


# ============================================================
# Part 1 — ISO-8601 duration parsing + friendly repeat strings
# ============================================================
check(sr._iso8601_duration_to_seconds("PT3H") == 3 * 3600, "PT3H -> 3 hours in seconds")
check(sr._iso8601_duration_to_seconds("PT30M") == 30 * 60, "PT30M -> 30 minutes in seconds")
check(sr._iso8601_duration_to_seconds("P1D") == 86400, "P1D -> 1 day in seconds")
check(sr._iso8601_duration_to_seconds("PT0S") is None, "a zero duration returns None (no real repetition)")
check(sr._iso8601_duration_to_seconds("") is None, "an empty string returns None")
check(sr._iso8601_duration_to_seconds(None) is None, "None returns None")
check(sr._iso8601_duration_to_seconds("garbage") is None, "unparseable input returns None, not a crash")

check(sr._friendly_repeat_string(3 * 3600) == "repeats every 3 hours", "3h -> 'repeats every 3 hours'")
check(sr._friendly_repeat_string(3600) == "repeats every 1 hour", "1h singular, not '1 hours'")
check(sr._friendly_repeat_string(86400) == "repeats every 1 day", "24h -> 'repeats every 1 day'")
check(sr._friendly_repeat_string(30 * 60) == "repeats every 30 minutes", "30m -> 'repeats every 30 minutes'")


# ============================================================
# Part 2 — scheduled-task XML trigger detection
# ============================================================
NS = sr._TASK_XML_NS.strip("{}")

def task_xml(triggers_xml, enabled="true"):
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="{NS}">
  <Settings><Enabled>{enabled}</Enabled></Settings>
  <Triggers>{triggers_xml}</Triggers>
  <Actions Context="Author"><Exec><Command>C:\\app.exe</Command></Exec></Actions>
</Task>"""

reasons, live = sr._parse_task_autostart(task_xml("<LogonTrigger><Enabled>true</Enabled></LogonTrigger>"))
check(live and reasons == ["At logon"], f"LogonTrigger -> ['At logon'] (got {reasons})")

reasons, live = sr._parse_task_autostart(task_xml("<BootTrigger><Enabled>true</Enabled></BootTrigger>"))
check(live and reasons == ["At boot"], f"BootTrigger -> ['At boot'] (got {reasons})")

reasons, live = sr._parse_task_autostart(task_xml("<IdleTrigger><Enabled>true</Enabled></IdleTrigger>"))
check(live and reasons == ["When idle"], f"IdleTrigger -> ['When idle'] (got {reasons})")

daily1 = "<CalendarTrigger><Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>"
reasons, live = sr._parse_task_autostart(task_xml(daily1))
check(live and reasons == ["Daily"], f"CalendarTrigger daily (interval=1) -> ['Daily'] (got {reasons})")

daily3 = "<CalendarTrigger><Enabled>true</Enabled><ScheduleByDay><DaysInterval>3</DaysInterval></ScheduleByDay></CalendarTrigger>"
reasons, live = sr._parse_task_autostart(task_xml(daily3))
check(reasons == [], f"CalendarTrigger every-3-days is NOT flagged as daily auto-start (got {reasons})")

# the video's actual example: a "one time" trigger that then repeats every
# 3 hours indefinitely -- must be caught via the Repetition child regardless
# of the outer trigger type
sneaky = ("<TimeTrigger><Enabled>true</Enabled>"
          "<Repetition><Interval>PT3H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>"
          "</TimeTrigger>")
reasons, live = sr._parse_task_autostart(task_xml(sneaky))
check(live and reasons == ["repeats every 3 hours"],
      f"a TimeTrigger with a Repetition interval is caught even though the base type isn't boot/logon/daily (got {reasons})")

# disabled trigger must not count
disabled_trigger = "<LogonTrigger><Enabled>false</Enabled></LogonTrigger>"
reasons, live = sr._parse_task_autostart(task_xml(disabled_trigger))
check(reasons == [], "a disabled trigger is not flagged")

# disabled task (Settings/Enabled=false) must not count at all
reasons, live = sr._parse_task_autostart(task_xml("<LogonTrigger><Enabled>true</Enabled></LogonTrigger>", enabled="false"))
check(live is False and reasons == [], "a disabled TASK (Settings/Enabled=false) is never flagged")

# malformed XML must not raise
reasons, live = sr._parse_task_autostart("<not><valid xml")
check(reasons == [] and live is False, "malformed XML returns empty/False instead of raising")


# ============================================================
# Part 3 — get_autostart_services() against a SCRATCH registry subtree
# ============================================================
SCRATCH = r"Software\SystemRepairTest\StartupWatchV118"

def cleanup_services_scratch():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, SCRATCH)
        for i in range(winreg.QueryInfoKey(key)[0] - 1, -1, -1):
            sub = winreg.EnumKey(key, i)
            winreg.DeleteKey(key, sub)
        winreg.CloseKey(key)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, SCRATCH)
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\SystemRepairTest")
    except OSError:
        pass

cleanup_services_scratch()
try:
    root = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, SCRATCH, 0, winreg.KEY_SET_VALUE)
    winreg.CloseKey(root)

    def make_fake_service(name, start, display=None, image=None):
        k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, SCRATCH + "\\" + name, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(k, "Start", 0, winreg.REG_DWORD, start)
        if display is not None:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, display)
        if image is not None:
            winreg.SetValueEx(k, "ImagePath", 0, winreg.REG_SZ, image)
        winreg.CloseKey(k)

    make_fake_service("AutoSvc", 2, "Automatic Test Service", r"C:\Program Files\Test\svc.exe")
    make_fake_service("BootSvc", 0, "Boot Test Driver", r"C:\Windows\drv.sys")
    make_fake_service("ManualSvc", 3, "Manual Test Service")  # should be excluded
    make_fake_service("DisabledSvc", 4, "Disabled Test Service")  # should be excluded

    found = sr.get_autostart_services(hive=winreg.HKEY_CURRENT_USER, subkey=SCRATCH)
    found_names = {f["name"] for f in found}
    check(len(found) == 2, f"only Start=0/2 services are returned (got {len(found)})")
    check("Automatic Test Service" in found_names, "the Automatic (Start=2) service is included")
    check("Boot Test Driver" in found_names, "the Boot (Start=0) service is included")
    check("Manual Test Service" not in found_names, "the Manual (Start=3) service is excluded")
    check("Disabled Test Service" not in found_names, "the Disabled (Start=4) service is excluded")
    check(all(f["kind"] == "service" for f in found), "every returned item is kind='service'")
    check(len({f["id"] for f in found}) == 2, "each service has a distinct identity key")
finally:
    cleanup_services_scratch()


# ============================================================
# Part 4 — get_autostart_scheduled_tasks() with _run_quiet monkeypatched
# ============================================================
FAKE_CSV = '"\\Fake\\LogonTask"\r\n"\\Fake\\DisabledTask"\r\n'
FAKE_TASK_XML = {
    "\\Fake\\LogonTask": task_xml("<LogonTrigger><Enabled>true</Enabled></LogonTrigger>"),
    "\\Fake\\DisabledTask": task_xml("<LogonTrigger><Enabled>true</Enabled></LogonTrigger>", enabled="false"),
}

def fake_run_quiet(cmd, timeout=180):
    if cmd[:3] == ["schtasks", "/query", "/fo"]:
        return 0, FAKE_CSV
    if cmd[:3] == ["schtasks", "/query", "/tn"]:
        name = cmd[3]
        return (0, FAKE_TASK_XML[name]) if name in FAKE_TASK_XML else (1, "")
    return 1, ""

real_run_quiet = sr._run_quiet
sr._run_quiet = fake_run_quiet
try:
    logs = []
    tasks = sr.get_autostart_scheduled_tasks(log=logs.append)
    check(len(tasks) == 1, f"only the enabled auto-start task is returned (got {len(tasks)})")
    check(tasks[0]["name"] == "\\Fake\\LogonTask", "the returned task is the logon-triggered one")
    check(tasks[0]["detail"] == "At logon", "its detail string reflects the trigger reason")
    check(tasks[0]["id"] == "task:" + "\\fake\\logontask", "identity key is 'task:' + lowercased full path")
finally:
    sr._run_quiet = real_run_quiet


# ============================================================
# Part 5 — run_startup_watch(): baseline on first run, diff on the next
# ============================================================
tmp_dir = tempfile.mkdtemp(prefix="startup_watch_test_")
try:
    baseline_path = os.path.join(tmp_dir, "baseline.json")

    services_r1 = [{"id": "svc:a", "kind": "service", "name": "Svc A", "detail": "a.exe"}]
    tasks_r1 = [{"id": "task:t1", "kind": "task", "name": "Task 1", "detail": "At logon"}]

    logs1, pcts1 = [], []
    out1, rc1 = sr.run_startup_watch(logs1.append, pcts1.append, baseline_path=baseline_path,
                                     services=services_r1, tasks=tasks_r1)
    check(rc1 == 0, "first run returns rc 0")
    check("baseline=2" in out1, f"first run reports the baseline count (got {out1!r})")
    check("new_services=0" in out1 and "new_tasks=0" in out1, "first run never flags anything as new")
    check(os.path.isfile(baseline_path), "the baseline file was actually written")
    check(pcts1 and pcts1[-1] == 100, "progress reaches 100")
    check(any("Baseline established" in l for l in logs1), "first-run log explains the baseline")

    # second run: same items -> still nothing new
    logs2, pcts2 = [], []
    out2, rc2 = sr.run_startup_watch(logs2.append, pcts2.append, baseline_path=baseline_path,
                                     services=services_r1, tasks=tasks_r1)
    check("new_services=0" in out2 and "new_tasks=0" in out2, "an unchanged second run flags nothing new")
    check(any("No new auto-starting" in l for l in logs2), "second run logs the all-clear explicitly")

    # third run: one new service and one new task appear
    services_r3 = services_r1 + [{"id": "svc:b", "kind": "service", "name": "Svc B (new)", "detail": "b.exe"}]
    tasks_r3 = tasks_r1 + [{"id": "task:t2", "kind": "task", "name": "Task 2 (new)", "detail": "Daily"}]
    logs3, pcts3 = [], []
    out3, rc3 = sr.run_startup_watch(logs3.append, pcts3.append, baseline_path=baseline_path,
                                     services=services_r3, tasks=tasks_r3)
    check("new_services=1" in out3, f"the new service is detected (got {out3!r})")
    check("new_tasks=1" in out3, f"the new task is detected (got {out3!r})")
    check(any("Svc B (new)" in l for l in logs3), "the new service's name appears in the log")
    check(any("Task 2 (new)" in l for l in logs3), "the new task's name appears in the log")
    check(not any("Svc A" in l for l in logs3 if "NEW" in l), "the already-known service is not re-flagged")

    # fourth run: same as third -> nothing new again (baseline absorbed the new items)
    logs4, _ = [], []
    out4, rc4 = sr.run_startup_watch(logs4.append, lambda p: None, baseline_path=baseline_path,
                                     services=services_r3, tasks=tasks_r3)
    check("new_services=0" in out4 and "new_tasks=0" in out4,
          "a repeat run with the same (now-known) items flags nothing new")
finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)


# ============================================================
# Part 6 — build_summary() integration: new items break the clean verdict,
# a first-run baseline does not, needs_reboot is never set
# ============================================================
def s(sid, output, rc=0):
    return {"id": sid, "step": sid, "output": output, "rc": rc}

text, reboot = sr.build_summary([s("startup_watch", "STARTUP_WATCH: baseline=12; new_services=0; new_tasks=0")])
check("100% CLEAN" in text, "baseline-only / nothing-new result -> still 100% CLEAN")
check(reboot is False, "startup_watch never sets needs_reboot (nothing-new case)")

text, reboot = sr.build_summary([s("startup_watch", "STARTUP_WATCH: baseline=13; new_services=1; new_tasks=0")])
check("100% CLEAN" not in text, "a newly-detected item breaks the 100% CLEAN verdict")
check(reboot is False, "startup_watch never sets needs_reboot, even when something new is found")
check("1 new auto-starting item" in text, "the summary bullet mentions the new-item count")


# ============================================================
# Part 7 — STEPS placement/defaults + translations
# ============================================================
ids = [st["id"] for st in sr.STEPS]
check("startup_watch" in ids, "'startup_watch' step is registered in STEPS")
check(ids.index("startup_watch") == ids.index("diag") - 1,
      "Startup Watch is placed directly before Diagnostics")
check(ids.index("defender") < ids.index("startup_watch"), "Startup Watch comes after Defender")
sw_step = next(st for st in sr.STEPS if st["id"] == "startup_watch")
check(sw_step.get("default", False) is True, "Startup Watch is ON by default (fast, read-only)")
check(sw_step.get("func") is sr.run_startup_watch, "STEPS wires the step to run_startup_watch")

for key in ("name_startup_watch", "tip_startup_watch"):
    check(key in sr.TR, f"{key} exists in TR")
    for code in ("en", "nl", "fr", "de"):
        check(bool(sr.TR[key].get(code, "").strip()), f"{key}/{code} is non-empty")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
