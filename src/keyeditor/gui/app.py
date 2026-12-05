"""``key-editor``: a small window to change keys, in Fan Editor's style."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from keyeditor import __version__
from keyeditor.client import Client, ServiceError
from keyeditor.gui.style import apply_theme
from keyeditor.gui.switch import Switch
from keyeditor.keys import KeyError_, key_code, key_label, key_name
from keyeditor.layouts import LAYOUT_NAMES
from keyeditor.models import (
    KeyMapping,
    from_dict,
    macro_text,
    parse_macro,
    to_dict,
    validate,
)

APP_ID = "io.github.zorks00.KeyEditor"
ICON = Path(__file__).parent / "key-editor.svg"

KINDS = (
    ("key", "Another key or shortcut", "e.g. Esc or Ctrl+Shift+T"),
    ("text", "Type some text", "e.g. Thanks, talk soon!"),
    ("macro", "Run several steps", "e.g. Ctrl+C, wait 100, type hello, Enter"),
    ("disable", "Do nothing", ""),
)


def hint(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setProperty("role", "hint")
    return label


class CaptureWorker(QObject):
    """Waits for one key press through the service without freezing the window."""

    done = Signal(str, str)  # key name, error

    def __init__(self, client: Client) -> None:
        super().__init__()
        self.client = client

    def run(self) -> None:
        try:
            self.done.emit(self.client.capture(10), "")
        except ServiceError as e:
            self.done.emit("", str(e))


class MappingDialog(QDialog):
    """Two plain questions: which key, and what should it do."""

    def __init__(self, parent: MainWindow, mapping: KeyMapping | None = None) -> None:
        super().__init__(parent)
        self.main = parent
        self.setWindowTitle("Change a key" if mapping is None else "Edit key")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        q1 = QLabel("1. Which key?")
        q1.setProperty("role", "h2")
        lay.addWidget(q1)
        row = QHBoxLayout()
        self.key = QLineEdit()
        self.key.setPlaceholderText("e.g. Caps Lock, F13, Insert")
        self.press = QPushButton("Press a key…")
        self.press.setToolTip("Press the key on your keyboard instead of typing its name")
        self.press.clicked.connect(self._capture)
        row.addWidget(self.key, 1)
        row.addWidget(self.press)
        lay.addLayout(row)

        q2 = QLabel("2. What should it do?")
        q2.setProperty("role", "h2")
        lay.addWidget(q2)
        self.kinds = QButtonGroup(self)
        self.value = QLineEdit()
        for i, (kind, label, _) in enumerate(KINDS):
            radio = QRadioButton(label)
            radio.setProperty("kind", kind)
            self.kinds.addButton(radio, i)
            lay.addWidget(radio)
        self.kinds.idToggled.connect(lambda *_: self._kind_changed())
        lay.addWidget(self.value)
        self.example = hint()
        lay.addWidget(self.example)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b42318;")
        lay.addWidget(self.error)

        buttons = QDialogButtonBox()
        self.save_btn = buttons.addButton("Save", QDialogButtonBox.ButtonRole.AcceptRole)
        self.save_btn.setProperty("kind", "primary")
        buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        if mapping is not None:
            self.key.setText(key_label(key_code(mapping.key)))
            idx = [k for k, *_ in KINDS].index(mapping.action)
            self.kinds.button(idx).setChecked(True)
            self.value.setText(macro_text(mapping.steps) if mapping.action == "macro"
                               else mapping.value)  # fmt: skip
        else:
            self.kinds.button(0).setChecked(True)
        self._kind_changed()

    def _kind(self) -> str:
        button = self.kinds.checkedButton()
        return button.property("kind") if button else KINDS[0][0]

    def _kind_changed(self) -> None:
        kind = self._kind()
        example = dict((k, ex) for k, _, ex in KINDS)[kind]
        self.value.setVisible(kind != "disable")
        self.value.setPlaceholderText(example)
        self.example.setText(
            "The key will be ignored." if kind == "disable"
            else "Separate steps with commas: a shortcut, \"wait 200\" or \"type some text\"."
            if kind == "macro" else ""
        )  # fmt: skip

    def _capture(self) -> None:
        self.press.setEnabled(False)
        self.press.setText("Press the key now…")
        self.worker_thread = QThread(self)
        self.worker = CaptureWorker(self.main.client)
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.done.connect(self._captured)
        self.worker.done.connect(self.worker_thread.quit)
        self.worker_thread.start()

    def _captured(self, name: str, error: str) -> None:
        self.press.setEnabled(True)
        self.press.setText("Press a key…")
        if error:
            self.error.setText(error)
        elif name:
            self.key.setText(key_label(key_code(name)))
            self.error.setText("")
        else:
            self.error.setText("No key was pressed. Try again.")

    def mapping(self) -> KeyMapping:
        try:
            key = key_name(key_code(self.key.text()))
        except KeyError_ as e:
            raise ValueError(str(e)) from e
        kind, value = self._kind(), self.value.text().strip()
        if kind == "macro":
            return KeyMapping(key, "macro", steps=parse_macro(value))
        if kind == "disable":
            return KeyMapping(key, "disable")
        return KeyMapping(key, kind, value)

    def _save(self) -> None:
        try:
            new = self.mapping()
        except ValueError as e:
            self.error.setText(str(e))
            return
        config = self.main.config.with_mapping(new)
        if errors := validate(config):
            self.error.setText("\n".join(errors))
            return
        if self.main.save(config):
            self.accept()


class MainWindow(QWidget):
    def __init__(self, client: Client) -> None:
        super().__init__()
        self.client = client
        self.config = from_dict({})
        self.setObjectName("Compact")
        self.setWindowTitle("Key Editor")
        self.resize(460, 540)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(12)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(QIcon(str(ICON)).pixmap(24, 24))
        head.addWidget(logo)
        name = QLabel("Key Editor")
        name.setObjectName("Brand")
        head.addWidget(name)
        head.addStretch(1)
        self.enabled = Switch("On")
        self.enabled.setToolTip("Pause to make every key work normally again")
        self.enabled.toggled.connect(self._toggle)
        head.addWidget(self.enabled)
        root.addLayout(head)

        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet("background:#fef3c7; color:#713f12; border-radius:8px;"
                                  " padding:6px 8px;")  # fmt: skip
        self.notice.hide()
        root.addWidget(self.notice)

        from keyeditor.gui.updater import UpdateBar

        self.update_bar = UpdateBar()
        root.addWidget(self.update_bar)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        main = QWidget()
        m = QVBoxLayout(main)
        m.setContentsMargins(0, 0, 0, 0)
        m.setSpacing(8)
        title = QLabel("Your keys")
        title.setProperty("role", "h2")
        m.addWidget(title)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self._edit())
        m.addWidget(self.list, 1)
        self.empty = hint("No keys changed yet. Use “Change a key” to turn an unused key "
                          "into something useful.")  # fmt: skip
        m.addWidget(self.empty)
        row = QHBoxLayout()
        add = QPushButton("Change a key")
        add.setProperty("kind", "primary")
        add.clicked.connect(self._add)
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.clicked.connect(self._edit)
        self.remove_btn = QPushButton("Put back to normal")
        self.remove_btn.clicked.connect(self._remove)
        row.addWidget(add)
        row.addWidget(self.edit_btn)
        row.addWidget(self.remove_btn)
        row.addStretch(1)
        m.addLayout(row)

        line = QFrame()
        line.setProperty("role", "rule")
        m.addWidget(line)
        lrow = QHBoxLayout()
        lrow.addWidget(QLabel("Typing layout for text"))
        self.layout_box = QComboBox()
        for code, label in LAYOUT_NAMES.items():
            self.layout_box.addItem(label, code)
        self.layout_box.activated.connect(self._layout_changed)
        lrow.addWidget(self.layout_box)
        lrow.addStretch(1)
        m.addLayout(lrow)
        m.addWidget(hint("Stuck? Press Backspace + Esc + Enter together to release every "
                         "keyboard."))  # fmt: skip
        self.stack.addWidget(main)

        offline = QWidget()
        o = QVBoxLayout(offline)
        o.addStretch(1)
        self.offline_text = hint()
        self.offline_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        o.addWidget(self.offline_text)
        retry = QPushButton("Try again")
        retry.clicked.connect(self.reload)
        o.addWidget(retry, alignment=Qt.AlignmentFlag.AlignCenter)
        o.addStretch(1)
        self.stack.addWidget(offline)
        self.reload()

    # ------------------------------------------------------------------ data

    def reload(self) -> None:
        try:
            state = self.client.state()
            self.config = from_dict(self.client.config())
        except ServiceError as e:
            self.offline_text.setText(str(e))
            self.stack.setCurrentIndex(1)
            return
        self.stack.setCurrentIndex(0)
        self.enabled.blockSignals(True)
        self.enabled.setChecked(self.config.enabled)
        self.enabled.blockSignals(False)
        self.layout_box.setCurrentIndex(max(self.layout_box.findData(self.config.layout), 0))
        self.list.clear()
        for mapping in self.config.mappings:
            item = QListWidgetItem(f"{key_label(key_code(mapping.key))}  {mapping.describe()}")
            item.setData(Qt.ItemDataRole.UserRole, mapping.key)
            self.list.addItem(item)
        has = bool(self.config.mappings)
        self.list.setVisible(has)
        self.empty.setVisible(not has)
        self.edit_btn.setEnabled(has)
        self.remove_btn.setEnabled(has)
        if state.get("panicked"):
            self.notice.setText("Every keyboard was released (Backspace + Esc + Enter). "
                                "Turn Key Editor off and on to start again.")  # fmt: skip
            self.notice.show()
        else:
            self.notice.hide()

    def save(self, config) -> bool:
        try:
            self.client.set_config(to_dict(config))
        except ServiceError as e:
            QMessageBox.warning(self, "Key Editor", str(e))
            return False
        self.reload()
        return True

    def _selected(self) -> KeyMapping | None:
        item = self.list.currentItem() or (self.list.item(0) if self.list.count() == 1 else None)
        if item is None:
            return None
        key = item.data(Qt.ItemDataRole.UserRole)
        return next((m for m in self.config.mappings if m.key == key), None)

    # ------------------------------------------------------------------ actions

    def _add(self) -> None:
        MappingDialog(self).exec()

    def _edit(self) -> None:
        if (m := self._selected()) is not None:
            MappingDialog(self, m).exec()

    def _remove(self) -> None:
        if (m := self._selected()) is not None:
            self.save(self.config.without(m.key))

    def _toggle(self, on: bool) -> None:
        try:
            self.client.set_enabled(on)
        except ServiceError as e:
            QMessageBox.warning(self, "Key Editor", str(e))
        self.reload()

    def _layout_changed(self) -> None:
        from dataclasses import replace

        new = replace(self.config, layout=self.layout_box.currentData())
        if errors := validate(new):
            QMessageBox.warning(self, "Key Editor", "\n".join(errors))
            self.reload()
            return
        self.save(new)


def main(argv: list[str] | None = None) -> int:
    if "--version" in (argv or sys.argv[1:]):
        print(f"key-editor {__version__}")
        return 0
    QApplication.setApplicationName("Key Editor")
    QApplication.setDesktopFileName(APP_ID)
    app = QApplication([sys.argv[0]])
    app.setWindowIcon(QIcon(str(ICON)))
    apply_theme(app)
    window = MainWindow(Client())
    window.update_bar.start()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
