# Session Notes — System Repair Assistant

**Date:** 2026-07-05 (session close)
**Author:** Hans Tandt (with Claude)
**Project:** Windows one-click repair tool (Python/tkinter → single .exe)
**Current version:** v1.27

This file is written to be a self-contained handoff: a fresh session with no
memory of this conversation should be able to read this document plus the
code and pick up exactly where things left off.

---

## 1. Project goal

Turn a manual, three-command Windows repair routine into a single-click
application with a graphical interface, live progress, a findings summary,
a saved report, and a reboot prompt. Build it into one standalone .exe.

Original manual routine:

    dism /online /cleanup-image /analyzecomponentstore
    DISM /online /cleanup-image /restorehealth
    sfc /scannow

---

## 2. Deliverables (all files belong in the same folder)

| File                          | Purpose                                                        |
|-------------------------------|-----------------------------------------------------------------|
| `system_repair.py`            | The application (v1.7). Single file, wrench icon embedded.    |
| `wrench.ico`                  | Multi-size icon for the .exe file itself (Explorer/taskbar).   |
| `build.bat`                   | One-click build script with pre-checks. Produces `dist\system_repair.exe`. |
| `SESSION_NOTES.md`            | This document.                                                 |
| `ROADMAP_v1.3_research.md`    | Deep-research findings behind the v1.3 update-repair features (Microsoft-sourced, dated 2026-07-03). |
| `dark_scrollbar.py`           | v1.15: standalone, reusable dark ttk-scrollbar module (NOT imported by `system_repair.py` — a separate deliverable for reuse in other apps). Two variants (classic + upgraded flat/no-arrows); run directly for a live preview. |
| `tests\test_v12_emptydirs.py` | Empty-folder cleanup (`clean_empty_dirs`): tw-*.tmp removal, non-empty folders/files left untouched, summary wording. Recreated 2026-07-05 — the original copy was lost to a mid-session scratchpad reset; a lesson in itself (see §6). |
| `tests\test_v14.py`           | Search-fix registry logic (scratch-key based, never touches real search settings). |
| `tests\test_v15.py`           | i18n completeness/fallback checks + build_summary-stays-English regression. |
| `tests\test_v15_gui.py`       | Headless GUI smoke test: constructs the window, switches all 4 languages, opens Info. |
| `tests\test_v16.py`           | needs_reboot matrix, `_prewarm_search`, and `ask_reboot` dialog-routing (messagebox/subprocess/taskkill all mocked). |
| `tests\test_v18_selectall.py` | Select all / Select none: bulk-tick/untick, and that select_all still pops every step's own confirm/warn dialog (WU reset, search fix, slow steps) instead of silently bypassing them. |
| `tests\test_v19_polish.py`    | v1.9 visual/animation polish: colour lerp math, dynamic header status text (step/total/name/live %), idle wrench "breathing" start/stop, and the amber->green clean-finish pulse settling correctly before breathing resumes. |
| `tests\test_v110_qol.py`      | v1.10 QoL: Recommended defaults matches STEPS' own defaults exactly (from both an all-on and all-off starting state, no drift, no stray confirm dialogs), the button retranslates and disables during a run, and every step has a non-empty, language-live tooltip in all 4 languages. |
| `tests\test_v111_defender.py` | v1.11 Defender quick scan: `_find_mpcmdrun()` version-folder resolution (against a throwaway temp dir, never the real path) and fallback; `run_defender_scan()`'s NOT_FOUND/DISABLED (both HRESULT forms)/success/failure outcomes with `_run_quiet` mocked; `build_summary()` treats NOT_FOUND/DISABLED as not-applicable (never spoils 100% CLEAN, never sets needs_reboot) while a genuine failure still counts; STEPS placement/default; and the confirm-dialog/tooltip GUI wiring. |
| `tests\test_v112_report_actions.py` | v1.12 Open Report / Copy Summary dialog: appears only when a report path is given and only when the app isn't destroyed by an accepted reboot; "Open Report" calls `os.startfile` with the exact path (mocked); "Copy Summary" puts the exact summary text on the real clipboard; button/title text follows a language switch; the existing needs_reboot Yes/No/info/warning routing is verified unchanged; translation completeness for all 6 new keys. |
| `tests\test_v114_wrench_photos.py` | v1.14 photo-based wrench (replaces the removed `test_wrench.py`/`test_v113_wrench_redesign.py`): every embedded frame decodes to a real `tk.PhotoImage`; frame-index cycling/wrapping while "running"; the idle-breathing/clean-finish-pulse border-glow settles on the exact colour with no visible jump; canvas-resize recentering; `start()` integration. |
| `tests\test_v116_search_cloud_fix.py` | v1.16 search-fix update: `SEARCH_FIX_KEYS` contains the 4 new cloud-content-search keys with the correct hive/subkey/value, the original 6 v1.4 keys are unchanged (additive, not a replacement), exactly 10 keys total, and `search_confirm`/`tip_search` mention cloud search in all 4 languages. |
| `tests\test_v117_debloat_panel.py` | v1.17 Bloatware Prevention panel: `BLOAT_TOGGLES` contains exactly the 5 researched keys with correct hive/subkey/value/greenlit-status; apply/revert against a scratch subtree (revert DELETES the value, doesn't guess an "on" number); a multi-key toggle reads as applied only when ALL its targets match; GUI wiring (button, live per-item checkbox state, "Apply all SAFE" only checks greenlit items, "Restore all" reverts everything); translation completeness for all 13 new keys × 4 languages. |
| `tests\test_v118_startup_watch.py` | v1.18 Startup Watch step: ISO-8601 duration parsing + friendly repeat strings; scheduled-task trigger detection (boot/logon/idle/daily, the "sneaky" repeating-one-time-trigger case, disabled triggers/tasks, malformed XML); `get_autostart_services()` against a scratch registry subtree (Start=0/2 included, 3/4 excluded); `get_autostart_scheduled_tasks()` with `_run_quiet` mocked; `run_startup_watch()`'s baseline-then-diff behavior across 4 simulated runs; `build_summary()` integration (new items break the clean verdict, baseline-only doesn't, needs_reboot never set); STEPS placement/default/translations. |
| `tests\test_v119_report_buttons.py` | v1.19 Open Report/Copy Summary buttons (replaces the removed `test_v112_report_actions.py`): hidden until a report exists; appear next to Quit (pack order proves the left-to-right layout) with no popup Toplevel; Open Report calls `os.startfile`, Copy Summary copies the exact text and flashes its own label; a new run hides both again; language switching; the needs_reboot routing is unchanged; confirms the old dialog/keys are actually gone, not just unreachable. |
| `tests\test_v120_search_service_restart.py` | v1.20 Windows Search SERVICE restart (not just the UI process): exact command order (stop wsearch → start wsearch → ~2s wait → taskkill both UI processes), the exact `net stop/start wsearch` command lines, progress milestones, log/summary wording, and that `restart=False` never touches the service at all. |
| `tests\test_v123_wrench_frames.py` | v1.23 3D wrench: the five embedded frame sets and their counts, every frame decodes with a transparent background and a solid body, one image item on the canvas, idle sway starts on the centre frame (no jump), spin cycles and wraps, parking/colour per stop colour, the gold-to-green crossfade, `start()` integration, and that the old vector drawing is gone. |
| `tests\test_v124_stop_button.py` | v1.24 Stop button: `RunControl` kills a real (harmless) child process and its tree, a command attached after Stop is killed at once, the Defender scanner is only killed by image name (command recorded, never run), the worker skips remaining steps, never cuts a settings step off half-way, never reports a stopped run as clean, window states (disabled idle, active during a run, 'Stopping…', reset after), confirm box, translations and Info panel in 4 languages. |
| `tests\test_v125_update_diag.py` | v1.25 failed-update diagnostics: a 0x800f081f failure in a rotated CbsPersist log and in CBS.log (real-format lines), missing en-GB language files named, S_OK and 0x00000bc2 not counted, failures older than 30 days ignored, other error codes get generic advice, missing CBS folder handled, dialog hint in EN/NL/FR/DE. Extended in v1.26 with the many-languages and system-language cases. |
| `tests\test_v127_speed_panel.py` | v1.27 Speed up window, against a scratch registry key and a temporary backup file: exact undo, failure cases, the window itself, the header fitting in 4 languages, translations. |
| `Thio-Background-App-Notifier-master\` | Reference-only: Hans-supplied AGPLv3 C#/.NET WinForms source (not part of this app, not built/shipped) for a separate startup-service/scheduled-task watcher tool — see the v1.17 session-notes entry for what's reusable (concepts only, not code, per AGPL) if this becomes a future feature. |

**Running the tests:** each file is standalone (`py tests\test_v16.py`, etc.)
and hardcodes `D:\Dev\Windows_System_Repair` on its `sys.path` — safe to run
from anywhere. None of them touch real Windows state: registry writes go to
scratch keys (cleaned up after), process kills / shutdown / dialogs are all
monkeypatched. Total across all six files: **~123 assertions**, all green
as of this session's last rebuild.

**Important:** earlier in this session, test files were written only to the
Claude Code scratchpad directory (session-temp, not part of the project) —
one file was silently lost when that scratchpad reset mid-session (see §5,
bug 4, and §6). All test files now live under this project's own `tests\`
folder instead, specifically so they survive into the next session. If a
future session writes new tests, save them here, not to any temp/scratchpad
path.

**Build:** double-click `build.bat`. It checks Python, the source file, the
icon, and PyInstaller (auto-installs it if missing), deletes any old exe in
`dist`, builds with the right flags, verifies the result, and always pauses
at the end. Equivalent manual command:

    py -m PyInstaller --onefile --noconsole --uac-admin --icon wrench.ico system_repair.py

---

## 3. Version history

> **Consolidated recap of this session's "v1.8" development arc (shipped as
> v1.8 → v1.12):** every one of this session's four tasks was framed by the
> user as "v1.8" work, but each was implemented in its own actual app
> version — v1.8 and v1.9/v1.10/v1.11 had already been consumed by earlier
> tasks in the same session by the time a later task's request text still
> said "v1.8", so each step was shipped under the next real version number
> instead, with the discrepancy called out explicitly in that step's own
> entry below. In order:
> 1. **v1.8 — Select all / Select none fix.** The two buttons already
>    existed from an earlier session but had a real bug: bulk-selecting
>    bypassed the WU Reset/Search Fix/slow-step confirmation dialogs a
>    manual click would always show. Fixed via a shared
>    `_trigger_step_confirm()` dispatch used by both paths.
> 2. **v1.9 — Visual & animation polish.** Wrench canvas grown 90→150px,
>    scale/speed retuned, a new idle "breathing" wobble and an amber→green
>    finish pulse; a `PANEL2` shade + border set the wrench box apart from
>    the step list; padding/fonts/scrollbar/percentage-label polish; the
>    header status line made dynamic (live step/total/name/percent, then
>    the final clean/issues headline).
> 3. **v1.10 — Steps-panel quality-of-life.** A "Recommended defaults"
>    button (reads `STEPS`' own defaults — never a separately hardcoded
>    list) alongside Select all/Select none; a dependency-free `ToolTip`
>    class giving every step a hover tooltip whose text is resolved live via
>    `tr()`, so it always matches the current language with no extra
>    retranslate wiring.
> 4. **v1.11 — Defender quick-scan step.** A twelfth step, OFF by default,
>    that locates `MpCmdRun.exe` dynamically (versioned Platform folder,
>    falling back to the fixed Program Files path) and runs
>    `-Scan -ScanType 1`; a disabled-Defender exit code (`0x800106BA`) and a
>    missing executable are both treated as "not applicable" rather than
>    failures, so neither spoils the 100%-CLEAN verdict, and the step never
>    sets `needs_reboot`.
> 5. **v1.12 — Post-run "Open Report" / "Copy Summary" + final consistency
>    pass.** A small themed popup after a run (when a report was saved)
>    with Open Report / Copy Summary / Close, added strictly *after* the
>    existing needs_reboot Yes/No/info/warning logic so that routing is
>    byte-for-byte unchanged; a final review confirmed the v1.9/v1.10 work
>    (dynamic header, tooltips, selection buttons, padding/fonts/wrench
>    tuning) still holds up correctly under a language switch and across all
>    run states.
>
> Across all five steps: zero new dependencies (still a single
> dependency-free `.py`), the EN-log/translated-UI boundary was never
> touched, and `needs_reboot` remained scoped to WU Reset alone throughout.
> Total test count: 177 assertions across the 6 pre-existing files
> (v1.2–v1.6/wrench) plus 6 (v1.8) + 13 (v1.9) + 106 (v1.10) + 44 (v1.11) +
> 45 (v1.12) from this session = **391 assertions across 11 files**, all
> green as of this session's last rebuild (counted from actual `py
> tests\...py` output, not estimated).

### v0 (first draft)
- Three steps (analyze / restorehealth / sfc), tkinter GUI, two progress
  bars, log window, summary, reboot Yes/No dialog.
- Self-elevation to Administrator via `ShellExecuteW("runas")` — DISM and
  SFC refuse to run without it. `--uac-admin` embeds the same request in
  the exe.
- Robust output decoding: SFC emits UTF-16-ish text with null bytes; the
  reader strips `\x00` and splits on CR *and* LF so DISM's carriage-return
  progress updates are caught live.

### v1.0 (theme + branding + layout fix)
- **Bug fixed — clipped buttons:** the log widget was packed before the
  button bar and absorbed all vertical space, pushing Start/Quit out of
  view. Fix: pack footer and button bar with `side="bottom"` FIRST, log
  last. Buttons can now never be clipped, at any window size.
- Professional dark theme: charcoal background, panel cards, amber accent
  `#f0a020`, big percentage readout (turns green at 100%), console-style log.
- Wrench logo drawn programmatically (PIL): amber double-open-end wrench.
  Embedded as base64 PNG inside the .py (app header + window/taskbar icon)
  so the app stays a single file; separate `wrench.ico` for the exe.
- Title bar and footer: "System Repair Assistant v1.0 — created by Hans Tandt".

### v1.1 (current — the "complete tool" release)
- **Step checkboxes** — all five steps selectable, all on by default;
  disabled while running; "Run again" re-enables them.
- **New step: component store cleanup** (`dism /startcomponentcleanup`),
  run conditionally: only when the analyze step recommends it (skipped with
  a log note when analyze says "No"; runs unconditionally if analyze wasn't
  selected or was ambiguous).
- **New step: `chkdsk C: /scan`** — online filesystem check, no reboot, no
  drive lock. Completes the trio: DISM (image), SFC (system files),
  CHKDSK (filesystem).
- **Report file** — summary + full log saved to
  `Desktop\SystemRepair_YYYY-MM-DD_HH-MM.txt` (falls back to the app folder
  if no Desktop). Path shown in the log and the final dialog.
- Percent parsing extended: chkdsk/SFC word forms
  ("35 percent" / "pour cent" / "procent") in addition to "35%".
- Verified: compiles clean; unit tests pass for percent extraction and for
  the summary logic (clean run and repaired run).

### v1.2 (current — step lights + empty-folder cleanup)
- **Per-step status lights** — a small canvas next to each checkbox:
  an amber turning circle (spinner, animated arc at ~14 fps) while that
  step runs, a green check mark when it finishes; the step's greyed text
  also turns amber while running and green when done. Lights reset on
  "Run again".
- **SFC and CHKDSK now OFF by default** (they dominate the runtime).
  Ticking either one pops an info box warning that the step can take much
  longer — duration grows with the size/speed of the hard drive.
- **New step (on by default): "Cleanup — Remove leftover empty Windows
  folders."** Targets the two known-safe locations:
  `C:\Windows\System32\config\systemprofile\AppData\Local\tw-*.tmp`
  (provtool.exe provisioning leftovers, often hundreds of them) and empty
  subfolders of `C:\Windows\Temp`. Deletion is **rmdir-only, bottom-up**:
  `os.rmdir` physically cannot remove a folder with any content, so the
  step can never touch a file or a non-empty folder. Kept/removed counts
  are logged and appear in the summary; removals do not spoil the
  "100% CLEAN" verdict.
- **Worker supports Python-native steps** — a step may define `"func"`
  (called with log/progress callbacks) instead of `"cmd"`; used by the
  empty-folder step.
- Verified: compiles clean; 17-assertion test on a fake directory tree
  (empty tw dirs removed incl. nested, non-empty kept, files untouched,
  non-tw folders ignored, counts and summary wording correct, defaults
  correct).

### v1.3 (current — the update-repair release)
Based on a deep-research pass over Microsoft's 2025/2026 documentation
(see `ROADMAP_v1.3_research.md`). Four new steps, ten total:
- **WU Reset (OFF by default)** — Microsoft's documented "if all else
  fails" Windows Update repair. Stops bits/wuauserv/cryptsvc, renames
  SoftwareDistribution (aggressive mode: also System32\catroot2) to
  reversible `.bak-<timestamp>` backups, restarts the services. Ticking
  the box pops a Yes/No/Cancel dialog: Yes = aggressive, No = standard,
  Cancel = untick (Microsoft: aggressive only after a standard reset
  failed). Guard: refuses to run when WinSxS\pending.xml exists (servicing
  reboot pending). If SoftwareDistribution itself is locked, falls back to
  renaming its DataStore and Download subfolders. Never touches service
  ACLs (`sc sdset`) — Microsoft warns against automating that. Running it
  makes the final dialog recommend a reboot.
- **Flush DNS (ON)** — `ipconfig /flushdns`.
- **Temp-file cleanup (ON)** — deletes contents of %TEMP% and
  C:\Windows\Temp; clears read-only attributes, skips locked files, and
  protects sys._MEIPASS (the folder PyInstaller unpacked the running exe
  into!). Reports items deleted / MB freed / skipped.
- **Diagnostics (ON, read-only)** — reads SetupDiag's auto-written
  failed-upgrade results (%WinDir%\Logs\SetupDiag\SetupDiagResults.xml,
  parsed for ProfileName/FailureDetails) and scans the last 4 MB of
  CBS.log for "[SR] Cannot repair member file" entries; findings appear
  in log, summary and report. CBS "cannot repair" count > 0 breaks the
  100%-CLEAN verdict.
- Window grown to 800x850 (min 720x700) for ten step rows.
- Bug fixed during testing: top-level read-only temp files weren't
  deleted (chmod-retry only existed for nested files) — extracted
  `_unlink_force()` used on both paths.
- Verified: compiles clean; 27-assertion v1.3 suite (locked-file skip via
  a real open handle, read-only deletion, pending.xml guard, fake-windir
  diagnostics with SetupDiag XML + CBS.log, summary branches, defaults,
  step order) + 17-assertion v1.2 regression suite — all pass.

### v1.4 (current — the "fix the blank search box" release)
Prompted by Hans's actual symptom: typing in the Win11 search bar shows a
blank white pane for ~15-20 s, then it fills in. He had an old Microsoft
`ResetWindowsSearchBox.ps1` (2019) that didn't help. Research (WebSearch +
WebFetch, multiple corroborating sources) established:
- **Root cause:** the Win11 search pane loads web content — Bing/web
  suggestions + "Search Highlights" — via Edge WebView2, and BLOCKS on it.
  Slow web content = blank white pane for 15-20 s until it times out and
  local results render.
- **Why the 2019 script fails here:** it only clears the search app cache
  and kills searchapp/searchui — a fix for a *permanently dead* box, not
  the *blank/slow* symptom, and it targets pre-Win11 process names (the
  process is now SearchHost.exe).
- **The real fix:** turn the web content off so the pane renders locally.

New step **"Search Fix — Repair the blank / slow search box" (OFF by
default, opt-in)**:
- Sets these policy DWORDs (records each previous value in the log/report
  for undo): HKLM+HKCU `...\Policies\...\Explorer\DisableSearchBoxSuggestions=1`;
  HKLM `...\Windows Search\ConnectedSearchUseWeb=0` and
  `EnableDynamicContentInWSB=0`; HKCU
  `...\SearchSettings\IsDynamicSearchBoxEnabled=0` and
  `...\Search\BingSearchEnabled=0`.
- Writes via the native `winreg` module (guarded import so the file still
  loads on Linux). Idempotent — only writes values that differ.
- Restarts SearchHost.exe / SearchApp.exe (Windows relaunches them); applies
  immediately, NO reboot.
- Ticking the box shows an info dialog explaining the trade-off (Start
  search stops showing Bing/web results — most people prefer this) and that
  it's reversible.
- Does NOT spoil the 100%-CLEAN verdict (it's an applied fix, not a problem).
- Trade-off is Hans's to keep or revert; the report lists the old values.
- Verified: 15-assertion v1.4 suite run against a SCRATCH registry key
  (HKCU\Software\SystemRepairTest) so real search settings are never touched
  during testing — write, old-value read, idempotency, summary branches,
  defaults, step order; scratch key deleted afterward (confirmed no residue).

### v1.5 (current — multi-language + Info panel)
- **Multi-language UI**: English (default) + Nederlands / Français / Deutsch.
  A `TR` dict (key -> {en,nl,fr,de}) plus `tr(key, lang, **fmt)` helper with
  English fallback then key fallback. Language picker (ttk.Combobox) top-right
  in the header; `_on_language_change` -> `retranslate()` re-applies every
  interface string live. Language is LOCKED (combobox disabled) during a run
  and re-enabled at finish/postpone.
- **Info button** (bottom bar, next to Start): opens a themed scrollable
  Toplevel with a plain-language "what this app does / is it safe / how to
  use it" explanation, translated in all 4 languages (`info_body`).
- **Translation boundary (deliberate):** translated = header, step names,
  all labels/buttons, every confirm/warn dialog, the Info panel, the final
  result headline + reboot prompt. NOT translated = the live results log and
  `build_summary` output, because the log is interleaved with Windows'
  DISM/SFC/CHKDSK output (printed in the OS language, outside our control),
  so a half-translated log reads worse. Keeping build_summary English also
  keeps the clean/issues detection (`"100% CLEAN" in summary`) and the saved
  report stable — no regressions.
- Implementation notes: worker now uses an injected translated `disp` name
  for the log header + status line (falls back to English `name`); the
  reboot dialog shows a translated one-line headline (result_clean /
  result_issues) instead of the English summary body, so the dialog is fully
  in-language while the detailed summary still lands in the log/report.
- UI polish (post first-run feedback): (1) the language dropdown was white
  text on light grey — unreadable. Root cause: a readonly ttk.Combobox draws
  its text through the 'readonly' STATE, so plain `configure()` colours are
  ignored; fixed with `style.map("Lang.TCombobox", foreground/fieldbackground/
  select* =[("readonly", ...)])` giving light text (#e8e9ec) on the dark field
  (#12141a), plus option-database colours for the popup Listbox. Verified via
  `style.lookup(..., ["readonly"])`. (2) Moved the Info button out of the
  bottom bar into the header, to the RIGHT of the language selector.
- Verified: 65-assertion i18n suite (every TR key complete in all 4 langs,
  a name key per step id, all GUI-referenced keys present, placeholder
  formatting per language, en/key fallbacks, Info body length, build_summary
  still English) + 21-assertion headless GUI smoke test (constructs hidden,
  switches all 4 languages live with header/step/Info retranslation, opens
  the Info Toplevel, confirms language lock during a run) + v1.4 search-fix
  regression (15) — all pass.

### v1.6 (current — two real-world bug fixes)
Reported by Hans after actually using v1.5:

1. **Reboot prompt appeared after EVERY run, even when nothing needed one.**
   Root cause: `ask_reboot()` decided whether to ask based on `all_clean`
   ("100% CLEAN" in summary) — but all_clean goes False for lots of things
   that don't need a reboot at all (a CHKDSK error, an SFC repair, a failed
   step). Fix: `build_summary()` now returns `(text, needs_reboot)` as a
   separate concept from all_clean. `needs_reboot` is True ONLY when: a WU
   Reset actually applied (rc 0, standard or aggressive — Microsoft's own
   advice is "reboot before retrying the update"), or WU Reset was skipped
   because a servicing reboot was already pending (one genuinely is due,
   regardless of us). Every other step — DISM, SFC, CHKDSK, temp cleanup,
   empty-folder cleanup, diagnostics, the search fix, even a FAILED WU reset
   attempt — leaves needs_reboot False, matching the earlier deep-research
   finding that "DISM/SFC/service-reset paths do not mandate a reboot".
   `ask_reboot(summary, needs_reboot, report)` now branches: needs_reboot
   True -> the familiar Yes/No "reboot now?" dialog; needs_reboot False ->
   a plain info/warning dialog stating the result, with NO reboot question
   at all. New translation key `no_reboot_needed` (4 languages); the
   English RESULT line also now reads "no reboot is needed" instead of
   unconditionally "a reboot is recommended" when appropriate.

2. **Search-box fix (v1.4) left the first real search cold.** Killing
   SearchHost/SearchApp and waiting for Windows to lazily relaunch them on
   the user's next manual search meant that very first search showed
   placeholder grey icons for a few seconds — exactly Hans's report: blank
   then all-grey, fine after closing and reopening once (SearchHost warm by
   then). New `_prewarm_search()`: right after the restart, simulates
   Win+S to open Search itself, waits ~3 s for icons/results to load, then
   simulates Esc to close it — so the FIRST time the user opens Search
   themselves, SearchHost is already warm. Implemented via raw
   `ctypes.windll.user32.keybd_event` (VK_LWIN/VK_S/VK_ESC), guarded so it
   never touches `ctypes.windll` at import time (stays Linux-importable);
   wrapped in try/except so ANY failure is caught, logged, and never affects
   the fix's own result (the registry changes are already applied by then).
   `fix_search()` gained a `prewarm=True` parameter; the search-fix confirm
   dialog now mentions the brief flash-open in all 4 languages so it isn't
   a surprise.
- Verified: 32-assertion v1.6 suite — needs_reboot matrix (6 scenarios:
  no wureset, SFC repair alone, CHKDSK errors alone, WU reset success,
  WU reset skipped-pending, WU reset failure, mixed), `_prewarm_search`
  unit test (mocked keybd_event/sleep — verifies the exact Win+S+Esc key
  sequence and graceful failure handling), `fix_search(restart=True)`
  wiring test (taskkill and prewarm calls stubbed out — confirms it never
  actually kills SearchHost/SearchApp during testing), and `ask_reboot`
  dialog-routing test (messagebox + subprocess.Popen mocked — confirms the
  Yes/No dialog only appears when needs_reboot is True, a plain info/warning
  dialog otherwise, and that accepting the reboot prompt would call
  `shutdown` — never actually invoked for real). All pre-existing v1.4/v1.5
  suites updated for the new `build_summary` tuple return and re-verified
  green. No registry residue confirmed after the run.

### v1.7 (current — turning wrench animation)
Requested: a wrench-key animation to the right of the step list that spins
while the repair runs.
- New module-level wrench geometry: `WRENCH_SHAFT` / `WRENCH_HEAD` (polygon
  point lists) + `WRENCH_RING_CENTER/_OUTER_R/_INNER_R` (a ring/eye end),
  drawn in a local coordinate space centered at (0,0). `_rotate_points()`
  applies a standard 2D rotation matrix (`math.cos`/`math.sin`, stdlib only —
  deliberately NOT using PIL/Pillow, to keep the app a dependency-free single
  file). Same technique already used for the per-step spinner arc, just a
  bigger, recognizable shape instead of a plain arc.
- Layout: the "STEPS TO RUN" panel is now wrapped in a `stepsrow` frame with
  a second panel (`wrenchbox`, fixed width via `pack_propagate(False)`,
  stretched to the list's full height via `fill="y"`) packed to its right,
  holding `self.wrench_canvas`.
- `_draw_wrench(angle, color)` clears and redraws the shaft, head and ring
  at the given angle/color, scaled to whatever size the canvas actually is
  (`winfo_width/height`, with a 90px fallback before the window is mapped).
- Animation state mirrors the per-step spinner: `_start_wrench_spin()` /
  `_spin_wrench()` (40 ms tick, ~0.18 rad/tick) / `_stop_wrench_spin(color)`
  (cancels the tick, parks the wrench back at angle 0 in the given color).
  Idle at launch: still, muted grey. `start()` kicks off the amber spin;
  the `finished` handler in `poll()` stops it and parks in GOOD (green) on a
  100%-clean result or ACCENT (amber) when issues were found/repaired —
  echoing the same color language as the per-step checkmarks.
- Verified: 13-assertion test (pure rotation-matrix math at 0°/90°/scaled;
  headless widget test confirming the idle draw, that spinning schedules a
  job and advances the angle each tick, that stopping cancels the job and
  parks at angle 0, that stopping twice doesn't raise, and that `start()` —
  with `threading.Thread` stubbed out so no real repair actually launches —
  kicks off the spin) — all pass. Also visually confirmed via a real (but
  non-elevated, auto-closing) preview window + screenshot: the wrench
  renders as a recognizable ring-and-open-jaw shape inside its own boxed
  area to the right of the step list.
- **Revision 1 (same session):** Hans's first version didn't read as a wrench
  ("I don't know what it is"). Replaced the shape entirely using his
  reference photo of a real open-end spanner: a thick "C" ring for the head
  (generated procedurally by `_open_ring_points()` — sweeps an outer arc
  forward then an inner arc backward around a wedge-shaped gap, producing a
  proper open-jaw silhouette instead of a blocky notch), a slim tapered
  `WRENCH_HANDLE`, and a hang-hole ring at the tip — geometry chosen so the
  handle visually meets the ring's solid side (the gap sits on the opposite
  side, facing away). Confirmed by rendering a STILL frame (no motion blur)
  and screenshotting it: now clearly reads as a wrench at a glance.
- **Revision 2 (same session):** Hans asked for it to turn on its vertical
  axis (like twisting a key) instead of spinning flat like a clock hand.
  Replaced the 2D rotation with a pseudo-3D foreshortening effect: a new
  `_project_points()` scales x by `cos(phase) * scale` (width) while y stays
  at a constant `scale` (length) — the wrench narrows to an edge-on sliver
  at the quarter-turns and widens back out (mirrored, since cos goes
  negative) at the half-turn, exactly like a real object spinning around its
  own long axis. The hang-hole ring becomes a genuine ellipse during the
  turn (independent x/y radii) rather than staying a circle, which is
  physically correct for this projection. `_rotate_points()` (flat 2D
  rotation) is kept as-is, unused by the wrench now but still covered by its
  own tests. Along the way, found and fixed a real latent bug exposed by a
  finer-grained test: `_draw_wrench`'s canvas-size fallback was `winfo_width()
  or 90`, but an unmapped/withdrawn window reports width **1** (Tk's
  default), not 0 — and `1` is truthy in Python, so the fallback silently
  never triggered in that case. Changed to an explicit `w if w > 1 else 90`
  check (both width and height) so a not-yet-realized window can't render
  the wrench into a 1x1 sliver.
- Verified: extended the wrench test suite (now 19 assertions) — pure
  projection math at xscale=1/0/-1 (front / edge-on / mirrored-back,
  confirming y is untouched throughout), and a widget-level measurement
  proving the ACTUAL on-canvas bounding-box width narrows to under 35% of
  its front-facing width at the quarter-turn and returns to over 80% a
  half-turn later — i.e. the foreshortening genuinely renders, not just in
  theory. All previous suites re-verified green.

### v1.8 (current — Select all / Select none fix)
Hans's request: a "select all / deselect all" button for the step list, since
he typically only wants to run one specific repair option and unticking each
default-on step by hand was tedious.

- **The buttons already existed in the code** (`select_all_btn` /
  `deselect_all_btn` in the steps-panel header, fully translated in all 4
  languages) but were undocumented in these notes and had no test coverage.
- **Found and fixed a real bug while verifying them:** `_select_all()` only
  called `var.set(True)` on each step's `BooleanVar`. Setting a `BooleanVar`
  does NOT invoke the Checkbutton's `command=` callback — so bulk-selecting
  silently ticked **WU Reset** and **Search Fix** without ever showing their
  required confirm dialogs (WU Reset's Yes/No/Cancel aggressive-vs-standard
  choice; Search Fix's trade-off notice), and silently ticked SFC/CHKDSK
  without their "this can take a long time" warning. A single manual click on
  any of those checkboxes always shows its dialog; "Select all" was a
  backdoor that skipped it — a real gap in this project's "every risky step
  is confirmed" guarantee (see §4/§6).
- **Fix:** extracted the per-step dispatch (slow-warning / WU-reset confirm /
  search-fix confirm) into one shared method, `_trigger_step_confirm(step,
  var)`, used by both the checkbox's own `command=` *and* `_select_all()`.
  Now clicking "Select all" pops exactly the same dialogs a user would see
  ticking each box by hand, in the same order; cancelling the WU Reset
  Yes/No/Cancel dialog leaves WU Reset unticked (mirroring a manual click)
  while every other step stays selected. `_deselect_all()` needed no change
  — unticking never warns, manually or in bulk.
- New test file `tests\test_v18_selectall.py` (6 assertions, `messagebox.
  showinfo`/`askyesnocancel` monkeypatched so no real dialog pops): select_all
  ticks every step, deselect_all clears every step, select_all pops one
  confirm per slow step plus one for the search fix, and cancelling the
  WU-reset confirm during select_all leaves WU Reset (and only WU Reset)
  unticked afterward.
- Verified: full existing suite (v1.2/v1.4/v1.5/v1.5-gui/v1.6/wrench, 177
  assertions) re-run green after the checkbox-wiring refactor; app still
  constructs and opens with no errors.

### v1.9 (current — visual & animation polish)
Requested as "v1.8 — Visual & Animation Polish"; renumbered to v1.9 here
because v1.8 was already used earlier this session for the Select all/Select
none fix (see above) — same day, same file, just later in the version
sequence than the request assumed.

- **Wrench canvas grown 90px -> 150px** (`wrenchbox`/`wrench_canvas` width),
  window default geometry bumped `800x850` -> `860x850` (minsize `720x700`
  -> `780x700`) to keep the step list from being squeezed by the wider box.
- **Wrench geometry thickened ~15%** (`WRENCH_HANDLE` half-widths 4/5 ->
  4.5/5.75, `WRENCH_RING_OUTER_R/_INNER_R` 5/2.5 -> 5.5/2.7, `WRENCH_HEAD`
  outer/inner radius 12/6.5 -> 13/6.8) for more visual weight.
  **Caveat worth flagging back to Hans:** the request specified literal
  pixel targets ("shaft/handle ~3.5-4px, head/ring ~2.5-3px"). Those numbers
  fit a *stroked/line-art* wrench (a thin outline with a `width=` parameter,
  like the per-step spinner arc); this wrench is a *solid filled silhouette*
  (`create_polygon`/`create_oval` with `fill=`, no meaningful stroke width),
  carefully tuned into a recognizable wrench shape across two prior
  revisions based on his screenshots. Redesigning it as a stroked line icon
  to make those numbers literally true would risk undoing that. Instead,
  "thicker" was implemented as bigger canvas + bigger scale + modestly wider
  local geometry (numbers above) — genuinely chunkier, but not a literal
  pixel match. Flag if a true line-art redesign is actually what's wanted.
- **Scale/speed tuning:** `_draw_wrench`'s `scale = min(w, h) / 57.0` (was
  `/ 62.0` at the old, smaller canvas — combined with the bigger canvas this
  makes the rendered wrench noticeably larger). `_spin_wrench`'s per-tick
  increment `0.12` -> `0.09` rad at the same 40ms tick — same 2π-per-cycle
  math, just slower/more deliberate ("mechanical") rather than brisk.
- **Idle "breathing":** new `_start_breathing()` / `_breathe_tick()` /
  `_stop_breathing()` — a slow ±2% scale wobble (`_draw_wrench(0, color,
  scale_mult=wobble)`, full cycle every ~2.5s) that runs whenever the wrench
  is idle (construction, and after any non-clean stop). `_start_wrench_spin()`
  now cancels breathing (and any in-flight pulse) before spinning; parking
  after a run always resumes breathing in the parked colour.
- **Amber -> green finish pulse:** new module-level `_lerp_color(c_from,
  c_to, t)` (plain integer RGB interpolation on `'#rrggbb'` strings) plus
  `_pulse_wrench_color()` — when `_stop_wrench_spin(GOOD)` is called (a
  100%-CLEAN result), instead of snapping straight to green it steps through
  9 interpolated frames (~35ms apart, ~300ms total) from amber to green,
  then hands off to idle breathing at green. A non-clean stop still parks
  directly in the given colour (amber/muted) with no pulse.
- **General GUI polish:** a 2px amber `tk.Frame` accent line under the
  header; the wrench box given a slightly lighter panel shade (`PANEL2 =
  "#2a2e39"`, new theme constant) plus a 1px `TROUGH`-coloured border so it
  reads as visually distinct from the step-list panel (the ring "punch-out"
  circle in `_draw_wrench` was updated to cut through to `PANEL2`, not
  `PANEL`, to match); increased `padx`/`pady` on the header, steps panel,
  progress-bars panel, log frame, and the button/footer bars for more
  breathing room; the overall percentage label grown `18pt` -> `30pt` bold;
  `ttk` vertical-scrollbar style reworked (`FIELD`-coloured trough, `TROUGH`
  thumb, amber on hover/press, grip lines removed) to read as part of the
  dark theme instead of a default-grey system scrollbar. Fonts were already
  consistently Segoe UI (UI) / Consolas (log) project-wide — confirmed, no
  changes needed there.
- **Dynamic header status line:** new `_step_status_text(pct)` builds
  "Step {n}/{total} — {name} … ({pct}%)" from the existing `status_step`
  translation key (unchanged — the live "…(pct%)" suffix is appended in
  Python since a bare percentage needs no translation, so no existing
  translation-completeness test needed updating). `poll()`'s `"step"` and
  `"pct"` queue-message handlers now both refresh the header through this
  helper (previously only `"step"` touched the header text, so the percentage
  never appeared there — only in the big `%` readout and the per-step bar).
  On `"finished"`, the header now shows `"{all_done} {result_clean/
  result_issues}"` in the correct colour (green/amber) instead of the
  static "All steps completed." — reusing the same headline text already
  shown in the reboot dialog, so the two never disagree.
- New test file `tests\test_v19_polish.py` (13 assertions): `_lerp_color` at
  t=0/0.5/1, the dynamic status text at 0% and mid-run, idle breathing
  starting on construction and being suspended/resumed correctly around a
  spin and around a pulse, and the pulse itself (driven synchronously,
  independent of real timing) settling on the exact `GOOD` canvas fill
  before breathing resumes.
- Verified: full existing suite (v1.2/v1.4/v1.5/v1.5-gui/v1.6/wrench/v1.8,
  177+6 assertions) plus the new 13 all green; visually confirmed via a
  real (withdrawn/auto-closing) preview window + Pillow screenshots — idle
  layout, the dynamic "Step 1/3 — Analyze component store … (42%)" header
  during a simulated run, the quarter-turn edge-on foreshortened frame, and
  (via direct canvas `itemcget` inspection, since one screenshot round
  caught a stale compositor frame) the pulse settling on the exact green
  hex value before breathing resumes.

### v1.10 (current — steps-panel quality-of-life: recommended defaults + tooltips)
Requested as "v1.8"; renumbered to v1.10 here for the same reason as the
previous entry — v1.8 and v1.9 were both already used earlier this session
(Select all/Select none fix, then visual/animation polish).

- **"Recommended defaults" button** — added to the existing header-row link
  group (`hdr_row`, above the step list), positioned left of "Select all" /
  "Select none": `Recommended defaults   Select all   Select none`. New
  `_apply_recommended_defaults()` iterates `STEPS`/`self.step_vars` and sets
  each var to that step's own `step["default"]` — it deliberately does NOT
  hardcode a separate "Analyze, Restore health, Component cleanup, Flush DNS,
  Temp cleanup, Empty folders, Diagnostics ON" list, so it can never drift
  out of sync with the actual defaults defined once in `STEPS` (confirmed by
  test to currently resolve to exactly that set, with SFC/CHKDSK/WU
  Reset/Search Fix OFF). Routes through the existing `_trigger_step_confirm()`
  dispatch (same as `_select_all()`) whenever it turns a step ON, so if a
  future default ever flips a confirm-gated step to True, the button still
  can't silently bypass its dialog — though today none of the gated steps
  are ON by default, so no dialog fires in practice.
- Works correctly through a language switch (button text goes through the
  normal `retranslate()` pass — new `btn_recommended` key, 4 languages) and
  is disabled during a run / re-enabled on finish, identical to
  `select_all_btn`/`deselect_all_btn`.
- **Per-step hover tooltips** — new minimal, dependency-free `ToolTip` class
  (plain `tk.Toplevel` with `overrideredirect(True)`, shown ~450ms after
  `<Enter>`, dismissed on `<Leave>`/click; no external tooltip library).
  One instance attached to every step's `Checkbutton` in the existing step-
  row construction loop, stored in `self.step_tooltips`. Each tooltip's text
  is supplied as a **callable** (`lambda: self.t("tip_" + step_id)`), not a
  fixed string — resolved fresh every time the tooltip is shown, so hovering
  after switching languages always shows the current language with no extra
  wiring in `retranslate()`.
- Eleven new `tip_<id>` translation keys (one per step, all 4 languages):
  each gives a short what-it-does description, an approximate time-impact
  note ("Fast" / "A few minutes" / "Can take 10-30 minutes" / "SLOW —
  15-30+ minutes"), and — for WU Reset, Search Fix, SFC and CHKDSK
  specifically — the same warnings already surfaced elsewhere in the app
  (Standard-vs-Aggressive choice and reboot recommendation for WU Reset;
  reversibility and no-reboot for Search Fix; "off by default because it's
  slow" for SFC/CHKDSK) so the tooltip and the confirm dialogs never tell a
  different story.
- New test file `tests\test_v110_qol.py` (106 assertions): recommended
  defaults matches `STEPS`' own defaults exactly, from both an all-on and an
  all-off starting state, with zero stray confirm dialogs (since none of the
  gated steps are ever turned on by it); the button retranslates and is
  disabled mid-run; every step has exactly one tooltip whose text matches
  `tr("tip_" + id, lang)` live, in English and after switching to German;
  and every `tip_*` key is present and non-empty in all 4 languages.
- Verified: full existing suite (v1.2/v1.4/v1.5/v1.5-gui/v1.6/wrench/v1.8/
  v1.9, 196 assertions) plus the new 106, all green. Visually confirmed via
  a real (on-screen, auto-closing) preview window + Pillow screenshot: the
  three-button row reads cleanly above the step list, and hovering the WU
  Reset checkbox pops a themed tooltip with the full warning text, legible
  against the dark theme.

### v1.11 (current — Defender quick-scan step)
Requested as "v1.8"; renumbered to v1.11 here for the same reason as the
previous three entries — v1.8/v1.9/v1.10 were all already used earlier this
session. Implements the first item from the §8 roadmap ("Defender quick
scan"), researched back in `ROADMAP_v1.3_research.md` §4 but not built until
now.

- **New step, twelfth in the list: "Defender — Quick Scan"** (`id:
  "defender"`), placed directly before Diagnostics (last-but-one), **OFF by
  default** — opt-in, same as WU Reset/Search Fix.
- **`_find_mpcmdrun(platform_root=None, fallback=None)`** — MpCmdRun.exe
  isn't on PATH and its folder name changes with every platform update, so
  it's located dynamically: scans `C:\ProgramData\Microsoft\Windows
  Defender\Platform\` for version-named subfolders (e.g. `4.18.2211.5-0`),
  sorts by an actual **parsed version tuple** (not alphabetically — a
  naive string sort would wrongly rank `"4.9.9999.9-0"` above
  `"4.18.2211.5-0"`), and picks the highest. Falls back to the fixed
  `C:\Program Files\Windows Defender\MpCmdRun.exe` if no versioned copy is
  found, and returns `None` if neither exists. Both roots are injectable
  parameters so tests never touch the real filesystem locations.
- **`run_defender_scan(log, progress, mpcmdrun_path=None, platform_root=None,
  fallback=None, timeout=1800)`** — runs `<exe> -Scan -ScanType 1` (quick
  scan) via the existing `_run_quiet()` helper, with a 30-minute timeout
  (quick scans are normally much faster, but this leaves headroom on a slow
  or heavily loaded drive, similar to why SFC/CHKDSK are marked "slow").
  Three graceful non-error outcomes, each logged clearly:
  - **No MpCmdRun.exe found anywhere** → `"NOT_FOUND"`, rc 0 — logged as
    "Defender may not be installed, or another antivirus has replaced it."
  - **Defender disabled** — MpCmdRun exits with `0x800106BA`. Windows exit
    codes for HRESULT-style errors can surface as either the large unsigned
    DWORD or its signed 32-bit twin depending on the platform, so
    `_is_defender_disabled_rc()` checks both forms. Result: `"DISABLED"`,
    rc 0 — logged as "not applicable", not a failure.
  - **Clean run** — rc 0 → `"Quick scan completed successfully."`. This tool
    only runs the scan; it does not parse or report threat-detection
    results (that's Windows Security's job) — the log says as much.
  - Any other non-zero exit code is a genuine failure, surfaced with its
    code so the user can look it up.
- **`build_summary()`** — `NOT_FOUND` and `DISABLED` are treated as "not
  applicable" outcomes, exactly like an already-clean `cleanup` step being
  skipped: neither one sets `all_clean = False`, so a machine without
  Defender (or with it turned off in favour of another antivirus) still
  gets a 100%-CLEAN verdict on the rest of the run instead of being
  penalized for something outside its control. A genuine scan failure
  (any other non-zero exit code) does still break the clean verdict.
  `needs_reboot` is never touched by this step at all, in either direction
  — the requirement that it "should not force a reboot" is satisfied simply
  by never setting the flag, matching every other non-WU-Reset step.
- **Confirm dialog on first tick** — new `_confirm_defender(var)`, wired
  through the existing `_trigger_step_confirm()` dispatch (so `_select_all`
  and `_apply_recommended_defaults` can never silently bypass it, same
  discipline as WU Reset/Search Fix/slow-step warnings). New
  `defender_confirm` translation key (4 languages) explains what the quick
  scan does, that it's not a full disk scan, that a disabled Defender is
  skipped gracefully rather than reported as an error, and that any
  detected threat should be handled through Windows Security itself.
- New `name_defender` (step display name) and `tip_defender` (hover
  tooltip) translation keys, 4 languages each — the tooltip mirrors the
  confirm dialog's key points in the shorter format used by every other
  step's tooltip (what it does + time impact + the disabled-Defender
  caveat).
- New test file `tests\test_v111_defender.py` (44 assertions):
  `_find_mpcmdrun()`'s version-folder resolution (against a real throwaway
  temp directory, proving the numeric-version sort beats a naive
  alphabetical one, and that a version folder without an actual
  `MpCmdRun.exe` inside is skipped) and fallback/not-found paths;
  `run_defender_scan()`'s four outcomes with `_run_quiet` monkeypatched
  (including both HRESULT forms for the disabled case, and a check that the
  exact `-Scan -ScanType 1` command line is what gets invoked);
  `build_summary()`'s not-applicable-vs-failure handling and confirmation
  that `needs_reboot` is never influenced by this step, even mixed with a
  real WU-Reset success; STEPS placement/default/wiring; and the GUI
  confirm-dialog + tooltip + translation-completeness checks.
- Two existing tests updated for the new step (not new bugs, just now
  outdated expectations): `test_v14.py`'s step-order list and
  `test_v18_selectall.py`'s expected `showinfo` call count during
  `_select_all()` (now 4: SFC, CHKDSK, Search Fix, and Defender, each via
  `showinfo`; WU Reset uses `askyesnocancel` instead and isn't counted
  there).
- Verified: full suite (v1.2/v1.4/v1.5/v1.5-gui/v1.6/wrench/v1.8/v1.9/v1.10,
  302 assertions, two updated for the new step) plus the new 44, all
  green. Visually confirmed via a real preview window + screenshot: the new
  row appears unticked, directly above Diagnostics, and hovering it shows
  the full tooltip text legibly.

### v1.12 (current — post-run "Open Report" / "Copy Summary" + final polish pass)
Final step of this development arc. Requested as "v1.8"; shipped as v1.12
for the same reason as the three entries above (v1.8/v1.9/v1.10/v1.11 were
already used earlier this session). See the consolidated recap at the top
of §3 for the whole arc in one place.

- **New post-run dialog: "Report saved"** — a small themed `tk.Toplevel`
  (same visual language as the Info panel: `BG`/`ACCENT` title, `MUTED`
  body text, flat Segoe UI buttons), shown from `ask_reboot()` whenever a
  report file was actually saved (`if report:`). Three buttons:
  - **"Open Report"** — `os.startfile(path)`, wrapped in try/except; a
    failure shows a translated warning (`open_report_error`) instead of
    raising.
  - **"Copy Summary to Clipboard"** — `self.clipboard_clear()` +
    `self.clipboard_append(summary)` (the exact multi-line summary text,
    not the report file contents), then swaps in a small inline
    confirmation label (`summary_copied`) rather than another dialog.
  - **"Close"** — dismisses the popup; new `btn_close` key (the existing
    Info panel's close button was already reusing `btn_quit`/"Quit" for
    this purpose — left as-is since changing it wasn't in scope here, but
    worth a follow-up).
  - New translation keys: `report_actions_title`, `btn_open_report`,
    `btn_copy_summary`, `btn_close`, `summary_copied`, `open_report_error`
    — 4 languages each.
- **`ask_reboot()`'s existing needs_reboot routing is untouched** — the
  Yes/No reboot question, the postponed branch, and the info/warning
  "no reboot needed" dialogs are exactly the same `messagebox` calls as
  before. The new dialog is only ever reached *after* that existing logic
  finishes without destroying the app (i.e. it never appears when the user
  accepts an immediate reboot — there'd be nothing useful to click before
  `shutdown /r` fires) and only when `report` is truthy. This was a
  deliberate design constraint from the task ("keep the existing reboot
  question logic unchanged") and is directly covered by
  `test_v112_report_actions.py`'s regression checks against `test_v16.py`'s
  original dialog-routing assertions.
- No new imports were needed — `os.startfile` and the clipboard methods
  (`clipboard_clear`/`clipboard_append`) are stdlib/Tk built-ins already
  available via the existing `os`/`tkinter` imports, keeping the
  dependency-free single-file design intact.
- **Final consistency pass (mental + spot-checked, no code changes needed):**
  - Select all/Select none/Recommended defaults and every step tooltip
    already resolve their text via `self.t(...)` / a live callable at
    display time (not a cached string), so they were already verified
    correct across a language switch by the v1.10 test suite — re-confirmed
    here rather than re-implemented.
  - The dynamic header status (`_step_status_text`) covers all three states
    (idle "Ready…", running "Step X/Y — name … (pct%)", and the finished
    headline) — re-confirmed against the v1.9 test suite; no gaps found.
  - Padding/fonts/wrench animation were already unified in the v1.9 polish
    pass (`PANEL2`, Segoe UI/Consolas throughout, the wrench's scale/speed
    tuning) — spot-checked visually again this step (see below) rather than
    re-tuned, since nothing regressed.
- New test file `tests\test_v112_report_actions.py` (45 assertions): dialog
  appears only with a report path and only on a non-destroying `ask_reboot`
  outcome; Open Report invokes `os.startfile` with the exact path (mocked);
  Copy Summary places the exact summary text on the real system clipboard;
  both the dialog title and its buttons follow a language switch; the
  pre-existing needs_reboot Yes/No/info/warning routing is verified
  byte-for-byte unchanged; translation completeness for all 6 new keys.
  `test_v16.py` (Part 4, Case A) updated to also find, assert on, and clean
  up the new report dialog that now legitimately appears there (a report
  path was already being passed in that case) rather than leaving it to be
  incidentally swept up by a later `self.destroy()`.
- Verified: full suite (v1.2/v1.4/v1.5/v1.5-gui/v1.6/wrench/v1.8/v1.9/v1.10/
  v1.11, 346 assertions, one updated for the new dialog) plus the new
  45, all green (391 total). Visually confirmed via a real preview window + screenshot:
  the "Report saved" popup renders with the correct path, and all three
  buttons in the expected style and layout.

### v1.12 addendum — Info panel ("About this app") text was out of date
Caught by asking "has the info text been updated for all the changes we
made?" — it hadn't. The `info_body` TR entry (all 4 languages) still
described only the original feature set; none of v1.9/v1.10/v1.11/v1.12
were reflected. Updated in all 4 languages (same build, no version bump —
a content fix, not a new feature):
- Added a "Run a Windows Defender quick scan" bullet to **WHAT IT CAN DO**.
- **HOW TO USE IT** step 1 now mentions hovering a step for its tooltip and
  the "Select all" / "Select none" / "Recommended defaults" buttons.
- A new step 3 mentions the header now showing which step is running and
  its live progress (previously unstated).
- Step 4 (was step 3) now mentions the option to open the saved report or
  copy the summary to the clipboard.
- The closing "steps switched off by default" list now includes the
  Defender quick scan alongside SFC/CHKDSK/WU Reset/Search Fix.
- **Lesson for future sessions:** the Info panel text is easy to forget
  because it lives in one `TR` entry far from the feature code it
  describes, and no test enforces that it stays in sync with `STEPS` or
  the GUI. Worth a deliberate check at the end of any step that changes
  user-facing behavior, since nothing currently catches this
  automatically.
- Verified: full suite re-run green (391 assertions, unchanged — no test
  asserts on `info_body`'s specific content beyond non-emptiness/length).
  Visually confirmed via a real preview window + screenshot: the Info panel
  now lists Defender, tooltips/selection buttons, the dynamic header, and
  the report-actions dialog.

### v1.13 (current — wrench redesign: adjustable/crescent wrench)
Hans's feedback: the wrench key still looked cheap, and he attached a
reference — a real gold adjustable ("crescent") wrench photo plus a short
3D-rendered turntable video of the same wrench. The v1.7-era shape was a
symmetric open-end-spanner *ring* (a thick "C" built from `_open_ring_points`
sweeping a wedge-shaped gap out of an annulus); a real adjustable wrench's
head is fundamentally **asymmetric** — a big, roughly-diagonal-topped fixed
jaw meets a shorter, squarer moving-jaw block across a narrow V-shaped
mouth, with the worm-gear adjustment screw visible in the throat. That
asymmetry, not just polish, was the actual gap from "cheap" to
"recognizable."
- **New hand-authored `WRENCH_HEAD` polygon** (11 points) replacing the old
  ring: a diagonal top edge on the fixed-jaw side (a rounded dome read as
  "blobby" in an early draft — a straight diagonal cut reads as a crisp,
  mechanical jaw instead), a concave V-notch for the mouth, and a distinctly
  shorter, separate moving-jaw lobe on the other side. `_open_ring_points()`
  (the old ring-sweep helper) is no longer used anywhere and was removed —
  no dead code left behind.
- **New `WRENCH_GEAR_TICKS`** — 3 short horizontal lines in a tight cluster
  in the throat (not a full-width ladder — a real worm screw is a compact
  roller, not spanning the whole head), drawn in a darker "shadow" tint so
  they read as a recessed mechanical detail.
- **New `WRENCH_HANDLE_HIGHLIGHT`** — a thin polygon drawn on top of the
  handle in a lighter "highlight" tint, for a simple metallic-sheen look
  down its center (matching the reference photo's lengthwise highlight).
- **Simple two-tone shading, not a colour change:** `_draw_wrench()` derives
  a highlight (`_lerp_color(color, "#ffffff", 0.45)`) and a shadow
  (`_lerp_color(color, "#000000", 0.35)`) from whatever `color` the frame
  is already using (MUTED idle / ACCENT running / GOOD finished / mid-pulse
  interpolated colour) — so the existing colour-language and every prior
  test that asserts on it still hold; this is shading layered on top, not a
  new colour meaning. Handle and hang-hole widened slightly (`WRENCH_RING_
  OUTER_R`/`_INNER_R` 5.5/2.7 → 6.2/3.3) to read as a bigger, more rounded
  hole, matching the reference.
- **Still zero image/video/PIL assets** — despite the reference being a
  photo and a rendered video, the wrench stays a hand-authored Canvas
  polygon set (bigger `WRENCH_HEAD`/`WRENCH_GEAR_TICKS`/`WRENCH_HANDLE_
  HIGHLIGHT` point lists plus the tint helper), keeping the single-file,
  dependency-free architecture intact. The existing rotation/foreshortening
  math (`_project_points`, `_rotate_points`) and the breathing/pulse
  animation logic (v1.9) are completely untouched — only the *shape data*
  and per-frame shading changed.
- **A real debugging detour worth recording:** while visually verifying the
  new shape via screenshots, an early capture appeared to show the
  quarter-turn frame at full width instead of the expected edge-on sliver —
  looked like a rendering regression. Direct canvas-item `bbox()` inspection
  (bypassing screenshots entirely) proved the projection math was correct
  all along (width 69 → 4 at the quarter-turn, exactly as expected). The
  actual cause: the idle **"breathing" animation** (v1.9, a real, already-
  shipped feature) was still running in the background and its own
  `self.after(40, ...)`-scheduled redraw was firing during the verification
  script's `time.sleep()` + `update()` calls, overwriting the manually-drawn
  test frame with its own idle redraw *before* the screenshot was taken.
  Fix for the verification script: call `app._stop_breathing()` right after
  construction before drawing manual test frames. **Lesson:** any headless/
  scripted visual check of this app must stop background `after()`-driven
  animations (wrench spin/breathe/pulse, per-step spinner) first, or a
  live loop can silently overwrite the very frame being inspected —
  screenshots alone aren't a reliable oracle here; canvas introspection
  (`bbox`/`itemcget`) is.
- New test file `tests\test_v113_wrench_redesign.py` (17 assertions):
  `WRENCH_HEAD`'s asymmetric fixed-jaw/moving-jaw geometry (the moving-jaw
  side never reaches as high as the fixed jaw's peak), the gear ticks being
  short/horizontal/clustered rather than a full-width ladder, the highlight
  strip being narrower than the handle, and — via `itemcget`/canvas
  introspection — that `_draw_wrench` actually paints the lighter and
  darker tints, not just the base colour, with the exact expected item
  count for the new part set.
- Verified: full suite (v1.2/v1.4/v1.5/v1.5-gui/v1.6/wrench/v1.8/v1.9/v1.10/
  v1.11/v1.12, 391 assertions) plus the new 17, all green (408 total).
  Visually confirmed via canvas-introspection-verified screenshots (idle
  muted grey, running amber front-on, quarter-turn edge-on sliver,
  mirrored-back amber, clean-finish green) plus a full-app screenshot
  showing the new wrench in its side panel.

### v1.14 (current — the wrench is now a real 3D-rendered photo, not vector art)
Hans's reaction to v1.13: "still look horrible," with a new attachment — an
animated GIF (`3D-Wrench-ezgif.com-video-to-gif-converter.gif`, converted
from the same reference `3D-Wrench.mp4` from the v1.13 request) of an actual
turntable-rendered gold adjustable wrench, 60 frames, 10fps, 188x596.
Two hand-drawn vector attempts (v1.7, v1.13) had both failed to satisfy him
despite real design effort each time — the honest conclusion this time was
to stop trying to out-draw a real 3D render with polygons, and use the
actual asset instead.

- **Frames extracted and processed OFFLINE** (a throwaway script using PIL +
  numpy, run once during this session — not part of the shipped app):
  every 2nd source frame kept (30 of 60), grey studio background keyed to
  transparent (background pixels have near-zero `max(r,g,b)-min(r,g,b)`
  "colourfulness" vs. the gold wrench's high spread — even in its darkest
  shadow areas — so a simple threshold cleanly separates them with no
  fringing), each frame tight-cropped to its alpha bounding box and resized
  to a fixed 260px height (~69-83px wide depending on the rotation angle).
- **Embedded exactly like the existing window/taskbar icon** — a new
  `WRENCH_FRAMES_B64` module-level list (30 base64 PNG strings) plus
  `_decode_wrench_frames()` (`tk.PhotoImage(data=b64)` per frame, called
  once from `RepairApp.__init__`, decoded frames kept alive in
  `self._wrench_photos`). **PIL/numpy are not imports of `system_repair.py`
  and are not needed to run the app** — only used to prepare this asset
  once, same principle as however `ICON_B64` was originally produced. The
  app is still exactly one `.py` file; it's just ~1.9 MB now instead of a
  few hundred KB (the exe grew from ~11.9 MB to ~13.1 MB) — a fully
  reasonable size for a modern desktop tool, and worth it for how the
  wrench now actually looks.
- **All the old vector-drawing code was deleted, not just unused:**
  `WRENCH_HANDLE`/`WRENCH_HANDLE_HIGHLIGHT`/`WRENCH_HEAD`/`WRENCH_RING_*`/
  `WRENCH_GEAR_TICKS`, `_rotate_points()`, `_project_points()`, and
  `_open_ring_points()` (already gone since v1.13) are all gone — grepped
  the whole file afterward to confirm zero dangling references. `_lerp_color`
  survives and is still used (see below).
- **Colour language moved from the shape to the wrenchbox's border:** a real
  rendered photo can't be cheaply recoloured the way a flat vector fill
  could, so idle (muted grey) / running (amber) / finished (clean-green or
  issues-amber) now show as `self.wrenchbox`'s `highlightbackground`/
  `highlightthickness` — a coloured glow frame around the wrench image —
  instead of tinting the wrench itself. The amber-to-green clean-finish
  pulse and the idle "breathing" effect both survive conceptually, just
  retargeted: the pulse (`_pulse_wrench_color`) now lerps the *border*
  colour through the same 9-step amber-to-green sequence, and breathing
  (`_breathe_tick`) now oscillates the border's brightness (lerping toward
  `FG`) instead of the wrench's scale (a smooth zoom isn't something
  `tk.PhotoImage` supports without re-rendering, so this was the natural
  substitute — arguably nicer, since it reads as a soft ambient glow).
- **"Spinning" is now real frame-cycling, not a foreshortening trick:**
  `_spin_wrench()` just advances `self._wrench_frame_idx` and swaps the
  canvas image item's `image` option (`itemconfig`) every 90ms, wrapping via
  modulo in `_set_wrench_frame()` — a genuine one-direction turntable loop
  (~2.7s per full rotation across the 30 frames) instead of the old
  `cos(phase)` sliver illusion.
- **A real (small) bug found and fixed while porting the tests:** the first
  breathing tick after starting used to begin at `sin(0)=0`
  (`wobble_t=0.5`), which is the *midpoint* of the oscillation, not the
  resting value — so breathing kicked in with a visible one-tick colour
  jump before settling into its cycle (caught because
  `test_v19_polish.py`'s "pulse settles on GOOD" assertion failed with
  `#51d287` instead of exact `#3ecf7a`). Fixed by starting `_breathe_phase`
  at `-π/2` (`wobble_t=0` at the first tick), so breathing now always picks
  up exactly at the colour it's handed, with no jump.
- **The canvas image recenters on resize** via a new `<Configure>` binding
  (`_on_wrench_canvas_configure`) — replaces the old fallback-width
  computation inside `_draw_wrench`, since there's no longer a per-frame
  redraw to recompute geometry in.
- Old `tests\test_wrench.py` and `tests\test_v113_wrench_redesign.py` were
  **deleted**, not just left failing — both tested internals
  (`_rotate_points`, `_project_points`, the `WRENCH_*` shape constants) that
  no longer exist. New `tests\test_v114_wrench_photos.py` (27 assertions)
  replaces them: frame decoding, frame-index cycling/wrapping while
  spinning, the idle-breathing/clean-finish-pulse border-glow settling on
  the exact colour with no jump (this is what caught the phase bug above),
  canvas-resize recentering, and the `start()` integration check. Two
  existing tests needed small updates for the new attribute names/border-
  based colour check (`test_v19_polish.py`: `_wrench_angle` →
  `_wrench_frame_idx`, and reading `wrenchbox["highlightbackground"]`
  instead of canvas item fills).
- Verified: full remaining suite (v1.2/v1.4/v1.5/v1.5-gui/v1.6/v1.8/v1.9/
  v1.10/v1.11/v1.12, 371 assertions across the files that survived) plus the
  new 27, all green (398 total, 11 files — down from 12 since two obsolete
  files were deleted and one new one added). Visually confirmed via
  screenshots: idle (still, muted-grey-bordered gold wrench), running
  (amber glow border, mid-rotation frame), and clean-finish (green glow
  border, parked on the front-facing frame) — all showing the real
  rendered wrench, not a flat vector silhouette.
- **Known limitation to flag back to Hans:** the wrench image no longer
  scales with window size the way the vector version conceptually could
  (it did use a fixed 150px-wide box either way, so this is a small
  regression, not a big one) — the embedded frames are baked at a fixed
  ~69-83x260px and just stay that size regardless of how the window is
  resized. If he ends up resizing the window a lot and finds the wrench
  too small/large relative to everything else, the fix would be re-baking
  the frames at a different target height (one constant in the offline
  processing script), not a runtime change.

### v1.15 (current — flat, lightly-tinted scrollbar)
Side quest: Hans asked for the app's scrollbar styling exported as a
standalone, reusable module (for another app), and offered to let Claude
"upgrade it" if it could be improved. Delivered `dark_scrollbar.py`
(project root, NOT part of `system_repair.py` — a separate, self-contained
file for reuse elsewhere) with two variants: `CLASSIC_VERTICAL`/
`CLASSIC_HORIZONTAL` (byte-for-byte the style already shipping) and
`DARK_VERTICAL`/`DARK_HORIZONTAL` (upgraded: arrow buttons removed via a
real ttk layout swap — not hidden, not in the widget tree at all — a
slimmer pill-shaped thumb, and three-stage hover/press feedback instead of
one on/off highlight). Hans liked the upgrade but asked for "a little bit
colour," so the resting thumb picked up a subtle warm tint
(`_lerp_color(TROUGH, ACCENT, 0.18)`) instead of being flat grey until
touched — brightens further on hover (`0.55`) and goes full `ACCENT` while
dragging.

Then asked to apply the same upgrade to this app itself, "if you think it
looks even much better" — judged yes, and did:
- `_init_style()`'s existing `"Vertical.TScrollbar"` definition (used by
  both the main log's scrollbar and the Info panel's) was replaced in place
  — a style-definition change only, no call-site changes needed, since
  every `ttk.Scrollbar(...)` in the app already uses the default style
  name rather than passing `style=` explicitly.
- Same layout swap (no arrows) and the same subtly-tinted-thumb→hover→
  press colour progression as the exported module, using the app's own
  `TROUGH`/`ACCENT`/`FIELD` constants and the already-existing
  `_lerp_color()` helper (no new helper needed — it was already in the
  file from the v1.9 wrench-pulse work).
- Width trimmed `12` → `10` to read as a slimmer "pill" rather than a thick
  bar, matching the exported module's proportions.
- **A real gotcha hit (and fixed) while building the standalone module's
  demo, not the app itself:** a `tk.Text` widget's default requested width
  (~644px, ~80 columns) can exceed a small preview window; since it's
  packed with `expand=True` *before* the scrollbar, it can claim the whole
  cavity and squeeze the scrollbar to 0px — same failure mode one level up
  if two `expand=True` frames are stacked in too short a window. Not a bug
  in the styling code; fixed the demo by giving its `Text` widgets an
  explicit small `width=1` and sizing the demo window tall enough for two
  stacked example rows. Worth remembering for any future from-scratch demo
  script: undersized demo containers can make correctly-written pack code
  *look* broken.
- Verified: full suite re-run green (398 assertions, unchanged — no test
  asserts on scrollbar visuals specifically). Visually confirmed via
  screenshots of both the standalone module's preview (classic vs.
  upgraded, resting vs. hover) and the real app's log-panel scrollbar
  (resting: slim tinted-amber pill, no arrows; hover: brightens further) —
  matches the exported module's look exactly, as intended.

### v1.16 (current — Search Fix update: cloud content search was the missing piece)
A real bug report from actual use: "Search still doesn't repair — it takes
sometimes a lot of time before Search works again after start-up." Different
symptom than the one v1.4 originally diagnosed and fixed (a 15-20s blank
white pane *while typing*, caused by Bing web-suggestion content) — this one
is about search being slow *for a while right after signing in/starting up*.

Researched properly before touching any registry code again (web search +
fetched/cross-checked 3+ independent sources rather than guessing):
- **Root cause identified: cloud CONTENT search**, a separate and later
  Windows feature from the one originally fixed. Start/taskbar search also
  reaches out live to OneDrive/SharePoint/Microsoft 365 (and, for a work/
  school account, Azure AD) to fold cloud file results into local ones.
  That network round-trip is exactly what makes search intermittently slow
  or stalled right after sign-in — network/auth-token state often isn't
  ready yet at that point, so the cloud lookup stalls before local results
  render. The v1.4 key set never touched this at all: it only covered
  "connected search" (Bing query-suggestion augmentation), a genuinely
  different code path. That's why the existing fix kept not working for
  this particular symptom — it was solving a different (real, but
  different) problem.
- **4 new keys added to `SEARCH_FIX_KEYS`** (additive — all 6 original v1.4
  keys are unchanged and still applied):
  - `HKCU\Software\Microsoft\Windows\CurrentVersion\SearchSettings\
    IsMSACloudSearchEnabled = 0` — disables cloud search for a Microsoft
    account.
  - `HKCU\...\SearchSettings\IsAADCloudSearchEnabled = 0` — same, for a
    work/school (Azure AD) account — the OneDrive for Business/SharePoint
    path.
  - `HKLM\SOFTWARE\Policies\Microsoft\Windows\Windows Search\
    AllowCloudSearch = 0` — the machine-wide policy switch, corroborated
    across multiple independent sources (thewindowsclub, elevenforum,
    kapilarya, geekrewind, tenforums all agree on name/path/values).
  - `HKLM\...\Windows Search\DisableWebSearch = 1` — the master "Do not
    allow web search" GPO's underlying registry value (confirmed via
    admx.help and Neowin/TechDirectArchive) — a stronger, more complete
    switch than `ConnectedSearchUseWeb` alone, applied belt-and-suspenders
    alongside it.
- **`fix_search()`'s log output, the final summary line, the `search_confirm`
  dialog, and the `tip_search` tooltip** were all rewritten (4 languages) to
  honestly describe BOTH causes now being fixed, and to explain *why* it's
  specifically slow right after sign-in (the actual thing Hans reported) —
  not just repeat the original "blank pane while typing" framing that no
  longer told the whole story.
- **Honesty adjustment on "no reboot needed":** several sources note a
  reboot may be needed for the cloud-search DWORDs to fully apply everywhere
  (though restarting SearchHost.exe, which this step already does, re-reads
  the same registry values fresh and should cover most cases — the app's
  architecture deliberately avoids forcing reboots where a process restart
  will do). Rather than either overclaiming certainty or forcing a reboot
  the app's own design philosophy argues against, the confirm dialog and
  final summary now both add one honest caveat: "if it's still occasionally
  slow right after signing in, sign out and back in once to be sure."
  `needs_reboot` itself is untouched — this step still never sets it,
  consistent with the existing architecture.
- New test file `tests\test_v116_search_cloud_fix.py` (26 assertions):
  every new key is present with the exact expected hive/subkey/value/data;
  all 6 original v1.4 keys are still present and unchanged (proving this
  was additive, not a regression); exactly 10 keys total; every key targets
  a hive `fix_search()`'s `_reg_hive()` actually understands; and both
  `search_confirm`/`tip_search` mention cloud search in all 4 languages.
  Also manually exercised `fix_search()` with the real (production)
  `SEARCH_FIX_KEYS` list against a scratch registry subtree end-to-end
  (outside the permanent suite) — confirmed all 10 keys write correctly,
  rc=0, and no residue after cleanup.
- Verified: full suite (v1.2 through v1.15, 398 assertions across 11 files)
  plus the new 26, all green — **428 assertions across 12 files**, counted
  from actual `py tests\...py` output. No existing test hardcoded the old
  6-key count or the old confirm/tooltip wording, so nothing broke.
- **Known limitation / honest caveat to flag back to Hans:** this fixes the
  two documented, well-corroborated causes of slow/hanging search. If it's
  *still* occasionally slow after this despite signing out and back in, the
  remaining usual suspects (not yet automated here) are: the Windows Search
  indexer still catching up after a recent index rebuild, or the "Windows
  Search" (WSearch) service itself being set to a slow/delayed startup type
  — neither of which this step touches. Worth a future step if it turns out
  to still happen.

### v1.17 (current — new "Bloatware Prevention" window, sourced from a video transcript)
Hans watched a ThioJoe video about LG bundling ad-supported McAfee into a
monitor-driver auto-install, pasted the transcript, and asked for a second
window listing Windows defaults that enable this kind of thing — reversible
toggles, with the genuinely-safe ones pre-checked ("greenlit") — plus asked
for more research on what else belongs on that list. He also dropped in a
folder, `Thio-Background-App-Notifier-master` (the same creator's *other*
tool, mentioned near the end of the video), asking whether it has real
source code and what's reusable for this app.

**The new panel** — opened via a new "🛡 Debloat" header button next to
Info:
- Every entry in a new `BLOAT_TOGGLES` list was researched and cross-
  checked against 3+ independent sources each (not guessed — this project
  got burned once already, in v1.4, shipping an incomplete registry-key fix
  that had to be revisited in v1.16) before being added:
  - **Device driver companion-app auto-install** (the video's actual
    topic) — `HKLM\SOFTWARE\Policies\Microsoft\Windows\Device Metadata\
    PreventDeviceMetadataFromNetwork = 1`. Confirmed against Microsoft's
    own DeviceInstallation Policy CSP docs, which state this policy
    "overrides the setting in the Device Installation Settings dialog box"
    — i.e. it's the literal registry backing for the checkbox shown in the
    video. **Greenlit.**
  - **Windows Consumer Features** (auto-install of Microsoft-promoted/
    suggested Store apps) — `DisableWindowsConsumerFeatures = 1` at both
    `HKLM\SOFTWARE\Policies\Microsoft\Windows\CloudContent` and its HKCU
    mirror. **Greenlit.**
  - **Silent installation of bundled apps** (Candy Crush, Disney+, Spotify,
    etc., onto the Start menu without asking) — `HKCU\Software\Microsoft\
    Windows\CurrentVersion\ContentDeliveryManager\
    SilentInstalledAppsEnabled = 0`. A distinct, more specific mechanism
    from Consumer Features, corroborated across many independent sources
    (MajorGeeks, ghacks, Winaero, others). **Greenlit.**
  - **Tips & suggestions notifications** (`SubscribedContent-338389Enabled
    = 0`) and **Start menu suggestions pane** (`SystemPaneSuggestionsEnabled
    = 0`) — same ContentDeliveryManager family, but these are ads/UI
    suggestions, not literal software installs, so they're listed but
    **not greenlit** — left for Hans's own preference rather than a safety
    call, matching his instruction to only greenlight the "100% safe"
    ones.
- **Apply = write the DWORD; revert = DELETE the value entirely** (not
  flip it to a guessed "on" number). For a Policy-backed key, the value
  simply not existing IS the actual Windows default ("not configured") —
  more correct than assuming what number Windows originally shipped with,
  and it means "switch it back on" always does the truly-correct thing.
- Checkboxes reflect **live registry state** read fresh every time the
  panel opens (not a cached/assumed state) — if a setting was already
  applied by some other means, the panel shows it correctly checked from
  the start.
- Two bulk actions, mirroring the main window's Select-all/Recommended-
  defaults pattern: **"Apply all SAFE settings"** (only the 3 greenlit
  ones) and **"Restore all to Windows defaults"** (all 5, safe and
  optional alike).
- Instant, synchronous writes — no worker thread/queue/progress bar,
  unlike the multi-minute repair steps in the main window. These are
  cheap registry flips, so the UX is a settings panel, not a "run and
  wait" step.
- New translations (13 keys × 4 languages): the header button, panel
  title/intro, per-item name + description for all 5 toggles, the two
  bulk-action button labels, the SAFE/Optional badge text, and an error
  message.

**The `Thio-Background-App-Notifier-master` question** — yes, it's real,
complete source: a C#/.NET Framework 4.8 WinForms project (`StartupScanner.cs`,
`DetectionStore.cs`, Forms, a WiX installer) that detects newly-appeared
auto-starting Windows Services and Scheduled Tasks (the two categories
Windows' own "startup app notifications" setting doesn't cover), diffing
against a stored baseline and popping a notification only when something
new shows up. **Important:** it's licensed **AGPLv3**, not something
permissive like MIT — its code can't be copied into this (or any) app
without that app inheriting AGPL's copyleft/source-disclosure obligations.
Nothing was copied; the ideas below are independent re-implementations of
publicly-known Windows mechanisms, not derived from Thio's code:
- **What's genuinely reusable as a *concept* for a future feature here:**
  the two detection categories (Services with `Start` DWORD 0/1/2 under
  `HKLM\SYSTEM\CurrentControlSet\Services\*`, and Scheduled Tasks whose
  triggers include Boot/Logon/daily-interval-1 — or, cleverer, ones with a
  *separate* repetition pattern tacked on regardless of base trigger type,
  e.g. a "one time" task that then repeats every 3 hours indefinitely,
  which `StartupTask.CheckRepititionInteval()` specifically catches) and
  the baseline/diff-and-notify-only-on-new-items pattern.
  For a Python port, Task Scheduler access should go through `schtasks
  /query /xml` (built-in CLI) parsed with the stdlib `xml.etree.
  ElementTree` (already used elsewhere in this app for SetupDiag XML) —
  **not** `pywin32`'s COM automation (`Schedule.Service`), which Thio's
  C# uses natively but which isn't a dependency here and would break the
  project's single-file, dependency-free architecture. Services enumeration
  is plain `winreg`, already a non-issue.
- **Not attempted this session** — this is a materially different feature
  shape from the repair steps and the new debloat toggles (an ongoing
  baseline-tracked watcher with its own persisted state, vs. one-shot
  actions), so it wasn't built now. Worth a dedicated future step if Hans
  wants it — e.g. as a new opt-in step that runs a scan and reports newly-
  appeared auto-start Services/Tasks in the log, or a lightweight startup-
  triggered notifier mirroring Thio's own UX.
- New test file `tests\test_v117_debloat_panel.py` (108 assertions):
  `BLOAT_TOGGLES` contents (exact hive/subkey/value/DWORD per item,
  correct greenlit/optional split); apply/revert against a scratch
  registry subtree (including proving revert deletes rather than flips,
  and that a multi-key toggle only reads as "applied" when every target
  matches); the debloat button and panel open correctly; live checkbox
  state on open; "Apply all SAFE" only checks greenlit items; "Restore
  all" reverts everything; translation completeness for all 13 new keys.
- Verified: full suite (v1.2 through v1.16, 428 assertions across 12
  files) plus the new 108, all green — **551 assertions across 13 files**,
  counted from actual `py tests\...py` output. Visually confirmed via a
  real preview window + screenshot: the header button, the panel's intro
  text, all 5 items with their SAFE/Optional badges, and the bulk-action
  buttons all render correctly and match the app's existing dark theme.

### v1.18 (current — Startup Watch: a new opt-in-by-default repair step)
Follow-up to v1.17: Hans clarified he wasn't asking to copy
`Thio-Background-App-Notifier`'s (AGPLv3) code — "it's about the idea...
I only want this kind of tool integrated in the app, if possible." So this
step builds an independent Python re-implementation of that idea — detect
newly-appeared auto-starting Windows Services and Scheduled Tasks (the two
categories Windows' own "startup app notifications" setting doesn't cover)
— **integrated as a new opt-in repair step**, reusing the existing worker/
log/summary/report pipeline, rather than a separate dedicated window/app.
That's what "integrated in the app" meant in practice: no new UI subsystem,
just one more entry in `STEPS` alongside Diagnostics.

- **`get_autostart_services()`** — pure `winreg`: every Service under
  `HKLM\SYSTEM\CurrentControlSet\Services` with `Start` = 0 (Boot), 1
  (System), or 2 (Automatic, incl. delayed). Hive/subkey are injectable
  parameters (defaulting to the real path) so tests run against a scratch
  registry subtree instead of the real HKLM.
- **`get_autostart_scheduled_tasks()`** — deliberately uses the `schtasks`
  CLI (`/query /fo csv` to list task names, then `/query /tn <name> /xml
  ONE` per task for the authoritative trigger XML), **not** `pywin32`'s COM
  automation (`Schedule.Service`) the way Thio's C# does — pywin32 isn't a
  dependency of this app and using it would break the single-file,
  dependency-free architecture that's been a hard constraint all session.
  XML element names are also locale-invariant (`<LogonTrigger>` etc.,
  always English) where `schtasks`' own *text* output is localized to
  Windows' display language — parsing XML avoids the same trap this app's
  `KW` dict already exists to work around for DISM/SFC/CHKDSK.
- **`_parse_task_autostart()`** ports the actual insight from the ThioJoe
  video/tool: a task's *base* trigger type isn't the whole story. Beyond
  the obvious Boot/Logon/Idle/Daily(-interval-1) triggers, ANY trigger can
  carry a separate `<Repetition><Interval>` — e.g. a "one time" trigger
  that then repeats every 3 hours indefinitely, which reads as harmless at
  a glance but is a genuine auto-start in practice. `_iso8601_duration_to_
  seconds()` parses the small ISO-8601 subset Task Scheduler XML actually
  uses (`PT3H`, `P1D`, `PT30M` — no full ISO-8601 parser needed).
- **Baseline/diff, not a one-shot report:** a small JSON file at
  `%APPDATA%\SystemRepairAssistant\startup_baseline.json` (created via
  `os.makedirs`, mirroring `save_report`'s Desktop-fallback pattern for
  "pick a stable, sensible location"). First run just records everything
  found as the baseline (nothing flagged as new — matching the "nothing to
  report yet" treatment already used elsewhere, e.g. `cleanup`'s SKIPPED_
  NOT_NEEDED). Every run after that flags only items whose identity key
  (normalized image path for services, full Task Scheduler path for tasks)
  wasn't in the baseline, then folds them into it — so the same item is
  never re-flagged on a later run.
- **A real performance problem found and fixed mid-implementation:** the
  first working version ran for real against this dev machine and took
  **25.3 seconds** (280 services, ~300 scheduled tasks queried one at a
  time via sequential `schtasks` subprocess calls — each call's process-
  spawn overhead dominates). Far too slow for a step defaulting ON. Fixed
  by fetching task XML **concurrently** via `concurrent.futures.
  ThreadPoolExecutor` (I/O-bound work — spawning and waiting on a process
  — parallelizes fine despite the GIL): re-measured at **9.5-9.9s**, a
  ~2.6x improvement; tried 16/24 workers too and saw no further gain past
  8, so `max_workers=8` is the default. Tooltip text was written to match
  the actually-measured "usually 5-15 seconds" rather than a guessed "a
  few seconds."
- **Default ON** (unlike Defender, which defaults off because a full scan
  takes minutes) — read-only, ~10s is comparable to DISM analyze (already
  default-on and unflagged), and it provides compounding value: every
  future run is a free "what changed since last time" check once the
  baseline exists.
- `build_summary()`: a first-run baseline (nothing to compare against yet)
  never breaks the 100%-CLEAN verdict; any genuinely new auto-start item
  does (matching how a Diagnostics finding breaks it) — the user should
  look at it, even though nothing was "fixed." `needs_reboot` is never set
  by this step (read-only, no side effects requiring one).
- New `name_startup_watch`/`tip_startup_watch` translations, 4 languages;
  no confirm dialog needed (read-only, matches Diagnostics/Analyze's lack
  of one — only steps with a real trade-off or side effect get one).
- New test file `tests\test_v118_startup_watch.py` (60 assertions):
  duration parsing, every trigger-detection case including the sneaky
  repeating-one-time-trigger one, disabled triggers/tasks, malformed XML;
  `get_autostart_services()` against a scratch registry subtree (proving
  Start=3/4 are correctly excluded); `get_autostart_scheduled_tasks()`
  with `_run_quiet` mocked; `run_startup_watch()` driven through 4
  simulated runs (baseline → nothing-new → two-new-items → absorbed);
  `build_summary()` integration; STEPS placement/default/translations.
  Three pre-existing tests needed small updates for the new step (not
  regressions — the same pattern as when Defender was added in v1.11):
  `test_v14.py`'s step-order list, `test_v111_defender.py`'s "directly
  before Diagnostics" assumption (relaxed to "somewhere before", since
  Startup Watch now sits between them), and `test_v110_qol.py`'s
  recommended-defaults expected set.
- Verified: full suite (v1.2 through v1.17, 551 assertions across 13
  files, 3 updated for the new step) plus the new 60, all green — **625
  assertions across 14 files**, counted from actual `py tests\...py`
  output. Also ran `run_startup_watch()` for real against this dev
  machine (read-only — no registry/task-scheduler writes) both before and
  after the threading fix, which is how the 25.3s → 9.5s numbers above
  were actually measured, not estimated. Visually confirmed via a real
  preview window + screenshot: the new step appears checked by default,
  directly above Diagnostics, with its tooltip rendering correctly.
- **Known limitation to flag back to Hans:** no dedicated "browse all
  detected items" view (Thio's tool has "All Startup Services"/"All
  Startup Tasks" buttons) — new items surface in the log/summary/report
  same as any other step's findings, but there's no standalone list UI.
  Worth a follow-up if he wants to browse the full baseline, not just
  what's new. Also: COM-handler scheduled-task actions (a task whose
  action is a COM object rather than a plain .exe) are detected as
  auto-starting but their target isn't resolved to an executable path —
  Thio's tool digs through `HKEY_CLASSES_ROOT\CLSID\...` to resolve those;
  this port deliberately skipped that (niche case, real complexity) for a
  reasonably-scoped first version. Hans confirmed at the start of the next
  session that both limitations should stay out of scope.

### v1.19 (current — three real usability bugs from actually using the app)
Hans's own usage of the app surfaced three genuine problems — not feature
requests, actual bugs/friction:

1. **Bloatware Prevention checkbox polarity was confusing** — "when I
   select it, it's like I switched it ON, not off as it should be." He was
   right: every item's label described the *risky Windows behaviour*
   ("Auto-install manufacturer apps for devices"), so a **checked** box
   next to that text reads naturally as "yes, auto-install is on" — the
   exact opposite of what checking it actually does (block/prevent it).
   Classic double-negative checkbox UX bug. Fixed two ways at once, since
   either alone would have been enough but together leave zero room for
   doubt:
   - **All 5 item names reworded** to describe the *protective action*
     instead of the risky behaviour: "Auto-install manufacturer apps for
     devices" → "**Block** auto-install of manufacturer apps for devices";
     "Tips & suggestions notifications" → "**Turn off** tips & suggestions
     notifications"; etc. (all 4 languages). Now a checked box reads as
     "this protection is on," matching what's actually true.
   - **A new explicit status label per row** — "● Blocked" (green) or
     "○ Windows default" (muted) — next to the SAFE/Optional badge,
     updated live on every toggle and by both bulk actions
     (`_set_debloat_status_label`). Removes any remaining ambiguity
     regardless of how the label reads.
2. **The Info panel hadn't been updated for v1.17/v1.18** — Hans asked
   directly ("Did you update the info button?") and the honest answer was
   no, same oversight class as the v1.12 addendum earlier in this session.
   Fixed: added a Startup Watch bullet to "WHAT IT CAN DO," and a new
   "BLOATWARE PREVENTION" section explaining the 🛡 Debloat button, in all
   4 languages. Also updated the "HOW TO USE IT" step 4 wording to match
   fix #3 below (buttons next to Quit, not a popup).
3. **The "Report saved" popup (v1.12) was actively annoying in daily use**
   — "I have to click it every time I want to quit the app." Removed
   entirely. In its place: **"Open Report" and "Copy Summary" now live
   directly in the bottom button bar, to Quit's left** — hidden until a
   run actually finishes with a saved report, revealed by
   `_show_report_buttons()`, hidden again by `_hide_report_buttons()` the
   moment a new run starts (the previous report no longer applies once
   the log/summary reset). No Toplevel, nothing to dismiss.
   - Packing mechanics used deliberately: `quit_btn` was already packed
     `side="right"` at construction; showing the report buttons packs
     `copy_summary_btn` then `open_report_btn`, also `side="right"` — each
     later same-side pack lands further left, so the final visual order is
     Open Report, Copy Summary, Quit, left to right, exactly as asked.
   - "Copy Summary" confirms itself by briefly flashing its own button
     label to "✓ Copied" for 1.5s (`self.after(1500, ...)`) instead of a
     popup or a separate status widget — non-modal, nothing to dismiss.
   - `_show_report_actions_dialog`, the old dialog-only `_copy_summary`,
     and 3 now-dead translation keys (`report_actions_title`, `btn_close`,
     the full-sentence `summary_copied`) were deleted outright, not left
     unreachable. `btn_copy_summary`'s English text was also shortened
     ("Copy Summary to Clipboard" → "Copy Summary") to fit the compact bar
     — NL/FR/DE were already short enough and didn't need changing.
   - The existing `needs_reboot` Yes/No/info/warning routing in
     `ask_reboot()` is completely untouched — the report buttons are only
     ever reached *after* that logic finishes without destroying the app,
     exactly like the dialog they replaced.
- Two existing tests needed small fixes, both for the same underlying
  reason: `winfo_ismapped()` is always `False` for any widget inside a
  withdrawn window (it reflects real screen mapping, not just "is this
  packed"), which every headless GUI test in this project uses. Switched
  to checking `widget.winfo_manager() == "pack"` instead, in both
  `test_v16.py` (the one surviving popup-related assertion, now checking
  the bar buttons) and the new `test_v119_report_buttons.py`. Worth
  remembering for any future headless-GUI test that needs to check
  visibility/packing state.
- `tests\test_v112_report_actions.py` was **deleted**, not left failing —
  it tested the removed popup dialog. New `tests\test_v119_report_buttons.py`
  (39 assertions) replaces it. `tests\test_v117_debloat_panel.py` extended
  (+13 assertions) with status-label coverage and a check that every item's
  English name starts with an action verb ("block"/"turn off"), so a
  future edit can't silently reintroduce the polarity bug.
- Verified: full suite (v1.2 through v1.18, 625 assertions across 14
  files, 2 fixed for the same `winfo_ismapped()` reason above) plus the
  new/extended assertions, all green — **648 assertions across 14 files**
  (one file removed, one added — net count unchanged), counted from actual
  `py tests\...py` output. Visually confirmed via a real preview window +
  screenshots: the debloat panel's reworded labels + green/muted status
  pills read unambiguously, and — most importantly — Open Report/Copy
  Summary now sit directly next to Quit with zero popup in the way.

### v1.20 (current — Search Fix, take 3: restart the SERVICE, not just the window)
Hans reported the v1.16 fix still wasn't working, with a screenshot: type in
the search box, the results pane goes completely blank, wait a bit, try
again, and it recovers on its own — the *exact* original symptom, as if the
registry changes hadn't done anything.

Researched properly again rather than guessing further tweaks. The Microsoft
Q&A/community threads on this exact "blank search pane, recovers after a
wait" pattern converge on one thing our fix never touched: **`fix_search()`
was only ever restarting `SearchHost.exe`/`SearchApp.exe` — the UI shell —
never the underlying "Windows Search" (WSearch) SERVICE**, which is what
actually holds the index and serves results, and can hold onto stale
settings or simply be slow/stuck independent of the UI layer. Multiple
independent troubleshooting sources list `net stop wsearch` / `net start
wsearch` as the standard next step precisely when a UI-only restart hasn't
resolved this — safe and Microsoft-documented (no data loss; the indexer
just resumes).

- **`fix_search()` now stops and restarts the WSearch service**, in this
  order, *before* touching the UI processes: `net stop wsearch /y` → `net
  start wsearch` → a ~2s pause (new `sleep_fn` parameter, defaults to
  `time.sleep`, injectable for tests — same pattern as `_prewarm_search`)
  → then the existing `SearchHost.exe`/`SearchApp.exe` taskkill → prewarm.
  The order matters: restarting the backend before the UI reconnects to it
  avoids the UI briefly talking to a half-restarted service.
- Progress milestones redistributed to make room for the new step: registry
  writes now span 0-60% (was 0-80%), service restart lands at 75%, UI
  process restart at 90%, prewarm still finishes at 100%.
- Log output and the final summary both now explicitly say "Windows Search
  service AND the search window" instead of just "the search process," so
  the report is honest about what actually happened. `search_confirm` (all
  4 languages) updated the same way — one added clause, not a rewrite,
  since the underlying diagnosis (web content + cloud content search) from
  v1.16 is still correct, this was a gap in how thoroughly the fix
  *applied* that diagnosis, not a wrong diagnosis.
- Failure handling is unchanged in spirit: if `net stop`/`net start`
  wsearch fails (e.g. already stopped, or — as hit while smoke-testing
  this from a non-elevated dev shell — access denied without admin), it's
  logged as a non-fatal note and the step continues to the UI restart and
  prewarm regardless, same graceful-degradation pattern already used
  everywhere else in this file. In the real app (self-elevated via UAC,
  same as DISM/SFC/every registry write already requires), this succeeds
  normally.
- New test file `tests\test_v120_search_service_restart.py` (12
  assertions): exact command ordering (stop → start → sleep → both
  taskkills, service restart strictly before UI restart), the precise
  `net stop wsearch /y` / `net start wsearch` command lines, the 2-second
  sleep via the injectable `sleep_fn`, progress milestones, log/summary
  wording, and that `restart=False` never touches the service or any
  process at all. `test_v16.py`'s Part 3 (the one other place that
  exercises `fix_search(restart=True)`) updated for the new call count and
  extended with its own service-restart assertions rather than just
  loosening the old exact-count check.
- Verified: full suite (v1.2 through v1.19, 652 assertions across 15
  files, 1 updated for the new call count) plus the new 12, all green —
  **664 assertions across 15 files**, counted from actual `py
  tests\...py` output. Also ran `fix_search()` for real (registry
  redirected to a scratch key, but the actual `net stop/start wsearch` and
  `taskkill` commands were real, not mocked) to confirm the non-elevated-
  shell failure mode is handled gracefully exactly as designed, in ~2.8s.
- **Known limitation to flag back to Hans if this still doesn't fully
  resolve it:** the Microsoft Q&A research also surfaced a *different*,
  unrelated cause of the identical "blank pane, recovers after a wait"
  symptom on Windows 11 25H2 — a specific bad cumulative update
  (KB5070311) with a known shell/theme rendering bug, fixed only by
  uninstalling that update. This app deliberately does not auto-detect or
  offer to uninstall Windows updates (too version/build-specific and too
  risky for this app's "safe, reversible settings only" scope) — but if
  the service-restart fix here still doesn't help, checking Windows Update
  history for that KB (or just recent updates in general) would be the
  next thing to look at by hand.

### v1.21 (current — 2 more Debloat items, from a second "RAM-hogging services" video)
Hans shared a second video listing 5 Windows services/settings it claims are
"eating your RAM": SysMain (already declined last step), Connected User
Experiences and Telemetry (DiagTrack), Delivery Optimization, Windows
Search indexing, Diagnostic Policy Service, and Memory Compression. Asked
directly: "Should we add this or is this the same thing as before? Can I do
these without creating problems?"

**Researched each of the 5 individually rather than porting the video's
claims** (same discipline as the SysMain check last step) — this was
explicitly *not* "the same as before": the batch was a genuine mix, not
uniformly dubious like SysMain alone. Verdict per item, presented to Hans
before writing any code:

- **Windows Search indexer — rejected.** Disabling it genuinely breaks
  file-content search (Start menu app/settings search keeps working, but
  searching inside documents degrades significantly). Also: this is the
  *exact same service* (`WSearch`) the v1.20 Search Fix step exists to
  make work *better* — adding an option to kill it entirely in the same
  app would be directly self-contradictory.
- **Diagnostic Policy Service — rejected.** Multiple independent sources
  confirm disabling it breaks Windows' built-in troubleshooters and
  `powercfg /batteryreport`; more than one explicitly calls it "a blunt
  workaround," not a real recommendation.
- **Memory Compression — rejected, and flagged to Hans as actively
  backwards advice.** Researched the specific claim ("if you're on 4-8GB,
  disable this") against how memory compression actually works: it's most
  beneficial on LOW-RAM systems (lets more data fit in RAM before paging
  to disk) and only questionable to disable on 32GB+ systems where memory
  pressure is rarely hit. The video tells its target audience (low-RAM
  users) to do the one thing likely to hurt them. Not added, and called
  out explicitly rather than silently skipped, since this is
  misinformation worth correcting.
- **Delivery Optimization — legitimate, added.** Not a hidden registry
  hack — it's literally the same toggle as Settings > Windows Update >
  Delivery Optimization > "Allow downloads from other PCs." Real, honest
  trade-off (lose peer-to-peer update sharing) rather than the video's RAM
  number, which is likely inflated.
- **DiagTrack telemetry — legitimate, added, but reframed.** The
  well-corroborated, low-risk way to do this is Microsoft's own documented
  Group Policy control, not stopping the DiagTrack service the way the
  video does it (a stopped service is exactly what the video itself warns
  can get silently restarted). Framed around privacy, not the video's
  RAM-savings claim.

Hans confirmed via a follow-up question: add both legitimate items, skip
the 3 rejected ones.

- **`delivery_optimization`** — `HKLM\SOFTWARE\Policies\Microsoft\Windows\
  DeliveryOptimization\DODownloadMode = 0` (HTTP only, no peer-to-peer
  sharing in either direction). Fits the existing registry-DWORD toggle
  machinery exactly as-is — no new "service" plumbing needed, unlike what
  SysMain would have required. Marked `"safe": False` ("Optional") since
  losing P2P sharing is a real, if small, functional trade-off — doesn't
  meet the "zero functional downside" bar the 3 greenlit items meet.
- **`diagtrack_telemetry`** — `HKLM\SOFTWARE\Policies\Microsoft\Windows\
  DataCollection\AllowTelemetry = 1` ("Required" diagnostic data — the
  same Group Policy IT departments use), not the DiagTrack *service* being
  stopped. This is a deliberate, better-than-the-video design choice: a
  policy value is enforced and can't be silently reverted by Windows the
  way a stopped service can (the exact failure mode the video's own
  script warns about — "if you leave that on, Windows will just restart
  the service behind your back"). Also marked `"safe": False` — a privacy
  choice, not a "you lose nothing" fix, consistent with how Tips/
  Suggestions are categorized.
- Both new item names follow the v1.19 polarity-fix convention (describe
  the *protective action*, not the risky behaviour) — "Turn off sharing
  Windows Update downloads with other PCs," "Reduce Windows diagnostic
  data to the required minimum" — so a checked box still reads as "this
  protection is on."
- `debloat_intro`'s explanation of the non-SAFE items was widened from
  "ad/suggestion preferences" to "privacy, bandwidth, or ad/suggestion
  preferences" (4 languages) so it accurately describes what's now in the
  panel — the panel now covers a bit more than pure bloatware/unwanted-
  install prevention, and the intro should say so honestly rather than
  quietly stretch the original framing.
- Two existing tests updated for the new item count (7, not 5) and the two
  new entries' exact key data — `test_v117_debloat_panel.py`'s hardcoded
  `{5 ids}` set and its action-verb allowlist (added "reduce" alongside
  "block"/"turn off," since "Reduce Windows diagnostic data..." is a
  legitimate protective-action phrasing the earlier check didn't
  anticipate).
- Verified: full suite (v1.2 through v1.20, 664 assertions across 15
  files, 1 file extended for the new items/count) all green — **690
  assertions across 15 files**, counted from actual `py tests\...py`
  output. Visually confirmed via a real preview window + screenshot
  (redirected to a scratch registry subtree): both new items render with
  the "Optional" badge (not "✓ SAFE"), reworded action-verb names, and
  honest descriptions that don't repeat the video's RAM-savings framing.

### v1.22 (current — GitHub prep: wrench reverted to vector, no third-party content)
First step of putting this project on GitHub as a public, open-source repo
(following a general "make an app public" checklist). Step 2 of that
process — a strict privacy/content scan of the whole project folder before
anything gets published — turned up two things that don't belong in a
public repo, both handled this step:

- **`Thio-Background-App-Notifier-master/`** (958 KB) — another developer's
  actual AGPLv3-licensed project, kept on disk since v1.18 purely as design
  reference for the Startup Watch feature (confirmed then, and reconfirmed
  now: never imported/used by our code — an independent reimplementation).
  Keeping someone else's copyleft-licensed source physically inside this
  repo's folder was a licensing footgun even though it was never committed.
  **Deleted from disk.**
- **The wrench reference media and the embedded frames derived from it** —
  `3D-Wrench.mp4`, the `.gif`, and `3D-Wrinch.jpg` (the v1.14 photo-wrench's
  source material) were deleted from disk. More importantly, the ~1.9 MB of
  base64 PNG frames already extracted from that video and baked into
  `system_repair.py` itself (the actual shipped wrench animation, v1.14
  through v1.21) were **reverted back to the v1.13 hand-drawn vector
  wrench** — the scan flagged that `3D-Wrinch.jpg`'s EXIF carried an
  embedded AI-generation provenance signature, meaning the video's
  redistribution rights were unclear. Rather than resolve that question,
  the simpler and safer call was to drop the photo-based approach entirely
  before the first public release: the vector wrench is 100% hand-authored
  geometry, with zero rights questions.
- **What came back:** the exact v1.13 implementation — `WRENCH_HANDLE`/
  `WRENCH_HANDLE_HIGHLIGHT`/`WRENCH_HEAD`/`WRENCH_GEAR_TICKS` (the
  asymmetric adjustable-wrench silhouette with a diagonal jaw top and a
  compact worm-gear detail), `_rotate_points()`/`_project_points()` (the
  vertical-axis foreshortening spin), and `_draw_wrench()` redrawing
  polygons directly on the canvas with a two-tone highlight/shadow tint
  derived from whatever state colour is active. Breathing and the clean-
  finish pulse both go back to animating the wrench's own scale/fill colour
  directly (`_draw_wrench(0, color, scale_mult=...)`), rather than the
  v1.14-era `self.wrenchbox` border-glow workaround that existed
  specifically because a *photo* can't be cheaply recoloured — a vector
  shape can, so that workaround is no longer needed.
- **A subtle correctness point worth recording:** v1.19/v1.20 had fixed a
  "visible jump" bug in the *border*-based breathing by starting its phase
  at `-π/2` instead of `0.0` (because that formula was `0.5 + 0.5·sin(phase)`,
  where `phase=0` sits at the *midpoint*, not the resting value). The
  restored *scale*-based breathing uses a different formula
  (`1.0 + 0.02·sin(phase)`), where `phase=0` already gives exactly `1.0` —
  the neutral resting scale. Copying the border version's `-π/2` fix over
  blindly would have been wrong here (it would have *introduced* a jump
  instead of preventing one). Restored the original, formula-correct
  `phase=0.0` starting point instead of assuming the more recent fix
  still applied.
- `system_repair.py` shrank from ~1.9 MB back to ~196 KB.
- `tests\test_v114_wrench_photos.py` **deleted** (tested the now-removed
  photo mechanism) — replaced by `tests\test_v122_wrench_vector_revert.py`
  (41 assertions): rotation/projection math, the asymmetric geometry,
  widget-level shading and foreshortening (quarter-turn narrows, half-turn
  returns to full width), a direct check that breathing's first tick draws
  at the neutral scale with no jump, the pulse settling on the exact GOOD
  colour, `start()` integration, and explicit confirmation that
  `WRENCH_FRAMES_B64`/`_decode_wrench_frames`/`_set_wrench_frame`/
  `_on_wrench_canvas_configure` are actually gone, not just unreachable.
  `tests\test_v19_polish.py` updated for the restored attribute names
  (`_wrench_angle` instead of `_wrench_frame_idx`) and the restored
  canvas-fill-based colour check (instead of reading
  `wrenchbox["highlightbackground"]`).
- Also cleared `dist/system_repair.exe` and a stale saved report file
  (`dist/SystemRepair_2026-08-17_12-50.txt`) while rebuilding — that report
  was flagged separately in the same privacy scan (real personal paths and
  real installed-software names from an actual run), and doesn't belong in
  the repo regardless of the wrench question.
- Verified: full suite (v1.2 through v1.21, 690 assertions across 15 files,
  1 file removed, 1 replaced, 1 updated) plus the new 41, all green — **705
  assertions across 15 files**, counted from actual `py tests\...py`
  output. Visually confirmed via a real preview window + screenshots: the
  vector wrench renders correctly at idle (muted grey) and while running
  (amber, mid-rotation, highlight sheen visible) — matches the v1.13
  appearance exactly.
- **Still open for the GitHub prep itself:** the rest of the checklist
  (license choice, `.gitignore`, root tidy-up, `requirements.txt`/code
  portability — including the hardcoded `D:\Dev\Windows_System_Repair`
  absolute path in all 15 test files' `sys.path.insert`, found during the
  same scan — README, CONTRIBUTING/SECURITY/CODE_OF_CONDUCT, issue
  templates, first commit, repo creation, and the release) hasn't happened
  yet — this step only cleared the two content blockers the privacy scan
  raised.

### v1.23 (current — new 3D wrench, original artwork)
Hans found the hand-drawn vector wrench of v1.22 "extremely ugly" (Tk's canvas has no anti-aliasing, so
it was jagged and blobby). The photo version of v1.14-v1.21 could not come back — its source video's
rights were unclear — so the replacement had to be artwork Hans owns.

- **First attempt, dropped:** a wrench modelled in code (signed-distance functions, ray-marched, lit
  like metal). Technically clean and smooth, but Hans judged the shape "deformed". Not published.
- **What worked:** Hans generated his own wrench with Grok Imagine from his own prompts. Lessons:
  - A mirror-polished gold wrench on a grey studio background could not be cut out: the polished head
    reflected the grey background (same colour), so a colour key ate the jaws and left holes.
  - The fix was in the prompt, not the code: **satin/matte finish + a flat pure-green background +
    no floor, shadow or glow**. That cuts out cleanly (green is unmixed from edge pixels, so there is
    no halo, and the hanging hole and worm-gear window are really transparent).
- **`tools/make_wrench_frames.py`** (build-time only; needs ffmpeg, numpy, scipy, Pillow): extracts the
  video frames, keys out the green, aligns every frame on the handle axis (the head swings, the handle
  does not), crops to a common box, scales to 300 px tall, builds recoloured copies (muted steel for
  idle, green for a clean finish), quantises the PNGs to 200 colours (about 4-6 KB each) and writes
  them into `system_repair.py` between the `WRENCH FRAMES BEGIN/END` markers (`embed` command).
  The raw Grok files live in `Wrench\` (git-ignored, not published).
- **Frame sets:** `spin` (32 frames = one full turn; the video turns once every ~91 frames), `sway_gold`
  / `sway_steel` / `sway_green` (5 frames, -8..+8 degrees), `pulse` (6 gold-to-green crossfade frames).
  About 310 KB of PNG, 650 KB for `system_repair.py` in total.
- **Behaviour kept from earlier versions:** idle (grey, now a gentle sway instead of the old size
  wobble), spin while running, gold when issues were found, gold-to-green crossfade then green on a
  clean finish. The colour language is real recoloured frames, not the border glow of v1.14.
- Tests: `test_v122_wrench_vector_revert.py` deleted (it tested the removed vector code),
  `test_v123_wrench_frames.py` added, `test_v19_polish.py` updated.

### v1.24 (current — Stop button)
Hans started a repair to look at the new wrench and noticed there was no way to stop it.

- **Design: what may be cut off.** A repair that is interrupted at the wrong moment can leave Windows
  half-changed, so Stop is deliberately not "kill everything":
  - DISM, SFC, CHKDSK, DNS flush (commands run through `run_command_stream`): the process **tree** is
    killed at once (`taskkill /T /F`; DISM starts child processes).
  - Defender quick scan: killed by image name (`MpCmdRun.exe`, named in the step's `stop_image`).
  - Windows Update reset, search fix, temp/empty-folder cleanup, Startup Watch, diagnostics: **never
    interrupted** — they are short, and stopping the WU reset between "stop services" and "restart
    services" would leave services off. The worker just stops before the next step.
  - Pressing Stop during the very last step changes nothing: the run was complete.
- **`RunControl`** is shared between the window and the worker thread. Gotcha found by the tests: the
  worker can see a killed command end a split second before the Stop thread has finished recording
  the kill, so "cancelled" is now recorded *before* the `taskkill` runs.
- **Honest reporting:** `build_summary(results, stopped, cancelled, total)` adds "RUN STOPPED BY USER —
  n of m step(s) completed" and names the cancelled step; a stopped run is never "100% CLEAN", never
  shows 100 %, and the wrench parks in gold. A needed reboot (WU reset finished before the Stop) is
  still recommended.
- **UI:** a dark-red Stop button next to Start (disabled and grey when idle), a confirm box, a
  "Stopping…" state, translated in EN/NL/FR/DE; the Info panel's "how to use it" mentions it (the
  lesson of the v1.12 addendum: the Info text is easy to forget).
- Known, unchanged: `run_command_stream` reads in 64-byte chunks, so a command that prints very little
  can show its lines a little late. Not a problem for DISM/SFC/CHKDSK, which print constantly.
- Tests: `test_v124_stop_button.py` (76 assertions, real child processes). Whole suite: 16 files,
  784 assertions.

### v1.25 (current — Diagnostics explains failed Windows updates)
Hans: the December 2026 cumulative update (KB5143579) kept failing with 0x800f081f, and running the app
(WU reset, DISM) changed nothing.

- **Real cause, from the logs:** not corruption (DISM's own repair pass found 0 corruptions). The update
  needed the base (10.0.26100.1) **en-GB language resource** components — "Could not find
  ...Resources, version 10.0.26100.1, ... culture 'en-GB'" — but the PC is en-US only. Leftover
  registration of an English (UK) language pack whose files are gone. Nothing the app's repair steps
  can fix; the fix is to add English (United Kingdom) in Settings and retry, or Settings > System >
  Recovery > Fix problems using Windows Update (in-place reinstall, keeps files and apps).
- **Why the app missed it:** Diagnostics read only the tail of the *current* CBS.log and only looked for
  "cannot repair member file". Windows had rotated the failure into `CbsPersist_*.log` within minutes,
  and later deleted those files altogether.
- **Change:** `scan_update_failures()` reads CBS.log + the 4 newest `CbsPersist_*.log` (last 30 days),
  finds "Exec: Processing complete ... Identifier: KBxxxx [HRESULT = 0x8...]" failures and the
  "Could not find <component> ... culture 'xx-YY'" lines. The diag output gets `UpdateFail=` and
  `MissingLang=`; the summary names the language ("English (United Kingdom) [en-GB]") and breaks the
  clean verdict; the final dialog adds translated advice (`hint_update_lang` / `hint_update_failed`).
  Compressed `.cab` persist logs are not read (stdlib cannot open them).
- **Gotcha while checking this PC:** PowerShell's `Get-PSDrive C` reported 0 GB free (empty value when not
  elevated); `Get-Volume` gave the real 509 GB. Use Get-Volume.
- Tests: `test_v125_update_diag.py` (31 assertions). Whole suite: 17 files, 815 assertions.

**Correction after the release (13 December 2026): the diagnosis above was incomplete.**
- The same error can also mean that Windows' own base files are missing from the component store, in many
  languages at once, including the language Windows was installed in. Adding a language does not help then.
  DISM can still report 0 corruptions.
- **Known flaw in v1.25:** in that case Diagnostics prints one line per language and advises adding all of
  them, which is useless advice. The final dialog shows the same list.
- **Proposed fix (built in v1.26, see below):** when components are missing in more than a couple of languages, or in the
  system language, report "Windows' base files are missing" and point to Settings > System > Recovery > Fix
  problems using Windows Update. Shorten the list in the log to a count and a few examples. Keep the "add this
  language" advice only for one or two non-system languages. Add a test with a many-language log.
- In that case, Settings > System > Recovery > Fix problems using Windows Update is the way to repair it.

### v1.26 (current — correct advice when Windows' base files are missing)

Built on 20 December 2026, commit e26decf. Fixes the known flaw in v1.25 described above.

- When an update fails with 0x800f081f and files are missing in more than two languages, or in the language
  Windows was installed in, Diagnostics reports that Windows' own base files are missing. It points to
  Settings > System > Recovery > Fix problems using Windows Update.
- The log shows a count and three examples instead of one line per language.
- The "add this language" advice stays for one or two extra languages.
- Tests: `test_v125_update_diag.py` extended. Whole suite: 17 files, 836 checks, all passed.

### v1.27 (current — "Speed up" window)

Built on 30 December 2026. Not committed or published when this was written. Idea from a batch file Hans uses.

- **New "⚡ Speed up" button and window** (`SPEED_TOGGLES`, `show_speed_panel`), five switches: animations and
  shadows, transparency, submenu delay, background game recording, pictures and news in the search box. A
  shortcut opens the Startup apps page in Settings.
- **Undo works differently from Debloat.** Debloat deletes its policy values. These are ordinary personal
  settings, so the originals are saved first in `%APPDATA%\SystemRepairAssistant\speed_backup.json`, and
  switching off restores exactly those values. If the backup cannot be written, nothing is changed.
- "Put my settings back" only touches items with saved originals, so a setting that was already fast stays.
- The Debloat and Speed up windows share `_open_toggle_panel` and `_add_toggle_row`.
- **Debloat:** `SoftLandingEnabled` added to tips & suggestions, `SubscribedContent-338388Enabled` to Start menu
  suggestions. Anyone who had these two on must tick them again.
- **Header bug found while testing:** the French button texts pushed the new button out of the window, and long
  status text hid the percentage. The status text now has its own line, and the minimum window size is 850x700.
- Tests: `test_v127_speed_panel.py` (63 checks). Whole suite: 18 files, 899 checks, all passed.
- The .exe was built with PyInstaller 6.22.2. Hans tried the transparency switch and "Put my settings back" in
  it on his own PC, and reported that it works. The other four switches were only tested on scratch keys.

---

## 4. Design decisions worth remembering

- **Multi-language keyword matching (EN/FR/NL):** DISM/SFC/CHKDSK output is
  localized, so the summary detects result phrases in all three languages.
  If a phrase isn't recognized, the step falls back to
  "finished with exit code N — check the log" instead of guessing.
- **Threading model:** commands run in a daemon worker thread; the GUI
  polls a `queue.Queue` every 100 ms (`.after`). Never touch tkinter
  widgets from the worker thread.
- **Overall % =** (completed steps × 100 + current step %) / selected steps.
- **Deliberately excluded** (researched and rejected): registry cleaners
  (risk, no benefit), routine `netsh winsock reset` (last-resort fix, forces
  reboot), automated SoftwareDistribution reset (too aggressive for a
  maintenance tool).
- **Reboot:** `shutdown /r /t 5` with a message; "No" postpones and offers
  "Run again".
- **needs_reboot is NOT the same as "issues found":** `build_summary()`
  returns `(text, needs_reboot)`. `needs_reboot` is True only when a WU
  Reset actually applied or a servicing reboot was already pending — every
  other step (DISM, SFC, CHKDSK, cleanup, diagnostics, search fix) never
  triggers the reboot question, even when it reports a problem. Conflating
  these two was the v1.6 reboot-prompt bug (see §5).
- **Translation boundary:** the interface (labels, buttons, dialogs, Info
  panel, the one-line result headline) is translated into EN/NL/FR/DE via a
  `TR` dict + `tr(key, lang, **fmt)` helper (English fallback, then key
  fallback). The detailed results log and `build_summary()`'s bullet lines
  stay English on purpose — they're interleaved with Windows' own
  DISM/SFC/CHKDSK output (which prints in the OS's language, outside our
  control), and English also keeps the `"100% CLEAN" in summary` detection
  and the saved report stable.
- **Vector animations, no image assets:** both the per-step spinner and the
  big wrench are drawn with `tk.Canvas` primitives and redrawn every tick —
  no PIL/Pillow dependency, keeps the app a single dependency-free file.
  The wrench "turns on its own axis" via foreshortening (`x *= cos(phase)`,
  `y` constant) rather than a flat 2D rotation — see `_project_points()`.

## 5. Bugs encountered and their root causes

1. **`'pyinstaller' is not recognized`** — pip's Scripts folder wasn't in
   PATH. Cure: always call it as `py -m PyInstaller ...` (module form,
   capital P/I). Baked into build.bat.
2. **Start/Quit buttons clipped** (v0) — tkinter pack order; see v1.0 above.
3. **build.bat died silently after the checks** — an unescaped `)` in
   `echo ... problem(s) found` *inside a parenthesized `if (...) block`*
   terminated the block early and broke cmd's parser. Cure: rewrote the
   whole script with `goto` labels (no multi-line blocks), escaped the
   remaining text as `problem^(s^)`, and added an unconditional `pause` at
   `:the_end` so every exit path leaves the window readable.
4. **Top-level read-only temp files weren't deleted** (v1.3) — the
   chmod-then-retry logic for locked/read-only files only existed on the
   nested-file path (`_delete_tree_contents`), not the top-level scan loop
   in `clean_temp_files`. Cure: extracted a shared `_unlink_force()` used by
   both paths. Found via a test that planted a real read-only file at the
   temp root, not just nested ones.
5. **Reboot prompt fired after every run, even when nothing needed one**
   (v1.6, reported by Hans after real use) — `ask_reboot()` decided whether
   to ask based on `all_clean`, which goes False for lots of things that
   never need a reboot (a CHKDSK error, a completed SFC repair, a failed
   step). Cure: separated `needs_reboot` from `all_clean` entirely — see
   design decision above.
6. **Search-box fix left the very next search cold** (v1.6, reported by
   Hans) — killing SearchHost/SearchApp and waiting for Windows to lazily
   relaunch them meant the user's own next search cold-started, briefly
   showing placeholder grey icons. Cure: `_prewarm_search()` opens Search
   itself right after the restart (simulated Win+S), waits ~3 s, closes it
   (simulated Esc) — so SearchHost is already warm by the time the user
   opens it themselves.
7. **Readonly ttk.Combobox ignored plain `configure()` colours** (v1.5,
   reported by Hans: language dropdown was white-on-light-grey, unreadable)
   — a combobox in `state="readonly"` draws its field through that STATE,
   not the base style. Cure: `style.map("Lang.TCombobox", foreground=
   [("readonly", FG)], fieldbackground=[("readonly", FIELD)], ...)` plus
   option-database colours for the popup Listbox. Verified via
   `style.lookup(..., ["readonly"])` returning the intended colours, not
   just eyeballing it.
8. **`winfo_width()`/`winfo_height()` return 1, not 0, before a window is
   mapped** (v1.7, found by a finer-grained wrench test, not by Hans) — the
   existing fallback pattern `cv.winfo_width() or 90` silently never
   triggers in that case because `1` is truthy in Python. Cure: explicit
   `w if w > 1 else 90` check. Worth grepping for elsewhere if any future
   canvas-sizing code reuses the `... or default` idiom.

## 6. Lessons learned (for future projects)

- In cmd batch, avoid parenthesized `if/for` blocks for anything
  non-trivial; `goto` flow is old-fashioned but unbreakable. Watch for
  `(`/`)` inside `echo` text. Always end with `pause`.
- PyInstaller: prefer `py -m PyInstaller`; the first build is slow, rebuilds
  are fast; Windows Defender may quarantine a fresh one-file exe — check
  Protection History / exclude the `dist` folder if the exe vanishes.
- tkinter: pack bottom bars before expanding widgets; `tk.PhotoImage(data=...)`
  accepts base64 PNG (Tk 8.6+), handy for single-file apps.
- Console tools on Windows may output UTF-16-ish bytes and use `\r` for
  in-place progress — read raw bytes, split on CR|LF, strip nulls.
- Localized Windows = never parse only English phrases; always keep an
  exit-code fallback.
- **Test discipline for a repair tool that mutates live system state:**
  every test in this project that would otherwise kill a real process,
  write a real registry key, pop a real dialog, or trigger a real reboot is
  monkeypatched (module-level function reassignment, e.g. `sr._run_quiet =
  fake_run_quiet`) or redirected to a scratch key/throwaway directory, with
  an explicit cleanup + "confirmed no residue" check afterward. This let
  real bugs surface (the reboot-prompt logic, the readonly-file bug) without
  ever touching Hans's actual PC state during test runs.
- **ttk readonly widgets need `style.map(...)`, not `style.configure(...)`,**
  for state-dependent colours (`state="readonly"`/`"disabled"` etc. draw
  through their own state, ignoring the base style config).
- **A withdrawn/unmapped Tk window's `winfo_width()`/`winfo_height()` return
  1**, not 0 — any "or default" fallback pattern must check `> 1`, not just
  truthiness, or it silently does nothing on a not-yet-realized window.
- **i18n architecture that scaled well:** a flat `TR = {key: {lang: text}}`
  dict + a single `tr(key, lang, **fmt)` helper (English fallback, then key
  fallback) was enough for a 4-language, ~40-key UI without a translation
  framework dependency — but deciding up front what NOT to translate (the
  log, interleaved with the OS's own localized command output) avoided a
  half-translated mess.
- **Vector Canvas animations (rotating arcs, a foreshortening wrench) beat
  pulling in PIL/Pillow** for a single-file PyInstaller app — redraw-every-
  tick with plain polygons/ovals is simple, dependency-free, and easy to
  unit-test (pure coordinate math, separate from the Tk drawing calls).

## 7. Known limitations / notes

- The summary's keyword matching covers EN/FR/NL; an unusual Windows
  language falls back to exit-code reporting (harmless, still accurate).
- `restorehealth` commonly stalls at ~62% for several minutes — normal.
- Full run of all eleven steps: roughly 15–40 minutes depending on the PC
  and which of SFC/CHKDSK/WU-Reset are ticked (all three are opt-in/off by
  default specifically because they're slow).
- **This app has now been run for real by Hans on his own Windows 11 PC**
  (not just syntax/logic-tested) — the v1.6 fixes (reboot prompt, search
  pre-warm) came directly from his real-run feedback, and the v1.7 wrench
  redesigns came from real screenshots he took of the running exe.
- Still not stress-tested end-to-end on a genuinely broken PC: the WU Reset
  step's actual effect on a real update failure, and whether the search
  pre-warm reliably avoids the grey-icon flash on every machine/Windows
  build (Win+S is a stable shortcut, but not literally proven on every
  Windows 11 revision).
- The wrench animation's spin speed (`0.12` rad/tick @ 40 ms) and size
  (`scale = min(w,h)/62.0`) are first-pass values — Hans hasn't yet given
  feedback on whether the speed/size feels right in the final vertical-axis
  version.

## 8. Roadmap ideas

**Already done, from earlier "roadmap" entries in this file:** temp-file
cleanup, `ipconfig /flushdns`, a step-status indicator (turning circle +
green check), and the Defender quick scan (`MpCmdRun.exe -Scan -ScanType 1`,
dynamic path resolution, 0x800106BA disabled-Defender handling) are all
shipped (v1.2/v1.3/v1.11). A circular percentage dial was considered but not
built — the numeric `%` + two progress bars were kept.

**Still open, in roughly the order they came up / seem highest-value:**
- **DISM `/RestoreHealth /Source:<path> /LimitAccess`** fallback for when
  plain `/RestoreHealth` can't reach Windows Update — opt-in, user supplies
  a mounted ISO/install.wim of the matching Windows version.
- **`netsh winsock reset`** as an opt-in, reboot-aware step (effectiveness
  for update-connectivity issues was flagged as unverified in the v1.3
  research — would need its own confirm dialog like WU Reset/Search Fix).
- **Deep-link to "Fix problems using Windows Update"** (Settings > System >
  Recovery, `ms-settings:recovery`) as the documented true last resort when
  DISM+SFC and WU Reset both fail.
- **Translate the detailed summary bullet lines** (currently deliberately
  English — see design decisions in §4) if Hans decides he wants that
  despite the log-consistency tradeoff.
- **"Rebuild search index"** as a companion to the search-box fix (stops
  `WSearch`, clears the index, restarts it) — covers the "search finds
  nothing" complaint, which is a different problem from "search is blank/
  slow" (already fixed).
- **"Schedule monthly" button** (creates a Task Scheduler entry) — original
  idea, still not built.
- **Report history folder** instead of dumping timestamped files directly
  on the Desktop — original idea, still not built.
- Wrench animation tuning (speed/size) once Hans has watched a few real
  runs of the new vertical-axis version.

---
*End of session notes — System Repair Assistant v1.27*
