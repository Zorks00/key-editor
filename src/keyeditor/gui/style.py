"""Key Editor uses the same visual system as Fan Editor.

Quiet graphite and white with one accent ("coolant" blue) for selection and actions.

Font: IBM Plex Sans, bundled under ``gui/fonts`` (SIL Open Font License).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QIcon,
    QPalette,
)
from PySide6.QtWidgets import QApplication

FONT_DIR = Path(__file__).parent / "fonts"
UI_FAMILY = "IBM Plex Sans"


@dataclass(frozen=True)
class Tokens:
    surface: str
    panel: str
    inset: str  # panels inside the content area
    ink: str
    muted: str
    line: str
    accent: str
    accent_ink: str  # text on accent
    band: str  # the dark readout band, in both themes (an instrument panel)
    band_ink: str
    band_muted: str


LIGHT = Tokens(
    surface="#EDF0F3",
    panel="#FFFFFF",
    inset="#F3F5F7",
    ink="#17212B",
    muted="#5F6B78",
    line="#D9DEE4",
    accent="#0A72AD",  # 5.2:1 on white (WCAG AA for text)
    accent_ink="#FFFFFF",
    band="#16232E",
    band_ink="#E8EEF3",
    band_muted="#9FB0C0",
)
DARK = Tokens(
    surface="#11161B",
    panel="#19202A",
    inset="#1F2733",
    ink="#E4EAF0",
    muted="#8B97A5",
    line="#2A3440",
    accent="#38A9E8",
    accent_ink="#0B1620",
    band="#1B2B38",
    band_ink="#E8EEF3",
    band_muted="#9FB0C0",
)


def is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


_forced: Tokens | None = None  # tests/screenshots can force a theme


def tokens() -> Tokens:
    if _forced is not None:
        return _forced
    return DARK if is_dark() else LIGHT


def load_fonts() -> None:
    for ttf in sorted(FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(ttf))


def palette_for(t: Tokens) -> QPalette:
    p = QPalette()
    c = QColor
    for role, color in (
        (QPalette.ColorRole.Window, t.surface),
        (QPalette.ColorRole.WindowText, t.ink),
        (QPalette.ColorRole.Base, t.panel),
        (QPalette.ColorRole.AlternateBase, t.inset),
        (QPalette.ColorRole.ToolTipBase, t.ink),
        (QPalette.ColorRole.ToolTipText, t.panel),
        (QPalette.ColorRole.Text, t.ink),
        (QPalette.ColorRole.Button, t.inset),
        (QPalette.ColorRole.ButtonText, t.ink),
        (QPalette.ColorRole.Highlight, t.accent),
        (QPalette.ColorRole.HighlightedText, t.accent_ink),
        (QPalette.ColorRole.Link, t.accent),
        (QPalette.ColorRole.PlaceholderText, t.muted),
        (QPalette.ColorRole.Mid, t.line),
    ):
        p.setColor(role, c(color))
    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.WindowText,
    ):
        disabled = c(t.muted)
        disabled.setAlpha(140)
        p.setColor(QPalette.ColorGroup.Disabled, role, disabled)
    return p


def stylesheet(dark: bool | None = None) -> str:
    t = DARK if dark else LIGHT if dark is not None else tokens()
    chevron = Path(__file__).parent / f"chevron-{'dark' if t is DARK else 'light'}.svg"
    chevron = chevron.as_posix()
    return f"""
    * {{ font-family: "{UI_FAMILY}"; }}
    QToolTip {{
        background: {t.ink}; color: {t.panel}; border: none; padding: 6px 8px;
        border-radius: 6px;
    }}

    /* ---- frame: sidebar on the surface, content on a raised panel */
    #Sidebar {{ background: {t.surface}; }}
    #Content {{
        background: {t.panel}; border-top-left-radius: 14px;
        border-left: 1px solid {t.line}; border-top: 1px solid {t.line};
    }}
    #Content QWidget#Page, #Content QStackedWidget {{ background: transparent; }}
    #Brand {{ font-size: 12pt; font-weight: 600; }}
    QStatusBar {{ background: {t.surface}; color: {t.muted}; }}

    QListWidget#Nav {{ background: transparent; border: none; outline: none; }}
    QListWidget#Nav::item {{
        padding: 7px 10px; margin: 1px 10px; border-radius: 8px; color: {t.ink};
    }}
    QListWidget#Nav::item:hover {{ background: {t.inset}; }}
    QListWidget#Nav::item:selected {{
        background: {t.panel}; color: {t.accent}; font-weight: 600;
    }}

    /* ---- text */
    QLabel[role="h1"] {{ font-size: 15pt; font-weight: 600; }}
    QLabel[role="h2"] {{ font-size: 11pt; font-weight: 600; }}
    QLabel[role="hint"] {{ color: {t.muted}; }}
    QLabel[role="caption"] {{ color: {t.muted}; font-size: 9pt; }}

    /* ---- panels inside the content area */
    QFrame[role="panel"], QFrame[role="tile"] {{
        background: {t.inset}; border: none; border-radius: 14px;
    }}

    /* ---- buttons */
    QPushButton {{
        background: {t.panel}; color: {t.ink}; border: 1px solid {t.line};
        border-radius: 8px; padding: 5px 14px;
    }}
    QPushButton:hover {{ border-color: {t.accent}; }}
    QPushButton:pressed {{ background: {t.inset}; }}
    QPushButton:disabled {{ color: {t.muted}; border-color: {t.line}; background: transparent; }}
    QPushButton[kind="primary"] {{
        background: {t.accent}; color: {t.accent_ink}; border: 1px solid {t.accent};
        font-weight: 600;
    }}
    QPushButton[kind="primary"]:disabled {{
        background: {t.inset}; color: {t.muted}; border-color: {t.line};
    }}
    QPushButton[kind="quiet"] {{ border-color: transparent; background: transparent; }}
    QPushButton[kind="quiet"]:hover {{ background: {t.inset}; }}
    QPushButton[kind="link"] {{
        border: none; background: transparent; color: {t.accent}; padding: 2px 4px;
    }}
    QPushButton[kind="link"]:hover {{ text-decoration: underline; }}
    QPushButton::menu-indicator {{ width: 0; }}
    QPushButton:focus {{ border-color: {t.accent}; }}
    QPushButton[kind="link"]:focus {{ text-decoration: underline; }}
    QToolButton[kind="mode"]:focus {{ border-color: {t.accent}; }}

    QPushButton[segment] {{
        border-radius: 0; padding: 5px 14px; background: {t.panel};
        border: 1px solid {t.line}; margin-left: -1px;
    }}
    QPushButton[segment="first"] {{
        border-top-left-radius: 8px; border-bottom-left-radius: 8px; margin-left: 0;
    }}
    QPushButton[segment="last"] {{
        border-top-right-radius: 8px; border-bottom-right-radius: 8px;
    }}
    QPushButton[segment]:checked {{
        background: {t.accent}; color: {t.accent_ink}; border-color: {t.accent};
        font-weight: 600;
    }}
    /* big mode buttons on the overview */
    QPushButton[segment][size="large"] {{ padding: 9px 26px; font-size: 11pt; }}

    QToolButton {{ border: none; padding: 0 2px; color: {t.muted}; }}
    QToolButton::menu-indicator {{ image: none; width: 0; }}
    QToolButton:hover {{ color: {t.accent}; }}

    /* ---- compact window */
    #Compact {{ background: {t.panel}; }}
    #Band {{ background: {t.band}; border-radius: 14px; }}
    #Band QLabel {{ color: {t.band_ink}; }}
    #Band QLabel[role="hint"] {{ color: {t.band_muted}; }}
    #Band QToolButton:hover {{ background: rgba(255,255,255,0.08); border-radius: 6px; }}
    QFrame[role="rule"] {{ background: {t.line}; border: none; max-height: 1px; min-height: 1px; }}
    QFrame[role="vrule"] {{ background: {t.line}; border: none; max-width: 1px; min-width: 1px; }}
    #Compact QFrame[role="panel"] {{ background: {t.inset}; border: none; }}
    QToolButton[kind="mode"] {{
        background: {t.inset}; color: {t.ink}; border: 1px solid {t.line};
        border-radius: 12px; padding: 8px 4px 6px 4px; font-weight: 400;
    }}
    QToolButton[kind="mode"]:hover {{ border-color: {t.accent}; }}
    QToolButton[kind="mode"]:checked {{
        background: {t.accent}; color: {t.accent_ink}; border-color: {t.accent};
        font-weight: 600;
    }}
    QPushButton[kind="choice"] {{ padding: 4px 10px; background: {t.inset}; }}
    QPushButton[kind="choice"]:checked {{
        background: {t.accent}; color: {t.accent_ink}; border-color: {t.accent};
        font-weight: 600;
    }}

    /* ---- inputs */
    QComboBox, QLineEdit, QSpinBox {{
        background: {t.panel}; border: 1px solid {t.line}; border-radius: 8px;
        padding: 4px 10px; min-height: 20px;
    }}
    QComboBox:hover, QLineEdit:hover, QSpinBox:hover {{ border-color: {t.accent}; }}
    QComboBox:focus, QLineEdit:focus, QSpinBox:focus {{ border-color: {t.accent}; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{
        background: {t.panel}; border: 1px solid {t.line}; border-radius: 8px; padding: 4px;
        selection-background-color: {t.inset}; selection-color: {t.ink}; outline: none;
    }}
    QSpinBox:disabled, QComboBox:disabled, QLineEdit:disabled {{ color: {t.muted}; }}

    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px; border: 1px solid {t.line}; border-radius: 5px;
        background: {t.panel};
    }}
    QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}

    QSlider::groove:horizontal {{ height: 4px; background: {t.line}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
    QSlider::handle:horizontal {{
        background: {t.panel}; border: 2px solid {t.accent};
        width: 12px; height: 12px; margin: -6px 0; border-radius: 8px;
    }}
    QSlider::groove:vertical {{ width: 4px; background: {t.line}; border-radius: 2px; }}
    QSlider::add-page:vertical {{ background: {t.accent}; border-radius: 2px; }}
    QSlider::handle:vertical {{
        background: {t.panel}; border: 2px solid {t.accent};
        width: 12px; height: 12px; margin: 0 -6px; border-radius: 8px;
    }}
    QSlider:disabled {{ }}
    QSlider::sub-page:horizontal:disabled, QSlider::add-page:vertical:disabled {{
        background: {t.line};
    }}
    QSlider::handle:disabled {{ border-color: {t.line}; }}

    /* ---- lists, menus, scrollbars */
    QListWidget {{
        background: {t.panel}; border: 1px solid {t.line}; border-radius: 10px;
        padding: 4px; outline: none;
    }}
    QListWidget::item {{ padding: 7px 8px; border-radius: 6px; }}
    QListWidget::item:hover {{ background: {t.inset}; }}
    QListWidget::item:selected {{ background: {t.inset}; color: {t.ink}; }}
    QMenu {{ background: {t.panel}; border: 1px solid {t.line}; border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {t.inset}; color: {t.ink}; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: {t.line}; border-radius: 4px; min-height: 24px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    """


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    load_fonts()
    base = QFont(UI_FAMILY)
    base.setPointSizeF(10)
    app.setFont(base)

    def update() -> None:
        t = tokens()
        app.setPalette(palette_for(t))
        app.setStyleSheet(stylesheet(t is DARK))

    update()
    QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _scheme: update())

    # PySide6 bundles its own Qt, which only looks in ':/icons'. Add the system icon folders.
    data_dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    data_dirs.insert(0, os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))
    paths = [str(Path(d) / "icons") for d in data_dirs if (Path(d) / "icons").is_dir()]
    QIcon.setThemeSearchPaths([*QIcon.themeSearchPaths(), *paths])
    if not QIcon.themeName() or QIcon.themeName() == "hicolor":
        QIcon.setThemeName("Adwaita")
    QIcon.setFallbackThemeName("hicolor")


def force_theme(app: QApplication, dark: bool) -> None:
    """For screenshots/tests: switch theme regardless of the desktop setting."""
    global _forced
    _forced = DARK if dark else LIGHT
    app.setPalette(palette_for(_forced))
    app.setStyleSheet(stylesheet(dark))
