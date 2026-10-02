"""Tests for the v1.16 search-fix update: cloud content search (OneDrive/
SharePoint/work-account results in Start search) is a SEPARATE cause of a
slow/hanging search box from the original v1.4 diagnosis (Bing web-
suggestion content) — and is the likely explanation for search staying slow
for a while right after sign-in, which the original fix never addressed.

This only asserts on the real SEARCH_FIX_KEYS list's *contents* (never
executes it against the real registry — see test_v14.py for the scratch-key
exercise of fix_search()'s actual write logic, which is unchanged here)."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
from system_repair import SEARCH_FIX_KEYS, tr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

by_value_name = {(hive, name): (subkey, data) for hive, subkey, name, data, _why in SEARCH_FIX_KEYS}

# ---- the new cloud-search keys are present, correctly scoped and valued --
check(("HKCU", "IsMSACloudSearchEnabled") in by_value_name,
      "IsMSACloudSearchEnabled (Microsoft-account cloud search) is present")
check(by_value_name.get(("HKCU", "IsMSACloudSearchEnabled")) ==
      (r"Software\Microsoft\Windows\CurrentVersion\SearchSettings", 0),
      "IsMSACloudSearchEnabled is under SearchSettings, set to 0 (off)")

check(("HKCU", "IsAADCloudSearchEnabled") in by_value_name,
      "IsAADCloudSearchEnabled (work/school-account cloud search) is present")
check(by_value_name.get(("HKCU", "IsAADCloudSearchEnabled")) ==
      (r"Software\Microsoft\Windows\CurrentVersion\SearchSettings", 0),
      "IsAADCloudSearchEnabled is under SearchSettings, set to 0 (off)")

check(("HKLM", "AllowCloudSearch") in by_value_name,
      "AllowCloudSearch (machine-wide cloud search policy) is present")
check(by_value_name.get(("HKLM", "AllowCloudSearch")) ==
      (r"SOFTWARE\Policies\Microsoft\Windows\Windows Search", 0),
      "AllowCloudSearch is the Windows Search policy key, set to 0 (off)")

check(("HKLM", "DisableWebSearch") in by_value_name,
      "DisableWebSearch (master web-search policy switch) is present")
check(by_value_name.get(("HKLM", "DisableWebSearch")) ==
      (r"SOFTWARE\Policies\Microsoft\Windows\Windows Search", 1),
      "DisableWebSearch is the Windows Search policy key, set to 1 (disabled)")

# ---- the original v1.4 keys are still present (this is additive, not a
# replacement — nothing regresses the original blank-pane fix) -----------
for hive, name, expected_data in [
    ("HKLM", "DisableSearchBoxSuggestions", 1),
    ("HKLM", "ConnectedSearchUseWeb", 0),
    ("HKLM", "EnableDynamicContentInWSB", 0),
    ("HKCU", "DisableSearchBoxSuggestions", 1),
    ("HKCU", "IsDynamicSearchBoxEnabled", 0),
    ("HKCU", "BingSearchEnabled", 0),
]:
    check((hive, name) in by_value_name, f"original v1.4 key still present: {hive}\\{name}")
    if (hive, name) in by_value_name:
        check(by_value_name[(hive, name)][1] == expected_data,
              f"{hive}\\{name} still set to {expected_data}")

check(len(SEARCH_FIX_KEYS) == 10, f"exactly 10 keys total (6 original + 4 new), got {len(SEARCH_FIX_KEYS)}")

# ---- every key targets HKLM or HKCU only (fix_search's _reg_hive only
# recognizes those two) ----------------------------------------------------
check(all(hive in ("HKLM", "HKCU") for hive, *_ in SEARCH_FIX_KEYS),
      "every key uses a hive fix_search actually understands")

# ---- translations mention the new cloud-search cause, in all 4 languages -
for code in ("en", "nl", "fr", "de"):
    confirm = tr("search_confirm", code)
    tip = tr("tip_search", code)
    check("cloud" in confirm.lower() or "onedrive" in confirm.lower(),
          f"search_confirm mentions cloud search ({code})")
    check("cloud" in tip.lower() or "onedrive" in tip.lower(),
          f"tip_search mentions cloud search ({code})")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
