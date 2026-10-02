# Roadmap research — toward "the perfect Windows repair & cleanup app"

**Date:** 2026-07-03
**Method:** Deep-research run (19 sources, 25 claims adversarially verified 3-0,
all confirmed; primary sources = Microsoft Learn pages updated Feb–Jun 2026).
**Verdict on the current app:** the existing core (DISM /RestoreHealth → SFC →
retry update) is *exactly* Microsoft's official fix (KB947821) for the common
update-failure codes 0x800f081f, 0x80070002, 0x8007000d. Right steps, right
order (DISM before SFC — SFC can fail if the component store is corrupt).

---

## Tier 1 — build next (fixes the actual update failures)

### 1. Windows Update reset step ("Repair Windows Update") — OPT-IN
Microsoft documents this but gates it behind "if all else fails". Two levels:

**Level A — standard reset** (no reboot strictly required):
    net stop wuauserv
    net stop bits
    net stop cryptsvc
    ren %systemroot%\SoftwareDistribution SoftwareDistribution.bak
    net start cryptsvc
    net start bits
    net start wuauserv

**Level B — "Aggressive" reset** (Microsoft's own name; only as second pass):
same as A, plus:
    ren %systemroot%\System32\catroot2 catroot2.bak
(and if SoftwareDistribution can't be renamed whole, rename its DataStore and
Download subfolders individually). Reboot before retrying updates is prudent.

Implementation notes:
- Rename to .bak (reversible), don't `rd /s /q`. Offer "undo" if it didn't help.
- Refuse to run if an update install is currently in progress.
- **NEVER automate** `sc.exe sdset bits/wuauserv ...` (service ACL reset) —
  Microsoft explicitly warns it overwrites security ACLs; true last resort.

### 2. Report enrichment: diagnostics (safe-by-default, read-only)
- **SetupDiag results**: read `%WinDir%\Logs\SetupDiag\SetupDiagResults.xml`
  and `HKLM\SYSTEM\Setup\SetupDiag\Results` — SetupDiag ships with Windows
  Setup and auto-runs on upgrade failure. Free, instant, zero risk.
  (Scope: feature-update/upgrade failures, NOT monthly cumulative updates.)
  Optional active run: `SetupDiag.exe /Output:<path>\Results.xml /Format:xml /NoTel`
- **CBS.log summary**: scan `%windir%\Logs\CBS\CBS.log` for corruption markers
  after SFC/DISM and quote the relevant lines in the report. Diagnostic only —
  the manual CBS-repair workflow (UBR→KB→Update Catalog) is support-agent
  territory, don't automate.

### 3. DISM /RestoreHealth with /Source — OPT-IN fallback
For when the PC can't reach Windows Update (or 0x800f081f persists):
    DISM /Online /Cleanup-Image /RestoreHealth /Source:<mounted ISO\sources> /LimitAccess
User must supply an ISO/install.wim of the SAME Windows version. UI: file
picker + version check, only offered when plain /RestoreHealth failed.

---

## Tier 2 — worthwhile additions

### 4. Defender quick scan — safe, officially automatable (no reboot)
    "<path>\MpCmdRun.exe" -Scan -ScanType 1     (quick; 2 = full, make full opt-in)
- Not on PATH. Resolve newest folder under
  `C:\ProgramData\Microsoft\Windows Defender\Platform\<version>\`,
  fall back to `C:\Program Files\Windows Defender\`.
- Must run elevated (app already is). Handle 0x800106BA = Defender disabled
  (third-party AV active) and return code 2 gracefully.

### 5. Network refresh
- `ipconfig /flushdns` — harmless, instant, no reboot. Safe-by-default.
- `netsh winsock reset` — OPT-IN, **requires reboot**; keep it out of the
  default set (research flagged effectiveness as unverified for update errors).

### 6. Temp-file cleanup extension (extends the v1.2 empty-folders step)
- `%TEMP%` (user) and `C:\Windows\Temp` file contents: delete what isn't
  locked, skip and count the rest. Safe-by-default, matches what Disk
  Cleanup/Storage Sense do.
- `SoftwareDistribution\Download` purge: only when no updates are pending —
  fold into the update-reset step instead of the cleanup step.
- Recycle bin: OPT-IN only (users don't expect a "repair" app to empty it).

### 7. defrag C: /O — OPT-IN, low priority (no reboot)
`/O` auto-picks the right optimization (defrag for HDD, retrim for SSD). But
Windows already runs this weekly via scheduled maintenance — better feature:
health-check that the "Defrag" scheduled task is still enabled.

---

## Tier 3 — last resort (offer as guidance, not automation)
- **In-place repair upgrade**: Windows 11 Settings > System > Recovery >
  "Fix problems using Windows Update" (reinstalls Windows, keeps files/apps).
  The app can deep-link: `start ms-settings:recovery`. Recommend when both
  DISM+SFC and the aggressive WU reset fail.
- **Windows Update Troubleshooter**: Microsoft's official first-line reset;
  on Win11 it lives in the Get Help app (MSDT is deprecated). Hard to invoke
  and capture programmatically — our own reset ladder covers the same ground.

## Never add (verified hard exclusions)
- **Registry cleaning** — Microsoft support policy: "Microsoft does not
  support the use of registry cleaners." Would make the whole tool unsupported.
- **Manual deletion inside WinSxS** — can make the PC unbootable/unupdatable.
- **DISM /ResetBase** — if ever added, opt-in with a scary warning: it makes
  ALL installed updates permanently non-uninstallable.
- **Prefetch folder cleaning** — long-debunked "optimization"; Windows manages
  it; deleting it slows boot/app launches.
- **`sc.exe sdset` service-ACL resets** — see Tier 1.

## Notes / caveats from the research
- Cleanup-tool consensus (what CCleaner/BleachBit remove, browser caches,
  thumbnail cache, WER reports) was NOT settled by verified claims — the safe
  list above sticks to Microsoft-sanctioned targets.
- Some update failures are only fixable by Microsoft server-side (e.g. the
  24H2 0x800f081f wave fixed by KB5067036) — the report should say "if this
  persists after all steps, the cause may be a known Microsoft-side issue;
  check for a newer cumulative update".
- Known Issue Rollback (KIR) is cloud-activated by Microsoft on consumer
  devices — nothing to automate locally; mention in help text at most.
- SetupDiag + Microsoft's Level 100–400 troubleshooting framework apply to
  Setup/feature-upgrade failures; monthly cumulative-update servicing errors
  follow the KB947821 DISM/SFC path — branch the diagnostics accordingly.

## Suggested release plan
- **v1.3**: Windows Update reset step (Level A/B, opt-in) + flushdns +
  temp-file cleanup + report enrichment (SetupDiag read + CBS.log summary).
- **v1.4**: Defender quick scan + DISM /Source fallback + winsock reset
  (opt-in, reboot-aware) + "Fix problems using Windows Update" deep link.
- **v1.5**: polish — per-step time estimates, report history folder,
  "Schedule monthly" (Task Scheduler), circular progress dial.
