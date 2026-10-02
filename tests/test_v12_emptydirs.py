"""Tests for the v1.2 empty-folder cleanup step (clean_empty_dirs) and its
summary line. Recreated 2026-07-05 after the original scratchpad copy was
lost to a session reset — saved directly into the project this time so it
persists across sessions."""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
from system_repair import clean_empty_dirs, build_summary, STEPS

base = tempfile.mkdtemp(prefix="sr_test_")
profile_local = os.path.join(base, "systemprofile_local")
win_temp = os.path.join(base, "win_temp")

# --- build a fake landscape --------------------------------------------
for i in range(3):
    os.makedirs(os.path.join(profile_local, f"tw-12345{i}.tmp"))
os.makedirs(os.path.join(profile_local, "tw-nested.tmp", "sub"))
keepdir = os.path.join(profile_local, "tw-keep.tmp")
os.makedirs(keepdir)
keepfile = os.path.join(keepdir, "important.dat")
open(keepfile, "w").write("data")
ignored = os.path.join(profile_local, "Microsoft")
os.makedirs(ignored)
os.makedirs(os.path.join(win_temp, "empty_leftover"))
full = os.path.join(win_temp, "full_dir")
os.makedirs(full)
open(os.path.join(full, "busy.txt"), "w").write("x")
open(os.path.join(win_temp, "loose_file.tmp"), "w").write("x")

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

logs, pcts = [], []
out, rc = clean_empty_dirs(logs.append, pcts.append,
                           profile_local=profile_local, win_temp=win_temp)

check(rc == 0, "returns rc 0")
check(all(not os.path.exists(os.path.join(profile_local, f"tw-12345{i}.tmp"))
          for i in range(3)), "empty tw-*.tmp folders removed")
check(not os.path.exists(os.path.join(profile_local, "tw-nested.tmp")),
      "nested empty tw folder removed entirely")
check(os.path.exists(keepfile), "file inside non-empty tw folder untouched")
check(os.path.exists(keepdir), "non-empty tw folder kept")
check(os.path.exists(ignored), "non-tw folder in profile_local ignored")
check(not os.path.exists(os.path.join(win_temp, "empty_leftover")),
      "empty folder in win_temp removed")
check(os.path.exists(os.path.join(full, "busy.txt")),
      "file in win_temp subfolder untouched")
check(os.path.exists(os.path.join(win_temp, "loose_file.tmp")),
      "loose file in win_temp untouched")
check("Removed 6 empty folder(s)" in out, "removal count is 6 (3 + nested x2 + 1 win_temp)")
check("2 folder(s) kept" in out, "kept count is 2 (tw-keep, full_dir)")
check(pcts and pcts[-1] == 100, "progress reaches 100")

sm_removed, _reboot = build_summary([{"id": "emptydirs", "step": "x", "output": out, "rc": 0}])
sm_none, _reboot2 = build_summary([{"id": "emptydirs", "step": "x",
    "output": "Removed 0 empty folder(s); 0 folder(s) kept (not empty or in use).", "rc": 0}])
check("leftover empty folder(s) removed" in sm_removed, "summary mentions removal")
check("100% CLEAN" in sm_removed, "removals alone still count as clean")
check("already tidy" in sm_none, "zero-removal wording")

d = {s["id"]: s.get("default", True) for s in STEPS}
check(d["sfc"] is False and d["chkdsk"] is False, "SFC/CHKDSK off by default")
check(d["emptydirs"] is True, "empty-folder step on by default")

shutil.rmtree(base, ignore_errors=True)
print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
