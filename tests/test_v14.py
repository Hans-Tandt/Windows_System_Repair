"""Tests for the v1.4 search-fix step. Uses a SCRATCH registry key
(HKCU\\Software\\SystemRepairTest) — it never touches real search settings."""
import sys
import winreg

import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
from system_repair import fix_search, build_summary, STEPS

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

SCRATCH = r"Software\SystemRepairTest\SearchFix"
# All-HKCU scratch keys mirroring the real ones, so nothing real is modified.
TEST_KEYS = [
    ("HKCU", SCRATCH + r"\Explorer", "DisableSearchBoxSuggestions", 1, "web sugg"),
    ("HKCU", SCRATCH + r"\WindowsSearch", "ConnectedSearchUseWeb", 0, "offline"),
    ("HKCU", SCRATCH + r"\WindowsSearch", "EnableDynamicContentInWSB", 0, "highlights"),
    ("HKCU", SCRATCH + r"\SearchSettings", "IsDynamicSearchBoxEnabled", 0, "highlights user"),
]

def read(sub, name):
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub)
        v, _t = winreg.QueryValueEx(k, name)
        winreg.CloseKey(k)
        return v
    except OSError:
        return None

def cleanup():
    # delete the scratch tree bottom-up
    for sub in (SCRATCH + r"\Explorer", SCRATCH + r"\WindowsSearch",
                SCRATCH + r"\SearchSettings", SCRATCH,
                r"Software\SystemRepairTest"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
        except OSError:
            pass

cleanup()  # start clean

# ---- first run: seed one pre-existing DIFFERENT value to prove old-value read
k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, SCRATCH + r"\Explorer", 0,
                       winreg.KEY_SET_VALUE)
winreg.SetValueEx(k, "DisableSearchBoxSuggestions", 0, winreg.REG_DWORD, 0)
winreg.CloseKey(k)

logs, pcts = [], []
out, rc = fix_search(logs.append, pcts.append, keys=TEST_KEYS, restart=False)
print("output:", out)
check(rc == 0, "search fix rc 0")
check(read(SCRATCH + r"\Explorer", "DisableSearchBoxSuggestions") == 1,
      "DisableSearchBoxSuggestions set to 1")
check(read(SCRATCH + r"\WindowsSearch", "ConnectedSearchUseWeb") == 0,
      "ConnectedSearchUseWeb set to 0")
check(read(SCRATCH + r"\WindowsSearch", "EnableDynamicContentInWSB") == 0,
      "EnableDynamicContentInWSB set to 0")
check(read(SCRATCH + r"\SearchSettings", "IsDynamicSearchBoxEnabled") == 0,
      "IsDynamicSearchBoxEnabled set to 0")
check("4 setting(s) changed" in out, "reports 4 changed (all differed from target)")
check(any("(was 0)" in l for l in logs), "logs the previous value for undo")
check(pcts and pcts[-1] == 100, "progress reaches 100")

# ---- second run: idempotent, nothing changes now
logs2, pcts2 = [], []
out2, rc2 = fix_search(logs2.append, pcts2.append, keys=TEST_KEYS, restart=False)
check("0 setting(s) changed" in out2, "idempotent: second run changes nothing")
check(any("already" in l for l in logs2), "logs 'already' on second run")

cleanup()

# ---- summary branches -----------------------------------------------------
def s(sid, output, rc=0):
    return {"id": sid, "step": sid, "output": output, "rc": rc}

sm_changed, reboot_changed = build_summary([s("search",
    "Search fix applied: 4 setting(s) changed. The search box renders locally...")])
sm_none, reboot_none = build_summary([s("search",
    "Search fix applied: 0 setting(s) changed. The search box renders locally...")])
check("opens instantly" in sm_changed, "summary: changed wording")
check("100% CLEAN" in sm_changed, "search fix does NOT spoil clean verdict")
check("already configured" in sm_none, "summary: already-configured wording")
check(reboot_changed is False and reboot_none is False,
      "search fix alone never sets needs_reboot")

# ---- placement / defaults --------------------------------------------------
d = {st["id"]: st.get("default", True) for st in STEPS}
check(d["search"] is False, "search fix off by default (opt-in)")
check([st["id"] for st in STEPS] ==
      ["analyze", "cleanup", "restore", "sfc", "chkdsk", "wureset",
       "search", "flushdns", "tempfiles", "emptydirs", "defender",
       "startup_watch", "diag"],
      "step order")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
