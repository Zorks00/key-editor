from __future__ import annotations

import asyncio
import json
import os

import pytest
from test_daemon import FakeDevice, manager

from keyeditor.cli import main as cli
from keyeditor.client import ServiceError
from keyeditor.daemon.service import Failure, KeyEditorService
from keyeditor.models import load


class InProcessClient:
    """Same methods as keyeditor.client.Client, calling the service directly."""

    def __init__(self, tmp_path) -> None:
        async def allow(_sender):
            return True

        self.manager, _ = manager({"p": FakeDevice()})
        self.service = KeyEditorService(None, self.manager, tmp_path / "config.toml", allow)
        self.path = tmp_path / "config.toml"
        self.next_key = "F13"

    def _call(self, member, *args):
        async def go():
            if member == "CaptureKey":
                return self.next_key
            if not self.manager.keyboards:
                self.manager.scan()
            _, body = await self.service.call(member, list(args), ":1.1")
            return body[0] if body else None

        try:
            return asyncio.run(go())
        except Failure as e:
            raise ServiceError(e.text) from e

    def state(self):
        return json.loads(self._call("GetState"))

    def config(self):
        return json.loads(self._call("GetConfig"))

    def set_config(self, config):
        self._call("SetConfig", json.dumps(config))

    def set_enabled(self, on):
        self._call("SetEnabled", on)

    def capture(self, seconds=10):
        return self._call("CaptureKey", seconds)


@pytest.fixture
def client(tmp_path, monkeypatch):
    c = InProcessClient(tmp_path)
    monkeypatch.setattr(cli, "client_factory", lambda: c)
    return c


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_cli_flow(client, capsys):
    assert "No keys changed yet" in run(capsys)[1]
    assert run(capsys, "set", "Caps Lock", "Esc")[0] == 0
    assert run(capsys, "text", "F14", "Hello")[0] == 0
    assert run(capsys, "macro", "F15", "Ctrl+C, wait 100, Ctrl+V")[0] == 0
    assert run(capsys, "block", "Insert")[0] == 0
    out = run(capsys)[1]
    assert "Caps Lock      becomes Esc" in out
    assert 'types "Hello"' in out
    assert "runs a macro (3 steps)" in out
    assert "Insert" in out and "does nothing" in out
    assert [m.key for m in load(client.path).mappings] == ["CAPSLOCK", "F14", "F15", "INSERT"]
    assert run(capsys, "remove", "F14")[0] == 0
    code, _, err = run(capsys, "remove", "F14")
    assert code == 1 and "isn't changed" in err
    assert run(capsys, "off")[0] == 0
    assert "paused" in run(capsys)[1]


def test_cli_errors(client, capsys):
    code, _, err = run(capsys, "set", "Esc", "A")
    assert code == 1 and "emergency way out" in err
    code, _, err = run(capsys, "text", "F13", "çay")
    assert code == 1 and "can't type" in err
    assert run(capsys, "layout", "tr")[0] == 0
    assert run(capsys, "text", "F13", "çay")[0] == 0
    code, _, err = run(capsys, "set", "Nope", "A")
    assert code == 1 and "unknown key" in err


def test_cli_capture_and_keyboards(client, capsys):
    assert "F13" in run(capsys, "capture")[1]
    out = run(capsys, "keyboards")[1]
    assert "* AT Translated Set 2 keyboard" in out


# --------------------------------------------------------------------------- window

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_window_add_edit_remove(app, client):
    from keyeditor.gui.app import MainWindow, MappingDialog

    w = MainWindow(client)
    assert w.empty.isVisibleTo(w)
    d = MappingDialog(w)
    d.key.setText("Caps Lock")
    d.kinds.button(0).setChecked(True)
    d.value.setText("Esc")
    d._save()
    assert d.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert w.list.count() == 1 and "becomes Esc" in w.list.item(0).text()

    bad = MappingDialog(w)
    bad.key.setText("F13")
    bad.kinds.button(1).setChecked(True)  # type text
    bad.value.setText("")
    bad._save()
    assert "text is empty" in bad.error.text()

    w.list.setCurrentRow(0)
    w._remove()
    assert w.list.count() == 0


def test_window_capture_fills_key(app, client):
    from keyeditor.gui.app import MainWindow, MappingDialog

    w = MainWindow(client)
    d = MappingDialog(w)
    d._captured("F13", "")
    assert d.key.text() == "F13"
    d._captured("", "")
    assert "No key was pressed" in d.error.text()


def test_switch_and_theme(app):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtTest import QTest

    from keyeditor.gui import style
    from keyeditor.gui.switch import Switch

    style.apply_theme(app)
    for dark in (True, False):
        style.force_theme(app, dark)
        assert style.tokens() is (style.DARK if dark else style.LIGHT)
        assert "QToolTip" in app.styleSheet()
    style._forced = None
    assert style.tokens() in (style.DARK, style.LIGHT)

    s = Switch("Remapping on")
    s.resize(s.sizeHint())
    assert s.minimumSizeHint() == s.sizeHint()
    assert not s.grab().isNull()
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(5, 5))
    assert s.isChecked()
    s.focusInEvent(QFocusEvent(QFocusEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    assert s._keyboard_focus
    s.setFocus()
    assert not s.grab().isNull()
    s.focusOutEvent(QFocusEvent(QFocusEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason))
    assert not s._keyboard_focus
    s.setEnabled(False)
    assert not s.grab().isNull()
    assert Switch().sizeHint().width() >= Switch.TRACK_W
