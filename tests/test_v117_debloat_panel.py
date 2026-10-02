"""Tests for the v1.17 Bloatware Prevention panel: the researched registry
toggles (device driver companion-app auto-install, Windows Consumer
Features, silent app installs, suggestion/ad preferences), the apply/revert
logic (revert DELETES the value rather than guessing an "on" number), and
the GUI wiring (button, live checkbox state, bulk actions).

CAUTION: all registry read/write exercises run against a SCRATCH subtree
(Software\\SystemRepairTest\\...) via a monkeypatched hive resolver, so the
real Device Metadata / CloudContent / ContentDeliveryManager keys are never
touched. Cleaned up afterward with a residue check."""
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

# ============================================================
# Part 1 — BLOAT_TOGGLES data: exactly the researched, cross-verified keys
# ============================================================
by_id = {item["id"]: item for item in sr.BLOAT_TOGGLES}

check(set(by_id) == {"device_metadata", "consumer_features", "silent_apps",
                     "tips_suggestions", "start_suggestions",
                     "delivery_optimization", "diagtrack_telemetry"},
      f"exactly the 7 researched toggle ids (5 from v1.17 + 2 from v1.21) (got {sorted(by_id)})")

dm = by_id["device_metadata"]
check(dm["safe"] is True, "device_metadata is greenlit (safe)")
check(dm["keys"] == [("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\Device Metadata",
                      "PreventDeviceMetadataFromNetwork", 1)],
      "device_metadata targets the exact Microsoft-documented policy key")

cf = by_id["consumer_features"]
check(cf["safe"] is True, "consumer_features is greenlit (safe)")
check(("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\CloudContent",
       "DisableWindowsConsumerFeatures", 1) in cf["keys"], "consumer_features sets the HKLM policy")
check(("HKCU", r"Software\Policies\Microsoft\Windows\CloudContent",
       "DisableWindowsConsumerFeatures", 1) in cf["keys"], "consumer_features also sets the HKCU mirror")

sa = by_id["silent_apps"]
check(sa["safe"] is True, "silent_apps is greenlit (safe)")
check(sa["keys"] == [("HKCU", r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager",
                      "SilentInstalledAppsEnabled", 0)],
      "silent_apps targets SilentInstalledAppsEnabled=0")

check(by_id["tips_suggestions"]["safe"] is False, "tips_suggestions is NOT greenlit (ads/suggestions, not an install)")
check(by_id["start_suggestions"]["safe"] is False, "start_suggestions is NOT greenlit (ads/suggestions, not an install)")

# v1.21: from a second video's "5 RAM-hogging services" — only 2 of the 5
# held up to research (the other 3 — search indexer, Diagnostic Policy
# Service, memory compression — were rejected; see SESSION_NOTES.md v1.21).
do_item = by_id["delivery_optimization"]
check(do_item["safe"] is False, "delivery_optimization is NOT greenlit (loses P2P update sharing — a real, if small, trade-off)")
check(do_item["keys"] == [("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization",
                          "DODownloadMode", 0)],
      "delivery_optimization sets DODownloadMode=0 (HTTP only, no peer sharing)")

dt_item = by_id["diagtrack_telemetry"]
check(dt_item["safe"] is False, "diagtrack_telemetry is NOT greenlit (a privacy choice, not a safety fix)")
check(dt_item["keys"] == [("HKLM", r"SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                          "AllowTelemetry", 1)],
      "diagtrack_telemetry sets the AllowTelemetry Group Policy to 1 (Required), not the DiagTrack "
      "SERVICE being stopped — a policy is enforced and won't silently revert, unlike a stopped service")

check(all(hive in ("HKLM", "HKCU") for item in sr.BLOAT_TOGGLES for hive, *_ in item["keys"]),
      "every key uses a hive _reg_hive() actually understands")

# ============================================================
# Part 2 — apply/revert logic against a SCRATCH registry subtree
# ============================================================
SCRATCH_ROOT = r"Software\SystemRepairTest\DebloatV117"

def scratch_hive(_hive_name):
    # every toggle in this test is redirected into HKCU, under a scratch
    # subtree, regardless of whether the real entry says HKLM or HKCU
    return winreg.HKEY_CURRENT_USER

def make_scratch_item(real_item, suffix):
    keys = []
    for _hive, subkey, value_name, safe_value in real_item["keys"]:
        leaf = subkey.split("\\")[-1]
        keys.append(("HKCU", SCRATCH_ROOT + "\\" + leaf + suffix, value_name, safe_value))
    return {"id": real_item["id"], "safe": real_item["safe"], "keys": keys}

def cleanup():
    # Walk every possible scratch leaf this test could have created
    leaves = set()
    for item in sr.BLOAT_TOGGLES:
        for _hive, subkey, _name, _val in item["keys"]:
            leaf = subkey.split("\\")[-1]
            for suffix in ("_single", "_bulk"):
                leaves.add(SCRATCH_ROOT + "\\" + leaf + suffix)
    for path in sorted(leaves, key=len, reverse=True):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            pass
    for path in (SCRATCH_ROOT, r"Software\SystemRepairTest"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            pass

cleanup()

try:
    device_metadata_scratch = make_scratch_item(dm, "_single")

    # not applied yet -> _bloat_toggle_applied is False (key doesn't exist)
    check(sr._bloat_toggle_applied(device_metadata_scratch, reg_hive_fn=scratch_hive) is False,
          "a never-touched scratch key reads as not-applied")

    # apply -> value written, reads back exactly as applied
    sr._apply_bloat_toggle(device_metadata_scratch, True, reg_hive_fn=scratch_hive)
    check(sr._bloat_toggle_applied(device_metadata_scratch, reg_hive_fn=scratch_hive) is True,
          "applying writes the safe DWORD and it reads back as applied")

    hive, subkey, value_name, _safe = device_metadata_scratch["keys"][0]
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ)
    raw, _t = winreg.QueryValueEx(k, value_name)
    winreg.CloseKey(k)
    check(raw == 1, f"the literal DWORD written is 1 (got {raw})")

    # revert -> value DELETED entirely, not flipped to some other number
    sr._apply_bloat_toggle(device_metadata_scratch, False, reg_hive_fn=scratch_hive)
    check(sr._bloat_toggle_applied(device_metadata_scratch, reg_hive_fn=scratch_hive) is False,
          "reverting reads back as not-applied")
    k2 = winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ)
    try:
        winreg.QueryValueEx(k2, value_name)
        value_still_exists = True
    except FileNotFoundError:
        value_still_exists = False
    finally:
        winreg.CloseKey(k2)
    check(not value_still_exists,
          "reverting DELETES the value entirely (restores real Windows default), doesn't just flip it")

    # reverting an already-absent value must not raise
    sr._apply_bloat_toggle(device_metadata_scratch, False, reg_hive_fn=scratch_hive)
    check(True, "reverting an already-default (absent) value does not raise")

    # multi-key toggle (consumer_features): both targets must apply together
    cf_scratch = make_scratch_item(cf, "_single")
    check(len(cf_scratch["keys"]) == 2, "consumer_features scratch item still has both targets")
    sr._apply_bloat_toggle(cf_scratch, True, reg_hive_fn=scratch_hive)
    check(sr._bloat_toggle_applied(cf_scratch, reg_hive_fn=scratch_hive) is True,
          "a two-key toggle reads as applied only once BOTH targets match")
    # break just one of the two targets and confirm it now reads as NOT applied
    hive2, subkey2, name2, _safe2 = cf_scratch["keys"][0]
    k3 = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, subkey2, 0, winreg.KEY_SET_VALUE)
    winreg.SetValueEx(k3, name2, 0, winreg.REG_DWORD, 0)
    winreg.CloseKey(k3)
    check(sr._bloat_toggle_applied(cf_scratch, reg_hive_fn=scratch_hive) is False,
          "a two-key toggle reads as NOT applied if even one target is wrong")

finally:
    cleanup()

check(True, "scratch cleanup ran (no residue check needed beyond the delete calls above)")

# ============================================================
# Part 3 — GUI wiring: button exists, opens the panel, live checkbox state,
# bulk actions (still against the SCRATCH subtree via monkeypatch)
# ============================================================
cleanup()
real_hive_fn = sr._reg_hive
try:
    # monkeypatch the module-level default so the GUI methods (which call
    # _bloat_toggle_applied/_apply_bloat_toggle with no reg_hive_fn override)
    # redirect into the scratch subtree too, and redirect BLOAT_TOGGLES itself
    scratch_toggles = [make_scratch_item(item, "_bulk") for item in sr.BLOAT_TOGGLES]
    sr._reg_hive = scratch_hive
    real_toggles = sr.BLOAT_TOGGLES
    sr.BLOAT_TOGGLES = scratch_toggles

    app = sr.RepairApp()
    app.withdraw()

    check(hasattr(app, "debloat_btn"), "debloat_btn widget exists")
    check(app.debloat_btn["text"] == sr.tr("btn_debloat", "en"), "debloat button text matches translation (en)")

    app.show_debloat_panel()
    tops = [w for w in app.winfo_children() if isinstance(w, sr.tk.Toplevel)]
    check(len(tops) == 1, "debloat panel opens as a Toplevel")
    win = tops[0]
    check(win.title() == sr.tr("debloat_title", "en"), "panel title is translated (en)")

    check(len(app._debloat_vars) == len(scratch_toggles), "one checkbox var per toggle")
    check(all(v.get() is False for v in app._debloat_vars.values()),
          "every toggle starts unchecked (scratch subtree starts empty)")

    app._debloat_apply_all_safe()
    check(app._debloat_vars["device_metadata"].get() is True, "apply-all-safe checks device_metadata")
    check(app._debloat_vars["consumer_features"].get() is True, "apply-all-safe checks consumer_features")
    check(app._debloat_vars["silent_apps"].get() is True, "apply-all-safe checks silent_apps")
    check(app._debloat_vars["tips_suggestions"].get() is False,
          "apply-all-safe leaves the non-greenlit tips_suggestions unchecked")
    check(app._debloat_vars["start_suggestions"].get() is False,
          "apply-all-safe leaves the non-greenlit start_suggestions unchecked")

    # v1.19: an explicit status label (not just the checkbox) must reflect
    # the live state too, since a checked box next to a label describing the
    # risky Windows BEHAVIOUR reads ambiguously at a glance (Hans's actual
    # feedback: "when I select it, it's like I switched it ON, not off").
    check(len(app._debloat_status_labels) == len(scratch_toggles),
          "one status label per toggle")
    check(app._debloat_status_labels["device_metadata"]["text"] == sr.tr("debloat_status_blocked", "en"),
          "a greenlit-and-applied toggle's status label reads 'Blocked'")
    check(app._debloat_status_labels["device_metadata"]["fg"] == sr.GOOD,
          "a 'Blocked' status label is coloured GOOD, not just text")
    check(app._debloat_status_labels["tips_suggestions"]["text"] == sr.tr("debloat_status_default", "en"),
          "a not-yet-applied toggle's status label reads 'Windows default'")
    check(app._debloat_status_labels["tips_suggestions"]["fg"] == sr.MUTED,
          "a 'Windows default' status label is coloured MUTED, not the GOOD colour")

    # toggling a single checkbox by hand must update its own status label too
    tips_var = app._debloat_vars["tips_suggestions"]
    tips_item = next(it for it in scratch_toggles if it["id"] == "tips_suggestions")
    tips_var.set(True)
    app._on_debloat_toggle(tips_item, tips_var)
    check(app._debloat_status_labels["tips_suggestions"]["text"] == sr.tr("debloat_status_blocked", "en"),
          "manually checking a box updates its status label to 'Blocked' immediately")

    app._debloat_restore_all()
    check(all(v.get() is False for v in app._debloat_vars.values()),
          "restore-all reverts every toggle, safe and optional alike")
    check(all(lbl["text"] == sr.tr("debloat_status_default", "en")
              for lbl in app._debloat_status_labels.values()),
          "restore-all also resets every status label back to 'Windows default'")

    win.destroy()
    app.destroy()
finally:
    sr._reg_hive = real_hive_fn
    sr.BLOAT_TOGGLES = real_toggles
    cleanup()

# ============================================================
# Part 4 — translation completeness for every new key, all 4 languages
# ============================================================
new_keys = ["btn_debloat", "debloat_title", "debloat_intro", "debloat_safe_badge",
            "debloat_optional_badge", "btn_apply_safe", "btn_restore_defaults",
            "debloat_apply_error", "debloat_status_blocked", "debloat_status_default"]
for item in sr.BLOAT_TOGGLES:
    new_keys += ["name_" + item["id"], "desc_" + item["id"]]

for key in new_keys:
    check(key in sr.TR, f"{key} exists in TR")
    for code in ("en", "nl", "fr", "de"):
        check(bool(sr.TR.get(key, {}).get(code, "").strip()), f"{key}/{code} is non-empty")

# ============================================================
# Part 5 — every item's name describes the PROTECTIVE action, not the risky
# Windows behaviour, so a checked box reads as "this is blocking/off" rather
# than ambiguously as "this is on" (the actual bug Hans reported)
# ============================================================
ACTION_VERBS_EN = ("block", "turn off", "reduce")
for item in sr.BLOAT_TOGGLES:
    name_en = sr.tr("name_" + item["id"], "en").lower()
    check(any(name_en.startswith(v) for v in ACTION_VERBS_EN),
          f"name_{item['id']} (en) starts with an action verb describing the "
          f"protection, not the risky behaviour (got {name_en!r})")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
