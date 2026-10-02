"""Tests for the v1.5 multi-language layer."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
from system_repair import TR, LANGUAGES, tr, STEPS, build_summary

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

LANGS = [code for _n, code in LANGUAGES]
check(LANGS == ["en", "nl", "fr", "de"], "4 languages, English first (default)")

# ---- completeness: every key present & non-empty in all 4 languages ------
missing = []
for key, entry in TR.items():
    for code in LANGS:
        if not entry.get(code, "").strip():
            missing.append(f"{key}/{code}")
check(not missing, "every TR key has all 4 languages")
if missing:
    print("   MISSING:", missing[:20])

# ---- every step id has a translated name --------------------------------
for st in STEPS:
    check(("name_" + st["id"]) in TR, f"name key exists for step '{st['id']}'")

# ---- keys the GUI code references must exist -----------------------------
needed = ["header_title", "ready", "lang_label", "steps_hdr", "current_hdr",
          "overall_hdr", "btn_start", "btn_again", "btn_quit", "btn_info",
          "footer_by", "status_step", "all_done", "select_one", "report_saved",
          "report_error", "postponed", "reboot_title", "result_clean",
          "result_issues", "reboot_report", "reboot_q", "slow_warn",
          "wu_confirm", "search_confirm", "info_title", "info_body"]
for k in needed:
    check(k in TR, f"GUI-referenced key present: {k}")

# ---- placeholder formatting ---------------------------------------------
for code in LANGS:
    s = tr("status_step", code, n=3, total=11, name="XYZ")
    check("3" in s and "11" in s and "XYZ" in s and "{" not in s,
          f"status_step formats ({code})")
    w = tr("slow_warn", code, name="CHKDSK")
    check("CHKDSK" in w and "{" not in w, f"slow_warn formats ({code})")
    r = tr("report_saved", code, path="C:\\x.txt")
    check("C:\\x.txt" in r, f"report_saved formats ({code})")

# ---- fallbacks -----------------------------------------------------------
check(tr("header_title", "zz") == tr("header_title", "en"),
      "unknown language falls back to English")
check(tr("no_such_key_xyz", "en") == "no_such_key_xyz",
      "unknown key falls back to the key name")
check(tr("btn_quit", "fr") == "Quitter", "spot-check FR translation")
check(tr("btn_quit", "de") == "Beenden", "spot-check DE translation")
check(tr("btn_quit", "nl") == "Afsluiten", "spot-check NL translation")

# ---- Info body is substantial in every language --------------------------
for code in LANGS:
    body = tr("info_body", code)
    check(len(body) > 600 and "DISM" in body, f"info_body present & detailed ({code})")

# ---- regression: build_summary is still ENGLISH (feeds report + detection)
sm, needs_reboot = build_summary([{"id": "flushdns", "step": "x", "output": "ok", "rc": 0},
                    {"id": "sfc", "step": "x",
                     "output": "did not find any integrity violations", "rc": 0}])
check("SUMMARY OF FINDINGS" in sm, "summary header still English")
check("100% CLEAN" in sm, "clean verdict still English (detection depends on it)")
check("no integrity violations found" in sm, "SFC line still English")
check(needs_reboot is False, "flushdns+clean SFC never need a reboot")

# ---- no accidental duplicate keys / obvious copy errors ------------------
# FR and DE step names should differ from EN for a few we can eyeball
check(tr("name_flushdns", "fr") != tr("name_flushdns", "en"), "FR name differs from EN")
check(tr("name_flushdns", "de") != tr("name_flushdns", "en"), "DE name differs from EN")

print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
