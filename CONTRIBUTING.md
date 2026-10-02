# Contributing

Thanks for considering a contribution. This is a small, hobby-maintained tool, so please keep the process simple:

## Reporting bugs / suggesting features

Open a [GitHub Issue](../../issues). Please include:
- Windows version (10/11, build number if you have it).
- What you expected vs. what happened.
- The relevant lines from the saved report file (`Desktop\SystemRepair_*.txt`), if applicable — remove anything personal first.

## Making a change

1. Fork the repo and create a branch from `main`.
2. Keep changes focused — one fix or feature per pull request.
3. This project has a few hard constraints, please respect them:
   - **Single file, no third-party runtime dependencies.** `system_repair.py` must run with only the Python standard library. `dark_scrollbar.py` is the one exception (a separate, reusable widget module) — it also has no third-party dependencies.
   - **No silent side effects.** Any step that changes system/registry state, or takes a long time, must show a confirm dialog first (see `_trigger_step_confirm`) and be off by default unless it's genuinely safe and reversible.
   - **Read-only steps default on; risky/slow/opt-in steps default off.**
4. Add or update tests under `tests/` for any behavior change — see [Testing](#testing) below.
5. Update `CHANGELOG.md` with a short, user-facing description of your change.
6. Open a pull request against `main` describing what changed and why.

## Testing

The test suite never touches real system state — registry tests use a scratch key under `HKCU\Software\SystemRepairTest`, and process/subprocess calls are mocked. Run any test file directly:

```bash
py tests\test_v14.py
```

Or run the whole suite:

```bash
for %f in (tests\*.py) do py "%f"
```

All test files should print `ALL PASS` and exit with code 0.

## Translations

The UI supports English, Nederlands, Français, and Deutsch via the `TR` dictionary. If you add a new user-facing string, add it to `TR` in all four languages — there's no automatic fallback for a missing translation beyond falling back to English or the raw key.

## Code style

Match the existing style: plain functions for logic (easy to unit test), a single `RepairApp` class for the GUI, no external formatting/linting tool is enforced.
