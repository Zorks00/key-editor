"""On/off switch, the same one Fan Editor uses."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QWidget


class Switch(QCheckBox):
    """On/off toggle. A QCheckBox underneath, so setChecked/toggled/isChecked all work."""

    TRACK_W, TRACK_H = 34, 18

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._keyboard_focus = False

    def focusInEvent(self, event) -> None:  # noqa: N802
        # Like :focus-visible: show the ring for keyboard focus, not after a click.
        self._keyboard_focus = event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        )
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._keyboard_focus = False
        super().focusOutEvent(event)

    def sizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        fm = self.fontMetrics()
        text_w = fm.horizontalAdvance(self.text()) + 10 if self.text() else 0
        return QSize(self.TRACK_W + 4 + text_w, max(self.TRACK_H + 4, fm.height() + 4))

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def hitButton(self, pos) -> bool:  # noqa: N802
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:  # noqa: N802
        from keyeditor.gui.style import tokens

        tk = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        y = (self.height() - self.TRACK_H) / 2
        track = QRectF(2, y, self.TRACK_W, self.TRACK_H)
        on = self.isChecked()
        if not self.isEnabled():
            p.setOpacity(0.45)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(tk.accent) if on else QColor(tk.line))
        p.drawRoundedRect(track, self.TRACK_H / 2, self.TRACK_H / 2)
        knob_d = self.TRACK_H - 4
        kx = track.right() - knob_d - 2 if on else track.left() + 2
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(kx, y + 2, knob_d, knob_d))
        if self._keyboard_focus and self.hasFocus():
            p.setPen(QPen(QColor(tk.accent), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            ring = track.adjusted(-2.5, -2.5, 2.5, 2.5)
            p.drawRoundedRect(ring, ring.height() / 2, ring.height() / 2)
            p.setPen(Qt.PenStyle.NoPen)
        if self.text():
            p.setPen(QColor(tk.ink))
            p.drawText(
                QRectF(self.TRACK_W + 12, 0, self.width(), self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.text(),
            )
