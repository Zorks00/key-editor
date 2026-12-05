# Contributing to Key Editor

Thanks for helping. Useful contributions:

1. **Bug reports** with what you pressed, what you expected, and the output of `keyedit` and
   `keyedit keyboards`.
2. **Keyboard layouts** for typing text (see `src/keyeditor/layouts.py`).
3. **Pull requests** for bugs and small improvements. For bigger changes, open an issue first.

## Development setup

```bash
git clone https://github.com/Zorks00/key-editor.git && cd key-editor
python3 -m venv .venv && .venv/bin/pip install -e ".[dev,gui]"
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

The service and window are tested with fake keyboards (`tests/test_daemon.py`), so no root or
real keyboard grab is needed.

- Add a test for every bug you fix and every feature you add.
- Never make the emergency release (Backspace + Esc + Enter) harder to reach.
- Never log or store what the user types.

By contributing you agree that your work is released under the GPL-3.0-or-later license.
