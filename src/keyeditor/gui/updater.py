"""The "new version available" bar: checks GitHub in the background, installs on request."""

from __future__ import annotations

import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QSettings, QThread, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from keyeditor import updates

CACHE = Path.home() / ".cache" / "key-editor"
DAY_S = 24 * 60 * 60
FIRST_CHECK_MS = 5_000


def settings() -> QSettings:
    return QSettings("key-editor", "key-editor")


class _Worker(QObject):
    done = Signal(object, str)  # result, error

    def __init__(self, fn: Callable[[], object]) -> None:
        super().__init__()
        self.fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self.fn(), "")
        except (updates.UpdateError, OSError, ValueError) as e:
            self.done.emit(None, str(e))


def _in_thread(owner: QObject, fn: Callable[[], object], done) -> _Worker:
    thread = QThread(owner)
    worker = _Worker(fn)
    worker.moveToThread(thread)
    thread.started.connect(worker.run)
    worker.done.connect(done)
    worker.done.connect(thread.quit)
    thread.finished.connect(thread.deleteLater)
    thread.start()
    owner._keep = (thread, worker)  # type: ignore[attr-defined]  # keep both alive
    return worker


def _download(release: updates.Release) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="key-editor-", dir=CACHE))
    try:
        return str(updates.download(release, work))
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise


class UpdateBar(QWidget):
    """Hidden until a newer release is found."""

    def __init__(self, check=updates.check, download=_download) -> None:
        super().__init__()
        self._check, self._download = check, download
        self.release: updates.Release | None = None
        self.busy = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 0, 2, 0)
        self.text = QLabel()
        self.text.setProperty("role", "hint")
        self.text.setWordWrap(True)
        lay.addWidget(self.text, 1)
        self.button = QPushButton("Update")
        self.button.setProperty("kind", "link")
        self.button.clicked.connect(self.install)
        lay.addWidget(self.button)
        self.hide()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_now)

    def start(self) -> None:
        """Check soon after opening (at most once a day), then daily while open."""
        last = float(settings().value("last_update_check", 0) or 0)  # type: ignore[arg-type]
        if time.time() - last > DAY_S:
            QTimer.singleShot(FIRST_CHECK_MS, self.check_now)
        self.timer.start(DAY_S * 1000)

    def check_now(self) -> None:
        if self.busy:
            return
        self.busy = True
        _in_thread(self, self._check, self._checked)

    def _checked(self, release, error: str) -> None:
        self.busy = False
        if error:
            return  # offline etc.: try again tomorrow, nothing to bother the user with
        settings().setValue("last_update_check", time.time())
        self.release = release
        if release is not None:
            self.text.setText(f"Key Editor {release.version} is available.")
            self.button.setEnabled(True)
        self.setVisible(release is not None)

    def install(self) -> None:
        release = self.release
        if release is None or self.busy:
            return
        self.busy = True
        self.button.setEnabled(False)
        self.text.setText("Downloading and checking its fingerprint…")
        _in_thread(self, lambda: self._download(release), self._downloaded)

    def _downloaded(self, archive, error: str) -> None:
        if error or self.release is None:
            self._failed(error or "nothing to install")
            return
        self.text.setText("Installing. Enter your password when asked…")
        command = updates.install_command(Path(archive), self.release)
        self.run_installer(command, Path(archive).parent)

    def run_installer(self, command: list[str], cleanup: Path | None = None) -> None:
        self.proc = QProcess(self)
        self.proc.setProgram(command[0])
        self.proc.setArguments(command[1:])

        def finished(code: int, _status) -> None:
            if cleanup is not None:
                shutil.rmtree(cleanup, ignore_errors=True)
            if code != 0:
                err = bytes(self.proc.readAllStandardError().data()).decode(errors="replace")
                reason = err.strip()[-400:] or "The password may have been cancelled."
                self._failed(f"That didn't finish (code {code}). {reason}")
                return
            self.busy = False
            self.hide()
            self._installed()

        self.proc.finished.connect(finished)
        self.proc.start()

    def _failed(self, error: str) -> None:
        self.busy = False
        QMessageBox.warning(self, "Key Editor", error)
        if self.release is not None:
            self.text.setText(f"Key Editor {self.release.version} is available.")
        self.button.setEnabled(True)

    def _installed(self) -> None:
        version = self.release.version if self.release else ""
        answer = QMessageBox.question(
            self,
            "Key Editor",
            f"Key Editor {version} is installed. Restart the window now to use it?",
        )
        if answer == QMessageBox.StandardButton.Yes:
            restart()


def restart() -> None:
    from PySide6.QtWidgets import QApplication

    QProcess.startDetached("sh", ["-c", "sleep 1; exec key-editor"])
    QApplication.quit()
