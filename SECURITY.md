# Security Policy

## Supported versions

Only the latest release on the [Releases](../../releases) page is supported. Please update before reporting an issue.

## Reporting a vulnerability

This app runs elevated (as Administrator) and touches the registry, so security reports are taken seriously.

Please **do not** open a public Issue for a security vulnerability. Instead, use GitHub's private reporting:

1. Go to the **Security** tab of this repository.
2. Click **Report a vulnerability**.

This opens a private advisory visible only to the maintainer until a fix is ready. If that option isn't available to you, contact the maintainer via GitHub (see the profile) or the project's LinkedIn/X.

Please include:
- What the vulnerability is and how you found it.
- Steps to reproduce.
- The affected version (see `APP_VERSION` in `system_repair.py`, or the release you downloaded).

## Scope

In scope: anything in `system_repair.py` or `dark_scrollbar.py` — privilege escalation beyond the expected UAC elevation, unsafe file/registry handling, command injection, or any way a malicious input could make the app do something other than what it shows in its UI.

Out of scope: the app requiring Administrator rights itself (by design — DISM/SFC/registry repairs need it), or issues in Windows itself.
