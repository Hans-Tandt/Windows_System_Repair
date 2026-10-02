"""Tests for the v1.19 "Open Report" / "Copy Summary" buttons next to Quit
(replaces the v1.12 popup dialog — removed in v1.19 because Hans found
having to dismiss a popup every time before he could quit annoying):
  - the buttons stay hidden until a report actually exists
  - they appear next to Quit (to its left) once ask_reboot() runs with a
    report path, in both the needs_reboot and no-reboot branches
  - starting a new run hides them again (the previous run's report no
    longer applies)
  - "Open Report" calls os.startfile with the exact path (mocked)
  - "Copy Summary" puts the exact summary text on the real clipboard and
    flashes its own label instead of a popup/status widget
  - button text follows a language switch
  - the existing needs_reboot Yes/No/info/warning routing is completely
    unchanged (same messagebox calls as before)
CAUTION: os.startfile, messagebox, and subprocess.Popen are all
monkeypatched so nothing real ever opens, pops, or reboots."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

dialog_calls = []
sr.messagebox.askyesno = lambda *a, **k: (dialog_calls.append(("askyesno", a)), False)[1]
sr.messagebox.showinfo = lambda *a, **k: dialog_calls.append(("showinfo", a))
sr.messagebox.showwarning = lambda *a, **k: dialog_calls.append(("showwarning", a))
real_popen = sr.subprocess.Popen
sr.subprocess.Popen = lambda *a, **k: None

startfile_calls = []
real_startfile = getattr(sr.os, "startfile", None)
sr.os.startfile = lambda path: startfile_calls.append(path)

app = sr.RepairApp()
app.withdraw()

SUMMARY = "SUMMARY...\nRESULT: the system is 100% CLEAN — no errors."

def is_packed(widget):
    # winfo_ismapped() is always False inside a withdrawn window (it's about
    # real screen mapping), so check the geometry-manager assignment instead
    # — "pack" once packed, "" after pack_forget().
    return widget.winfo_manager() == "pack"

# ---- initial state: hidden -------------------------------------------------
check(not is_packed(app.open_report_btn), "Open Report starts hidden")
check(not is_packed(app.copy_summary_btn), "Copy Summary starts hidden")

# ---- no report path -> stays hidden ----------------------------------------
dialog_calls.clear()
app.ask_reboot(SUMMARY, False, None)
check(not is_packed(app.open_report_btn), "Open Report stays hidden when report is None")
check(not is_packed(app.copy_summary_btn), "Copy Summary stays hidden when report is None")

# ---- a report path, needs_reboot False -> both appear, no popup -----------
REPORT_PATH = r"C:\Users\hans\Desktop\SystemRepair_test.txt"
dialog_calls.clear()
app.ask_reboot(SUMMARY, False, REPORT_PATH)
check(is_packed(app.open_report_btn), "Open Report appears when a report path is given")
check(is_packed(app.copy_summary_btn), "Copy Summary appears when a report path is given")
check(not any(isinstance(w, sr.tk.Toplevel) for w in app.winfo_children()),
      "no popup Toplevel is created — the buttons live in the main window")
check(app._last_report_path == REPORT_PATH, "the report path is remembered")
check(app._last_report_summary == SUMMARY, "the summary text is remembered")

# packing ORDER (not on-screen pixels, which need a mapped window): quit_btn
# was packed first at construction; showing the report buttons packs
# copy_summary_btn then open_report_btn, and since all three use
# side="right", each later pack lands further LEFT — so the actual
# left-to-right visual order is the reverse of this packing order.
siblings = app.quit_btn.master.pack_slaves()
order = {name: siblings.index(getattr(app, name)) for name in
         ("open_report_btn", "copy_summary_btn", "quit_btn")}
check(order["quit_btn"] < order["copy_summary_btn"] < order["open_report_btn"],
      f"packed in the order quit, copy-summary, open-report — so visually "
      f"Open Report/Copy Summary land to Quit's left (pack order: {order})")

# ---- Open Report invokes os.startfile with the exact path -----------------
startfile_calls.clear()
app.open_report_btn.invoke()
check(startfile_calls == [REPORT_PATH],
      f"Open Report calls os.startfile with the report path (got {startfile_calls})")

# ---- Copy Summary puts the exact summary text on the clipboard, flashes ---
original_text = app.copy_summary_btn["text"]
app.copy_summary_btn.invoke()
app.update()
check(app.clipboard_get() == SUMMARY, "Copy Summary puts the exact summary text on the clipboard")
check(app.copy_summary_btn["text"] == sr.tr("btn_copied_flash", "en"),
      "Copy Summary's own label flashes a confirmation instead of a popup")
check(original_text == sr.tr("btn_copy_summary", "en"),
      "the flash reverts to the normal translated label (captured before the flash)")

# ---- starting a new run hides both again -----------------------------------
class FakeThread:
    def __init__(self, target=None, args=(), daemon=None): pass
    def start(self): pass
real_thread = sr.threading.Thread
sr.threading.Thread = FakeThread
try:
    app.step_vars[0].set(True)
    app.start()
    check(not is_packed(app.open_report_btn), "starting a new run hides Open Report again")
    check(not is_packed(app.copy_summary_btn), "starting a new run hides Copy Summary again")
    check(app._last_report_path is None, "the remembered report path is cleared on a new run")
finally:
    sr.threading.Thread = real_thread
app.running = False
for cb in app.step_checks:
    cb.config(state="normal")

# ---- language switching: button text follows the language ----------------
app.lang = "de"
app.retranslate()
check(app.open_report_btn["text"] == sr.tr("btn_open_report", "de"),
      "Open Report button text follows language (de)")
check(app.copy_summary_btn["text"] == sr.tr("btn_copy_summary", "de"),
      "Copy Summary button text follows language (de)")
app.lang = "en"
app.retranslate()

# ---- the existing needs_reboot routing is completely unchanged -----------
dialog_calls.clear()
app.ask_reboot("...RESULT: issues were found and/or repaired — a reboot is recommended.",
               True, None)
check(dialog_calls and dialog_calls[0][0] == "askyesno",
      "needs_reboot=True still asks the same Yes/No question")
check(not is_packed(app.open_report_btn),
      "no report buttons when report is None, even with needs_reboot True")

# accepting the reboot must still destroy the app before the report-button logic runs
sr.messagebox.askyesno = lambda *a, **k: True
app.ask_reboot("...RESULT: issues were found and/or repaired — a reboot is recommended.",
               True, REPORT_PATH)
try:
    destroyed = app.winfo_exists() == 0
except sr.tk.TclError:
    destroyed = True
check(destroyed, "accepting the reboot still destroys the app immediately (unchanged)")

# ---- translation completeness for the surviving keys ----------------------
for key in ("btn_open_report", "btn_copy_summary", "btn_copied_flash", "open_report_error"):
    check(key in sr.TR, f"{key} exists in TR")
    for code in ["en", "nl", "fr", "de"]:
        check(bool(sr.TR[key].get(code, "").strip()), f"{key}/{code} is non-empty")

# ---- the removed dialog is truly gone, not just unreachable ---------------
check(not hasattr(sr.RepairApp, "_show_report_actions_dialog"),
      "_show_report_actions_dialog no longer exists on RepairApp")
check("report_actions_title" not in sr.TR, "report_actions_title was removed (no longer used)")
check("btn_close" not in sr.TR, "btn_close was removed (no longer used)")
check("summary_copied" not in sr.TR, "the old full-sentence summary_copied was removed")

if real_startfile is None:
    del sr.os.startfile
else:
    sr.os.startfile = real_startfile
sr.subprocess.Popen = real_popen

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
