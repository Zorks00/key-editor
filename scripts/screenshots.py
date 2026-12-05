#!/usr/bin/env python3
"""Render README screenshots with a simulated keyboard (no service or root needed).

.venv/bin/python scripts/screenshots.py      -> docs/screenshots/*.png
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

OUT = ROOT / "docs" / "screenshots"

EXAMPLE = {
    "enabled": True,
    "layout": "us",
    "keyboards": [],
    "mappings": [
        {"key": "CAPSLOCK", "action": "key", "value": "Esc"},
        {"key": "F13", "action": "key", "value": "Ctrl+Shift+T"},
        {"key": "F14", "action": "text", "value": "Thanks, talk soon!"},
        {"key": "F15", "action": "macro", "steps": [
            {"kind": "combo", "value": "Ctrl+C"},
            {"kind": "delay", "value": 100},
            {"kind": "combo", "value": "Ctrl+V"},
        ]},
        {"key": "INSERT", "action": "disable"},
    ],
}  # fmt: skip


class ExampleClient:
    """Answers like the service would, with a few example keys."""

    def __init__(self) -> None:
        from keyeditor.layouts import LAYOUT_NAMES

        self.cfg = EXAMPLE
        self.layouts = LAYOUT_NAMES

    def state(self) -> dict:
        return {"version": "", "enabled": True, "layout": "us", "layouts": self.layouts,
                "mappings": len(self.cfg["mappings"]), "panicked": False,
                "keyboards": [{"name": "AT Translated Set 2 keyboard", "path": "/dev/input/event3",
                               "grabbed": True, "selected": True}]}  # fmt: skip

    def config(self) -> dict:
        return self.cfg

    def set_config(self, config: dict) -> None:
        self.cfg = config

    def set_enabled(self, on: bool) -> None:
        self.cfg = {**self.cfg, "enabled": on}

    def capture(self, seconds: int = 10) -> str:
        return "F13"


def main() -> int:
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope,
                      tempfile.mkdtemp(prefix="ke-shots-"))  # fmt: skip
    app = QApplication([sys.argv[0]])
    from keyeditor.gui.app import MainWindow, MappingDialog
    from keyeditor.gui.style import apply_theme, force_theme
    from keyeditor.models import from_dict

    apply_theme(app)
    OUT.mkdir(parents=True, exist_ok=True)
    win = MainWindow(ExampleClient())

    def shot(widget, name: str, size: tuple[int, int]) -> None:
        widget.resize(*size)
        widget.show()
        for _ in range(5):
            app.processEvents()
        widget.grab().save(str(OUT / f"{name}.png"))
        widget.hide()
        print(f"docs/screenshots/{name}.png")

    for dark in (False, True):
        force_theme(app, dark)
        suffix = "-dark" if dark else ""
        win.reload()
        shot(win, f"main{suffix}", (460, 540))
        macro = from_dict(EXAMPLE).mappings[3]
        dialog = MappingDialog(win, macro)
        shot(dialog, f"macro{suffix}", (460, 380))
    return 0


if __name__ == "__main__":
    sys.exit(main())
