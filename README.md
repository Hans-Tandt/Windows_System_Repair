# System Repair Assistant

A one-click Windows maintenance and repair tool with a simple GUI — pick the checks you want, click **Start**, and get a plain-language report of what was found and fixed.

No installer, no third-party dependencies, single Python file. Runs on Windows 10/11.

## What it does

You tick the boxes you want, then the tool runs them in order and shows live progress (spinner + percentage per step, a wrench animation for the whole run) and a final summary — "100% clean" or a list of what was repaired — plus a report file saved to your Desktop.

## Screenshot

![System Repair Assistant main window](Screenshots/Main.jpg)

## Features

- **DISM component-store checks**: analyze, cleanup, and restore health.
- **SFC** (`sfc /scannow`) and **CHKDSK** online disk scan — off by default, since both can take a long time.
- **Windows Update reset** — clears the usual stuck-update state.
- **Search fix** — repairs a blank or slow-to-open Start/taskbar search box.
- **Network**: flush the DNS resolver cache.
- **Cleanup**: temp files (`%TEMP%` + `Windows\Temp`) and leftover empty Windows folders.
- **Windows Defender Quick Scan** — opt-in.
- **Startup Watch** — read-only detection of newly auto-starting services/tasks since the last run.
- **Diagnostics** — SetupDiag results + a CBS.log summary, read-only.
- **Multilingual UI**: English, Nederlands, Français, Deutsch.
- Self-elevates to Administrator (a UAC prompt appears — the tool needs admin rights to run most of these repairs).

## Download

Grab the latest `.exe` from the [Releases](../../releases) page — no installation, no dependencies, just run it.

## Run from source

Requirements: Windows 10/11, Python 3.9+ (tkinter is included in a standard Python install). No third-party packages are needed to run it.

```bash
py system_repair.py
```

The script self-elevates: it will prompt for Administrator rights via UAC if not already elevated.

## Build the .exe

```bash
build.bat
```

This runs PyInstaller (`pip install -r requirements.txt` first, if you don't already have it) to produce a single-file `dist\system_repair.exe`, using `wrench.ico` as the icon.

## Project structure

```
system_repair.py     Main application (GUI, all repair logic)
dark_scrollbar.py     Custom dark-themed scrollbar widget
wrench.ico            App icon, used by the build
build.bat             Build script (PyInstaller, one-file, admin manifest)
system_repair.spec    PyInstaller spec file
tests/                Test suite (unit + widget-level, no real system changes)
docs/                 Internal dev notes and roadmap
```

## Testing

The test suite never touches real system state: registry tests use a scratch key under `HKCU\Software\SystemRepairTest`, and process calls are mocked. Run any test file directly:

```bash
py tests\test_v14.py
```

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Security

See [SECURITY.md](SECURITY.md) for how to report a vulnerability.

## Licence

[MIT](LICENSE) — see the LICENSE file.

## Author

Hans Tandt
