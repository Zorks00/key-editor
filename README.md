<p align="center">
  <img src="assets/readme/hero.svg" width="100%" alt="Key Editor: turn unused keys into other keys, shortcuts, text or macros on Linux">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/main-dark.png">
    <img src="docs/screenshots/main.png" width="380" alt="Key Editor's window listing changed keys">
  </picture>
</p>

## Download

1. Download **[key-editor.tar.gz](https://github.com/Zorks00/key-editor/releases/latest/download/key-editor.tar.gz)**
2. Extract it (right-click → **Extract Here**)
3. Open a terminal in the extracted folder and run:

   ```bash
   sudo ./scripts/install.sh
   ```

Then open **Key Editor** from your app menu. Using [Fan Editor](https://github.com/Zorks00/fan-editor)? Install it from **Extras** instead.

To remove it: `sudo /opt/key-editor/uninstall.sh`

## What it does

- **Another key:** Caps Lock → Esc, F13 → Ctrl+Shift+T
- **Type text:** one key types a whole phrase
- **Macros:** Ctrl+C, wait, Ctrl+V with one key
- **Turn off:** disable a key you keep hitting by mistake
- Works on X11 and Wayland, with any keyboard

**Stuck?** Press **Backspace + Esc + Enter** together to release every keyboard.

---

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changes](CHANGELOG.md) ·
GPL-3.0-or-later
