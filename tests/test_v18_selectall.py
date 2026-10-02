"""Tests for the Select all / Select none header buttons (added to reduce
clicks for a user who only ever runs one repair option).
CAUTION: monkeypatches sr.messagebox.* so it NEVER pops a real dialog."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

# stub out every dialog the confirm/warn handlers could pop
showinfo_calls = []
askyesnocancel_answer = [True]   # default: "Yes" (standard WU reset)
sr.messagebox.showinfo = lambda *a, **k: showinfo_calls.append(a)
sr.messagebox.askyesnocancel = lambda *a, **k: askyesnocancel_answer[0]

try:
    app = sr.RepairApp()
    app.withdraw()

    def index_of(step_id):
        return [s["id"] for s in sr.STEPS].index(step_id)

    # ---- Select none: every var goes False, regardless of "default" ----
    app._deselect_all()
    check(all(not v.get() for v in app.step_vars), "deselect_all clears every step")

    # ---- Select all: every var goes True ----
    showinfo_calls.clear()
    askyesnocancel_answer[0] = True     # WU reset: user picks "standard"
    app._select_all()
    check(all(v.get() for v in app.step_vars), "select_all ticks every step")

    # ---- Select all must still surface the same confirmations a manual
    # click would have shown (slow-step warning, WU reset, search fix,
    # Defender quick scan) ----
    slow_ids = [s["id"] for s in sr.STEPS if s.get("slow")]
    check(len(slow_ids) >= 1, "at least one slow step exists to test against")
    # showinfo-based confirms: one per slow step + search fix + Defender
    # (WU reset uses askyesnocancel instead, so it isn't counted here)
    expected_showinfo = len(slow_ids) + 2
    check(len(showinfo_calls) == expected_showinfo,
          f"showinfo popped once per slow step + once for search fix + once "
          f"for Defender ({len(showinfo_calls)} calls, expected {expected_showinfo})")

    # ---- WU reset "Cancel" during select_all must untick WU reset again,
    # exactly like a manual click would, not silently leave it on ----
    app._deselect_all()
    askyesnocancel_answer[0] = None     # simulate pressing "Cancel"
    app._select_all()
    wu_var = app.step_vars[index_of("wureset")]
    check(wu_var.get() is False,
          "select_all + WU-reset Cancel leaves WU reset unticked")
    others_on = all(v.get() for i, v in enumerate(app.step_vars)
                    if sr.STEPS[i]["id"] != "wureset")
    check(others_on, "every other step is still ticked after a WU-reset cancel")

    app.destroy()
except Exception as exc:
    import traceback
    traceback.print_exc()
    check(False, f"no exception ({exc})")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
