# Changelog

All notable changes to System Repair Assistant are documented here, newest first.

## v1.22 — GitHub prep

- Removed a third-party reference project (`Thio-Background-App-Notifier`, AGPLv3) that was kept for design reference only — never imported or used by this app's code, but not appropriate to ship in a public repo.
- Reverted the wrench animation to a hand-drawn vector shape, replacing the v1.14–v1.21 photo-frame version whose source video's rights/provenance were unclear. Zero image/video assets now; the app stays a single, dependency-free `.py` file.
- General repo cleanup ahead of the public release: license, `.gitignore`, portable test paths, `requirements.txt`.

## v1.21 — Two more "debloat" toggles

- Added **Delivery Optimization** (disable peer-to-peer Windows Update sharing) and **DiagTrack telemetry** (reduce diagnostic data to the required minimum) to the Bloatware Prevention panel.
- Researched 5 claims from a "RAM-hogging services" video individually; rejected 3 (disabling the Search indexer, Diagnostic Policy Service, or Memory Compression causes real harm — Memory Compression especially, since disabling it hurts low-RAM systems the most, the opposite of the video's advice).

## v1.20 — Search Fix, take 3

- `fix_search()` now also stops and restarts the Windows Search (WSearch) **service**, not just the search UI process — the actual fix for search staying blank/slow after the earlier attempts.

## v1.19 — Usability fixes from real use

- Fixed confusing checkbox polarity in the Bloatware Prevention panel (checking a box now clearly means "this protection is on").
- Updated the Info panel to reflect recent features.
- Replaced the "Report saved" popup (which required a click every time) with **Open Report** / **Copy Summary** buttons directly in the button bar.

## v1.18 — Startup Watch

- New opt-in-by-default step: detects newly auto-starting Windows Services and Scheduled Tasks since the last run, comparing against a saved baseline. Read-only.

## v1.17 — Bloatware Prevention panel

- New "🛡 Debloat" window with reversible toggles for Windows behaviors that enable driver bundleware, Store app suggestions, and silently-installed apps. Safe items are pre-checked; live registry state is read on open.

## v1.16 — Search Fix, take 2

- Identified and fixed a second, distinct cause of slow/blank search: cloud content search (OneDrive/SharePoint/Azure AD results folded into local search). Four new registry keys added, on top of the original fix.

## v1.15 — Scrollbar restyle

- Flatter, lightly-tinted scrollbar (no arrow buttons, three-stage hover/press feedback), also exported as a standalone reusable module (`dark_scrollbar.py`).

## v1.14 — Wrench animation as a photo (later reverted in v1.22)

- Replaced the vector wrench with real 3D-rendered turntable frames.

## v1.13 — Wrench redesign

- Reworked the wrench shape to be recognizably asymmetric (fixed jaw vs. moving jaw), matching a real adjustable wrench.

## v1.12 — Report actions polish

- Added "Open Report" / "Copy Summary" buttons after a run finishes (later moved out of a popup dialog in v1.19).
- Refreshed the Info panel text to match the current feature set.

## v1.11 — Windows Defender quick scan

- New opt-in step: runs Defender's quick scan via `MpCmdRun.exe`, located dynamically since its folder name changes with platform updates. Gracefully skips if Defender is absent or disabled.

## v1.10 — Steps panel quality-of-life

- Added a "Recommended defaults" button and hover tooltips on every step explaining what it does and roughly how long it takes.

## v1.9 — Visual and animation polish

- Bigger wrench animation panel, idle "breathing" wobble, an amber-to-green finish pulse, a dynamic header showing the running step and live percentage.

## v1.8 — Select all / Select none fix

- Fixed a bug where bulk-selecting steps silently skipped the confirmation dialogs that a manual click would show (e.g. for Windows Update reset or the search fix).

## v1.7 — Turning wrench animation

- Added the animated wrench next to the step list: idle grey, spinning amber during a run, parking green (clean) or amber (issues found) when finished.

## v1.6 — Two real-world bug fixes

- The reboot prompt no longer appears after every run — only when a reboot is actually needed (e.g. after a Windows Update reset).
- The search fix now "pre-warms" Search Host right after applying, avoiding a cold first search.

## v1.5 — Multi-language UI

- Added Nederlands, Français, and Deutsch alongside English, plus an Info panel explaining what the app does and how to use it.

## v1.4 — Search box fix

- New opt-in step repairing the blank/slow-to-render search box, by disabling the web-suggestion content that was blocking it.

## v1.3 — Windows Update repair release

- Added Windows Update component reset, DNS flush, temp-file cleanup, and read-only diagnostics (SetupDiag + CBS.log).

## v1.2 — Step lights and empty-folder cleanup

- Per-step spinner/checkmark indicators. New step to remove leftover empty Windows folders. SFC and CHKDSK switched off by default (they can run a long time).

## v1.1 — Complete tool release

- Step checkboxes, a component-store cleanup step, a saved report file, and broader percentage-parsing support.

## v1.0 — Theme and branding

- Dark theme, wrench logo, fixed a layout bug that could clip the Start/Quit buttons.

## v0 — First draft

- Three steps (DISM analyze, restore health, SFC), a GUI with progress bars and a log, self-elevation to Administrator.
