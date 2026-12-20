"""Tests for the v1.25 Diagnostics extension: failed Windows updates, read from
CBS.log and the rotated CbsPersist_*.log files, with the missing language files
behind error 0x800f081f. Uses a throwaway fake Windows folder; the log lines
are real-format lines from a 0x800f081f failure (December 2026 update)."""
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root, wherever this repo is cloned
import system_repair as sr

ok = True
def check(cond, label):
    global ok
    print(("PASS  " if cond else "FAIL  ") + label)
    ok = ok and cond

NOW = datetime(2026, 12, 12, 12, 0, 0)
DAY = NOW.strftime("%Y-%m-%d")

FAIL_LINES = [
    f"{DAY} 08:31:37, Info                  CBS    Exec: Not able to find \\\\?\\C:\\WINDOWS\\SoftwareDistribution\\Download\\x\\metadata\\Windows11.0-KB5143579-x64\\WinSxS\\Manifests\\wow64_microsoft-windows-wusa.resources",
    f"{DAY} 08:31:38, Error                 SXS    Could not find Microsoft-Windows-IPMIPROVIDER.Resources, version 10.0.26100.1, arch Host=amd64 Guest=x86, culture [l:5]'en-GB', nonSxS, pkt {{l:8 b:31bf3856ad364e35}} in package: 800f081f [Error,Facility=(000f),Code=2079 (0x081f)]",
    f"{DAY} 08:31:38, Error                 SXS    Could not find Microsoft-Windows-International-NLSBuild.Resources, version 10.0.26100.1, arch amd64, culture [l:5]'en-GB', nonSxS, pkt {{l:8 b:31bf3856ad364e35}} in package: 800f081f",
    f"{DAY} 08:31:38, Error                 SXS    Could not find Windows-ID-Connected-Account-Provider-WLIDCli.Resources, version 10.0.26100.1, arch amd64, culture [l:5]'en-GB', nonSxS, pkt {{l:8 b:31bf3856ad364e35}} in package: 800f081f",
    f"{DAY} 08:31:38, Error                 SXS    Could not find Microsoft-Windows-WUSA.Resources, version 10.0.26100.1, arch Host=amd64 Guest=x86, culture [l:5]'en-GB', nonSxS, pkt {{l:8 b:31bf3856ad364e35}} in package: 800f081f",
    f"{DAY} 08:31:38, Error                 SXS    Could not find Microsoft-Windows-Foo.Resources, version 10.0.26100.1, arch amd64, culture [l:5]'en-GB', nonSxS, in package: 800f081f",
    f"{DAY} 08:31:38, Info                  CBS    Failed to resolve execution chain. [HRESULT = 0x800f081f - CBS_E_SOURCE_MISSING]",
    f"{DAY} 08:31:44, Info                  CBS    Exec: Processing complete.  Session: 31296010_2026481007, Package: Package_for_RollupFix~31bf3856ad364e35~amd64~~26100.1742.1.10, Identifier: KB5043080 [HRESULT = 0x800f081f - CBS_E_SOURCE_MISSING]",
    f"{DAY} 08:31:44, Error                 CBS    Failed to perform operation.  [HRESULT = 0x800f081f - CBS_E_SOURCE_MISSING]",
]
OK_LINES = [
    f"{DAY} 07:00:00, Info                  CBS    Exec: Processing complete.  Session: 1_1, Package: Package_for_DotNetRollup~31bf3856ad364e35~amd64~~10.0.1.1, Identifier: KB5000001 [HRESULT = 0x00000000 - S_OK]",
    f"{DAY} 07:00:01, Info                  CBS    Exec: Processing complete.  Session: 1_2, Package: Package_for_RollupFix~x, Identifier: KB5000002 [HRESULT = 0x00000bc2 - ERROR_SUCCESS_REBOOT_REQUIRED]",
]

def make_windir(cbs_lines=(), persist=None, persist_age_days=0):
    root = tempfile.mkdtemp()
    d = os.path.join(root, "Logs", "CBS")
    os.makedirs(d)
    with open(os.path.join(d, "CBS.log"), "w", encoding="utf-8") as f:
        f.write("\r\n".join(cbs_lines) + "\r\n")
    if persist is not None:
        p = os.path.join(d, "CbsPersist_20261212080202.log")
        with open(p, "w", encoding="utf-8") as f:
            f.write("\r\n".join(persist) + "\r\n")
        t = (NOW - timedelta(days=persist_age_days)).timestamp()
        os.utime(p, (t, t))
    return root

def diag(windir, sys_lang="en-US"):
    logs = []
    out, rc = sr.run_diagnostics(logs.append, lambda p: None, windir=windir, now=NOW,
                                 sys_lang=sys_lang)
    return out, rc, logs

def summary(out):
    return sr.build_summary([{"id": "diag", "step": "Diagnostics", "output": out, "rc": 0}])[0]

made = []

# ---- 1: the failure sits in a rotated CbsPersist log (the real-world case) --
w = make_windir(OK_LINES, persist=FAIL_LINES); made.append(w)
out, rc, logs = diag(w)
check(rc == 0, "diagnostics stays read-only and returns rc 0")
check("UpdateFail=0x800f081f@" + DAY in out, f"the rotated log's failure is found ({out})")
check("MissingLang=en-GB" in out, "the missing language is identified as en-GB")
text = "\n".join(logs)
check("Microsoft-Windows-IPMIPROVIDER.Resources" in text and "and 1 more" in text,
      "the log lists the missing components (first four, then a count)")
check("Language & region" in text and "Fix problems using Windows Update" in text,
      "the log gives the plain fix")
s = summary(out)
check("Windows update FAILED to install on " + DAY + " (error 0x800f081f)" in s, "the summary reports the failed update")
check("English (United Kingdom) [en-GB]" in s, "the summary names the language in words")
check("100% CLEAN" not in s, "a failed update breaks the clean verdict")

# ---- 2: the same failure in the current CBS.log -----------------------------
w = make_windir(FAIL_LINES); made.append(w)
out, _, _ = diag(w)
check("UpdateFail=0x800f081f" in out and "MissingLang=en-GB" in out, "a failure in CBS.log itself is found too")

# ---- 3: successful and reboot-pending installs are not failures -------------
w = make_windir(OK_LINES, persist=OK_LINES); made.append(w)
out, _, logs = diag(w)
check("UpdateFail" not in out, "S_OK and 0x00000bc2 (reboot required) are not reported as failures")
check(any("No failed Windows update installs" in l for l in logs), "and the log says so")
check("100% CLEAN" in summary(out), "a clean log still gives a clean verdict")

# ---- 4: too old -> ignored --------------------------------------------------
old = [l.replace(DAY, (NOW - timedelta(days=45)).strftime("%Y-%m-%d")) for l in FAIL_LINES]
w = make_windir(OK_LINES, persist=old, persist_age_days=45); made.append(w)
out, _, _ = diag(w)
check("UpdateFail" not in out, "failures older than 30 days are not reported")

# ---- 5: another error code, no language files -> generic advice ------------
other = [FAIL_LINES[-2].replace("0x800f081f - CBS_E_SOURCE_MISSING", "0x800f0922 - CBS_E_INSTALLERS_FAILED")]
w = make_windir(other); made.append(w)
out, _, logs = diag(w)
check("UpdateFail=0x800f0922" in out and "MissingLang" not in out, "other error codes are reported without a language")
check(any("Retry the update" in l for l in logs), "with the generic retry/repair advice")

# ---- 6: no CBS folder at all -------------------------------------------------
w = tempfile.mkdtemp(); made.append(w)
out, rc, _ = diag(w)
check(rc == 0 and "UpdateFail" not in out, "a missing CBS folder is handled quietly")

# ---- 7: the final dialog gives the advice in the UI language ---------------
app = sr.RepairApp()
app.withdraw()
s = summary(diag(made[0])[0])
for lang in ("en", "nl", "fr", "de"):
    app.lang = lang
    hint = app._update_hint(s)
    check("English (United Kingdom) [en-GB]" in hint and hint != "", f"the dialog hint names the language ({lang})")
check(app._update_hint(summary("DIAG: CBS unrepairable=0; SetupDiag=none")) == "", "no hint without a failed update")
app.lang = "de"
h = app._update_hint(summary(diag(made[4])[0]))
check("0x800f0922" in h and "Fehler" in h, "the generic hint carries the error code, translated")
for key in ("hint_update_lang", "hint_update_failed", "tip_diag"):
    for lang in ("nl", "fr", "de"):
        check(sr.tr(key, lang) != sr.tr(key, "en"), f"{key} is translated in {lang}")

# ---- 8 (v1.26): base files gone -> in-place repair, not "add 80 languages" ---
def missing_line(comp, lang):
    return FAIL_LINES[3].replace("Windows-ID-Connected-Account-Provider-WLIDCli", comp).replace("en-GB", lang)

def lang_log(langs, comps=("Comp-A", "Comp-B")):
    return [missing_line(c, l) for l in langs for c in comps] + FAIL_LINES[-2:]

MANY = [a + "-" + b for a in ("aa", "bb", "cc", "dd", "ee", "ff", "gg", "hh")
        for b in ("AA", "BB", "CC", "DD", "EE", "FF", "GG", "HH", "II", "JJ")]
w = make_windir(OK_LINES, persist=lang_log(MANY)); made.append(w)
out, rc, logs = diag(w)
text = "\n".join(logs)
check(rc == 0 and "MissingBase=160/80" in out and "MissingLang" not in out, "80 languages: reported as missing base files")
check(sum("Missing source files" in l for l in logs) == 1, "the log has one short line, not one per language")
check("hh-JJ" not in text and "aa-AA" in text, "the log gives a few examples only")
check("add that language" not in text and "Fix problems using Windows Update" in text, "the log points to the in-place repair")
s = summary(out)
check("base files are missing (160 files in 80 language(s))" in s and "Add that language" not in s, "the summary says the same")
check("100% CLEAN" not in s, "missing base files break the clean verdict")
for lang in ("en", "nl", "fr", "de"):
    app.lang = lang
    h = app._update_hint(s)
    check(h == sr.tr("hint_update_base", lang).format(files="160", langs="80"), f"the dialog gives the repair advice ({lang})")
    check(lang == "en" or sr.tr("hint_update_base", lang) != sr.tr("hint_update_base", "en"), f"hint_update_base is translated ({lang})")

for langs, sys_lang, base in ((["en-GB", "nl-NL"], "en-US", False), (["en-GB", "nl-NL", "fr-FR"], "en-US", True),
                              (["en-US"], "en-US", True), (["nl-NL"], "nl-NL", True), (["en-GB"], "", False)):
    w = make_windir(lang_log(langs)); made.append(w)
    out, _, _ = diag(w, sys_lang)
    check(("MissingBase" in out) == base and ("MissingLang" in out) != base,
          f"{','.join(langs)} missing on a {sys_lang or 'unknown'} system -> {'base files' if base else 'add the language'}")
w = make_windir([missing_line("Comp-A", l) for l in MANY] + other); made.append(w)
out, _, _ = diag(w)
check("MissingBase" not in out, "another error code never gives the base-files advice")
check(sr.system_ui_language() == "" or "-" in sr.system_ui_language(), f"the system language is readable ({sr.system_ui_language()})")
app.destroy()

for d in made:
    shutil.rmtree(d, ignore_errors=True)
print("\nALL PASS" if ok else "\nSOME FAILURES")
sys.exit(0 if ok else 1)
