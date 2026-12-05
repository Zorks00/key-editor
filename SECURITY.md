# Security

Key Editor runs a service as root that reads keyboards, so security reports are taken seriously.

## Reporting a problem

Please **do not** open a public issue. Use GitHub's private reporting:
**Security** tab → **Report a vulnerability** on
[github.com/Zorks00/key-editor](https://github.com/Zorks00/key-editor/security/advisories/new).

Include what an attacker can do, the steps to reproduce it and the version (`keyedit --version`).

## What is in scope

- `keyeditord` (the root service), its D-Bus API and polkit rules.
- Anything that lets a user or program read another user's key presses, or change keys without
  permission.
- The installer and the update check.

## Design notes

- Only `keyeditord` runs as root. It never stores or logs key presses.
- Changing settings and "press a key" capture need polkit permission.
- Downloads are checked against a SHA-256 fingerprint, and checked again as root on a private
  copy before the installer runs.
