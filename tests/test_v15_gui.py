"""Headless smoke test: build the window hidden, switch every language,
open the Info panel, and exercise retranslate — catches widget-wiring errors."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

try:
    app = sr.RepairApp()
    app.withdraw()                     # keep it off-screen
    check(True, "app constructs without error")
    check(app.lang == "en", "default language is English")
    check(app.start_btn["text"] == sr.tr("btn_start", "en"), "start button text (en)")

    # switch through each language via the combobox handler
    for name, code in sr.LANGUAGES:
        app.lang_var.set(name)
        app._on_language_change()
        check(app.lang == code, f"language switched to {code}")
        check(app.title_lbl["text"] == sr.tr("header_title", code),
              f"header retranslated ({code})")
        check(app.step_checks[0]["text"] == sr.tr("name_analyze", code),
              f"step name retranslated ({code})")
        check(app.info_btn["text"] == sr.tr("btn_info", code),
              f"info button retranslated ({code})")

    # open the Info panel in the current language (Deutsch), then close it
    app.show_info()
    tops = [w for w in app.winfo_children() if isinstance(w, sr.tk.Toplevel)]
    check(len(tops) == 1, "Info panel opens as a Toplevel")
    tops[0].destroy()

    # language must be locked while running
    app.running = True
    app.lang_var.set("English")
    app._on_language_change()
    check(app.lang == "de", "language change ignored during a run")
    app.running = False

    app.destroy()
except Exception as exc:
    import traceback
    traceback.print_exc()
    check(False, f"no exception ({exc})")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
