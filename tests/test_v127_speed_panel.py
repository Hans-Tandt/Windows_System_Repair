"""Tests for the v1.27 Speed up panel: original values are saved before the
first change and put back exactly, values that are already faster are kept,
and the window's switches show the real state.

CAUTION: every registry access runs against a SCRATCH subtree
(Software\\SystemRepairTest\\SpeedV127) and a temporary backup file, so the
real desktop settings are never touched."""
import json
import os
import shutil
import sys
import tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import winreg
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

SCRATCH = r"Software\SystemRepairTest\SpeedV127"
HKCU = winreg.HKEY_CURRENT_USER
tmp = tempfile.mkdtemp()
BACKUP = os.path.join(tmp, "speed_backup.json")

def wipe(path):
    try:
        with winreg.OpenKey(HKCU, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    wipe(path + "\\" + winreg.EnumKey(k, 0))
                except OSError:
                    break
        winreg.DeleteKey(HKCU, path)
    except OSError:
        pass

def read(item, value_name):
    for hive, sub, name, *_ in item["keys"]:
        if name == value_name:
            return sr._speed_read(hive, sub, name, sr._reg_hive)

def put(item, value_name, value):
    for hive, sub, name, *_ in item["keys"]:
        if name == value_name:
            sr._speed_write(hive, sub, name, value, sr._reg_hive)

def state(item):
    return [sr._speed_read(h, s, n, sr._reg_hive) for h, s, n, *_ in item["keys"]]

# ---- 1: the data covers the settings of the original script ------------------
names = {k[2]: k for item in sr.SPEED_TOGGLES for k in item["keys"]}
check(set(names) == {"VisualFXSetting", "UserPreferencesMask", "MinAnimate", "TaskbarAnimations",
                     "ListviewShadow", "ListviewAlphaSelect", "EnableAeroPeek", "EnableTransparency",
                     "MenuShowDelay", "GameDVR_Enabled", "AppCaptureEnabled",
                     "IsDynamicSearchBoxEnabled"}, "the panel has exactly the 12 expected settings")
bloat = {k[2] for item in sr.BLOAT_TOGGLES for k in item["keys"]}
check({"SilentInstalledAppsEnabled", "SystemPaneSuggestionsEnabled", "SoftLandingEnabled",
       "SubscribedContent-338388Enabled", "SubscribedContent-338389Enabled"} <= bloat,
      "the 5 suggestion settings are in the Debloat panel")
check(not set(names) & bloat, "no setting is in both panels")
check(all(k[0] == "HKCU" for k in names.values()), "only settings of the current user are changed")

real_toggles, real_path = sr.SPEED_TOGGLES, sr._speed_backup_path
sr.SPEED_TOGGLES = [dict(i, keys=[(h, SCRATCH + "\\" + s, *rest) for h, s, *rest in i["keys"]])
                    for i in real_toggles]
sr._speed_backup_path = lambda: BACKUP
by_id = {i["id"]: i for i in sr.SPEED_TOGGLES}
anim, menus = by_id["speed_animations"], by_id["speed_menus"]
shown = []
sr.messagebox.showwarning = lambda *a, **k: shown.append(a)
wipe(SCRATCH)
try:
    # ---- 2: exact undo, for every type and for absent values ------------------
    put(anim, "UserPreferencesMask", [winreg.REG_BINARY, "9e3e078012000000"])
    put(anim, "MinAnimate", [winreg.REG_SZ, "1"])
    put(anim, "TaskbarAnimations", [winreg.REG_DWORD, 1])
    before = state(anim)
    check(not sr._speed_toggle_applied(anim), "the original state reads as off")
    sr._apply_speed_toggle(anim, True)
    check(sr._speed_toggle_applied(anim), "after switching on it reads as on")
    check(read(anim, "UserPreferencesMask") == [winreg.REG_BINARY, "9012038010000000"],
          "the binary value is written as REG_BINARY")
    check(read(anim, "MinAnimate") == [winreg.REG_SZ, "0"], "the text value is written as REG_SZ")
    sr._apply_speed_toggle(anim, True)
    sr._apply_speed_toggle(anim, False)
    check(state(anim) == before, "undo restores every original, also after switching on twice")
    check(before.count(None) == 4 and state(anim).count(None) == 4, "values that did not exist are removed again")
    check(sr._load_speed_backup() == {}, "the saved originals are forgotten after the undo")

    # ---- 3: an already faster menu delay is kept ------------------------------
    for original, after in (("0", "0"), ("400", "50"), ("junk", "50")):
        put(menus, "MenuShowDelay", [winreg.REG_SZ, original])
        check(sr._speed_toggle_applied(menus) == (original == "0"), f"delay {original}: state is right")
        sr._apply_speed_toggle(menus, True)
        check(read(menus, "MenuShowDelay")[1] == after, f"delay {original} becomes {after}")
        sr._apply_speed_toggle(menus, False)
        check(read(menus, "MenuShowDelay")[1] == original, f"and back to {original}")

    # ---- 4: already on before the app touched it -> off gives the default ------
    put(menus, "MenuShowDelay", [winreg.REG_SZ, "50"])
    sr._apply_speed_toggle(menus, False)
    check(read(menus, "MenuShowDelay") == [winreg.REG_SZ, "400"], "without a saved original: Windows default")

    # ---- 5: no saved originals -> no change ------------------------------------
    before = state(anim)
    for label, setup in (("unwritable", lambda: setattr(sr, "_speed_backup_path",
                                                      lambda: os.path.join(tmp, "missing", "x.json"))),
                         ("damaged", lambda: open(BACKUP, "w").write("{broken"))):
        setup()
        try:
            sr._apply_speed_toggle(anim, True)
            raised = False
        except (OSError, ValueError):
            raised = True
        check(raised and state(anim) == before, f"{label} backup file: an error and nothing is changed")
        sr._speed_backup_path = lambda: BACKUP
    os.remove(BACKUP)

    # ---- 6: the window ----------------------------------------------------------
    put(menus, "MenuShowDelay", [winreg.REG_SZ, "0"])
    originals = {i["id"]: state(i) for i in sr.SPEED_TOGGLES}
    app = sr.RepairApp()
    app.withdraw()
    app.speed_btn.invoke()
    win = [w for w in app.winfo_children() if isinstance(w, sr.tk.Toplevel)][0]
    check(win.title() == sr.tr("speed_title", "en"), "the button opens the window")
    check([k for k, v in app._speed_vars.items() if v.get()] == ["speed_menus"],
          "only the already fast menu delay is shown as on")
    check({i["id"]: state(i) for i in sr.SPEED_TOGGLES} == originals and not os.path.exists(BACKUP),
          "opening the window changes nothing")
    app._speed_apply_all()
    check(all(v.get() for v in app._speed_vars.values()), "turn all on")
    check(all(l["text"] == sr.tr("speed_status_on", "en") for l in app._speed_status_labels.values()),
          "every status label says on")
    check("speed_menus" not in json.load(open(BACKUP, encoding="utf-8")), "an item that was already on is not touched")
    app._speed_undo_all()
    check({i["id"]: state(i) for i in sr.SPEED_TOGGLES} == originals, "put my settings back restores everything")
    app._speed_vars["speed_transparency"].set(True)
    app._speed_change([by_id["speed_transparency"]], True)
    check(app._speed_status_labels["speed_transparency"]["text"] == sr.tr("speed_status_on", "en"), "one switch works")
    app._speed_change([by_id["speed_transparency"]], False)
    check(not shown, "no warnings so far")
    open(BACKUP, "w").write("{broken")
    app._speed_change([anim], True)
    check(len(shown) == 1 and not app._speed_vars["speed_animations"].get(),
          "a failure shows a warning and the switch shows the real state")
    app._speed_undo_all()
    check(len(shown) == 2, "undo with a damaged backup file warns too")
    opened = []
    real_start = os.startfile
    os.startfile = opened.append
    app._open_startup_apps()
    os.startfile = real_start
    check(opened == ["ms-settings:startupapps"], "the Startup apps button opens the Settings page")
    app.lang = "nl"
    app.retranslate()
    check(app.speed_btn["text"] == sr.tr("btn_speed", "nl"), "the button follows the language")
    # the header fits in every language, also at the smallest window size
    app.deiconify()
    app.geometry("%dx%d" % app.minsize())
    app.selected_count = len(sr.STEPS)
    app.current_step = len(sr.STEPS) - 1
    for code in ("en", "nl", "fr", "de"):
        app.lang = code
        app.retranslate()
        widest = max(sr.STEPS, key=lambda st: len(app.t("name_" + st["id"])))
        app._current_step_disp = app.t("name_" + widest["id"])
        app.step_label.config(text=app._step_status_text(100))
        app.update()
        cut = [w["text"] for w in (app.info_btn, app.debloat_btn, app.speed_btn, app.step_label, app.title_lbl)
               if w.winfo_width() < w.winfo_reqwidth()]
        check(not cut, f"nothing in the header is cut off ({code}) {cut}")
    app.destroy()
finally:
    sr.SPEED_TOGGLES, sr._speed_backup_path = real_toggles, real_path
    wipe(SCRATCH)
    try:
        winreg.DeleteKey(HKCU, r"Software\SystemRepairTest")
    except OSError:
        pass
    shutil.rmtree(tmp, ignore_errors=True)

# ---- 7: translations -----------------------------------------------------------
keys = [k for k in sr.TR if "speed" in k] + ["btn_startup_apps"]
check(len(keys) >= 18, f"all panel texts exist ({len(keys)})")
for key in keys:
    check(all(sr.TR[key].get(c, "").strip() for c in ("en", "nl", "fr", "de")), f"{key} has all 4 languages")
for c in ("en", "nl", "fr", "de"):
    check(sr.tr("btn_speed", c).split()[1] in sr.tr("info_body", c), f"the Info panel mentions the button ({c})")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
