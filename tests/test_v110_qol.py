"""Tests for v1.10 quality-of-life additions:
  - "Recommended defaults" button (resets every step to its STEPS default)
  - per-step hover tooltips (language-live text via tr())
CAUTION: constructs the real (withdrawn) window; messagebox is monkeypatched
so no real dialog pops."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

showinfo_calls = []
sr.messagebox.showinfo = lambda *a, **k: showinfo_calls.append(a)
sr.messagebox.askyesnocancel = lambda *a, **k: True   # WU reset -> "standard"

app = sr.RepairApp()
app.withdraw()

def index_of(step_id):
    return [s["id"] for s in sr.STEPS].index(step_id)

# ---- Recommended defaults: exactly matches STEPS' own "default" values ----
app._select_all()
check(all(v.get() for v in app.step_vars), "sanity: select_all ticked everything first")
showinfo_calls.clear()
app._apply_recommended_defaults()
expected_on = {"analyze", "cleanup", "restore", "flushdns", "tempfiles",
               "emptydirs", "startup_watch", "diag"}
expected_off = {"sfc", "chkdsk", "wureset", "search"}
actual_on = {s["id"] for s, v in zip(sr.STEPS, app.step_vars) if v.get()}
check(actual_on == expected_on,
      f"recommended defaults turns on exactly {expected_on} (got {actual_on})")
check(all(not app.step_vars[index_of(sid)].get() for sid in expected_off),
      "recommended defaults turns off SFC/CHKDSK/WU-reset/Search Fix")
check(not showinfo_calls,
      "no confirm/warn dialogs pop when defaults only ever turns OFF the gated steps")

# starting from all-off, defaults should turn the recommended ones back on
app._deselect_all()
app._apply_recommended_defaults()
actual_on2 = {s["id"] for s, v in zip(sr.STEPS, app.step_vars) if v.get()}
check(actual_on2 == expected_on, "recommended defaults works from an all-off starting state")

# defaults must exactly match each step's own "default" flag (no drift)
for step, var in zip(sr.STEPS, app.step_vars):
    check(var.get() == step.get("default", True),
          f"'{step['id']}' matches STEPS default after _apply_recommended_defaults")

# ---- button wiring: exists, translated, disabled during a run ------------
check(hasattr(app, "defaults_btn"), "defaults_btn widget exists")
check(app.defaults_btn["text"] == sr.tr("btn_recommended", "en"),
      "defaults button text matches translation (en)")
app.lang_var.set("Français")
app._on_language_change()
check(app.defaults_btn["text"] == sr.tr("btn_recommended", "fr"),
      "defaults button retranslates (fr)")
app.lang_var.set("English")
app._on_language_change()

class FakeThread:
    def __init__(self, target=None, args=(), daemon=None): pass
    def start(self): pass
real_thread = sr.threading.Thread
sr.threading.Thread = FakeThread
try:
    app.step_vars[0].set(True)
    app.start()
    check(str(app.defaults_btn["state"]) == "disabled",
          "defaults button disabled during a run")
finally:
    sr.threading.Thread = real_thread
app.running = False
app.defaults_btn.config(state="normal")   # undo for the rest of the test

# ---- tooltips: one per step, text pulled live via tr() --------------------
check(len(app.step_tooltips) == len(sr.STEPS), "one ToolTip per step checkbox")
for step, tip in zip(sr.STEPS, app.step_tooltips):
    txt_en = tip.text_func()
    check(txt_en == sr.tr("tip_" + step["id"], "en") and txt_en.strip() != "",
          f"tooltip text for '{step['id']}' matches tr() (en)")
app.lang = "de"
for step, tip in zip(sr.STEPS, app.step_tooltips):
    txt_de = tip.text_func()
    check(txt_de == sr.tr("tip_" + step["id"], "de"),
          f"tooltip text for '{step['id']}' follows language switch (de)")
app.lang = "en"

# every tip_* key must exist in all 4 languages (reuse the same completeness
# pattern as test_v15.py, scoped to just the new keys)
for step in sr.STEPS:
    key = "tip_" + step["id"]
    check(key in sr.TR, f"{key} exists in TR")
    for code in ["en", "nl", "fr", "de"]:
        check(bool(sr.TR[key].get(code, "").strip()), f"{key}/{code} is non-empty")

app.destroy()
print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
