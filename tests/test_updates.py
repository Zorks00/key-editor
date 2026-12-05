"""Update checks: versions, GitHub releases, safe download, the window's bar and keyedit update."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import tarfile
import urllib.error
from pathlib import Path

import pytest

from keyeditor import updates
from keyeditor.updates import Release, UpdateError, check, is_newer, latest, version_key

SHA = "b" * 64


def release(version="0.2.0", digest=f"sha256:{SHA}", name=None, **extra):
    return {
        "tag_name": f"v{version}",
        "assets": [{"name": name or f"key-editor-{version}.tar.gz", "digest": digest}],
        **extra,
    }


def make_archive(path: Path, files: dict[str, bytes]) -> str:
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o755
            tar.addfile(info, io.BytesIO(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# --------------------------------------------------------------------------- versions


@pytest.mark.parametrize(
    ("newer", "older"),
    [("0.2.0", "0.1.9"), ("0.1.10", "0.1.9"), ("0.1.0", "0.1.0rc1"), ("0.1.0rc1", "0.1.0.dev3"),
     ("0.1.0b2", "0.1.0b1"), ("v1.0", "0.9"), ("0.0.1", "junk")],
)  # fmt: skip
def test_version_order(newer, older):
    assert is_newer(newer, older) and not is_newer(older, newer)


def test_equal_versions():
    assert not is_newer("0.1.3", "0.1.3")
    assert version_key("1.0+build5") == version_key("1.0.0")
    assert is_newer("0.1.0", None)


# --------------------------------------------------------------------------- releases


def test_latest_and_check():
    new = latest(lambda repo: release())
    assert new == Release("0.2.0", SHA)
    assert new.url.endswith("/v0.2.0/key-editor-0.2.0.tar.gz")
    assert check("0.1.3", lambda repo: release()) == new
    assert check("0.2.0", lambda repo: release()) is None


@pytest.mark.parametrize(
    "data",
    [None, release(digest=None), release(digest="sha1:x"), release(name="other.tar.gz"),
     release(draft=True), release(prerelease=True)],
)  # fmt: skip
def test_unusable_releases_are_ignored(data):
    assert latest(lambda repo: data) is None


def test_fetch_with_and_without_gh(monkeypatch):
    calls = []

    def run(cmd, **_kw):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps(release()), "")

    monkeypatch.setattr(updates.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert updates.fetch_latest()["tag_name"] == "v0.2.0"
    assert calls[0][:2] == ["gh", "api"]
    not_found = subprocess.CompletedProcess([], 1, "", "HTTP 404")
    monkeypatch.setattr(updates.subprocess, "run", lambda cmd, **kw: not_found)
    assert updates.fetch_latest() is None

    monkeypatch.setattr(updates.shutil, "which", lambda _: None)
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda req, timeout: Resp(json.dumps(release()).encode()))  # fmt: skip
    assert updates.fetch_latest()["tag_name"] == "v0.2.0"

    def http(code):
        def fail(req, timeout):
            raise urllib.error.HTTPError(req.full_url, code, "x", None, None)  # type: ignore[arg-type]

        return fail

    monkeypatch.setattr(updates.urllib.request, "urlopen", http(404))
    assert updates.fetch_latest() is None
    monkeypatch.setattr(updates.urllib.request, "urlopen", http(403))
    with pytest.raises(UpdateError, match="403"):
        updates.fetch_latest()

    def offline(req, timeout):
        raise OSError("unreachable")

    monkeypatch.setattr(updates.urllib.request, "urlopen", offline)
    with pytest.raises(UpdateError, match="couldn't reach"):
        updates.fetch_latest()


def serve(monkeypatch, archive: Path) -> None:
    monkeypatch.setattr(updates.shutil, "which", lambda _: None)
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda url, timeout: Resp(archive.read_bytes()))  # fmt: skip


def test_download_verifies_and_installs_through_root_helper(tmp_path, monkeypatch):
    archive = tmp_path / "a.tar.gz"
    sha = make_archive(archive, {"key-editor-0.2.0/scripts/install.sh": b"#!/bin/sh\n"})
    serve(monkeypatch, archive)
    rel = Release("0.2.0", sha)
    path = updates.download(rel, tmp_path / "dl")
    assert path.read_bytes() == archive.read_bytes()
    cmd = updates.install_command(path, rel)
    assert cmd[0] == "pkexec" and cmd[2:5] == ["-I", "-m", "keyeditor.root_install"]
    assert cmd[5:] == [str(path), sha, "key-editor-0.2.0", "scripts/install.sh"]

    with pytest.raises(UpdateError, match="doesn't match its fingerprint"):
        updates.download(Release("0.2.0", "0" * 64), tmp_path / "bad")
    assert not (tmp_path / "bad" / rel.asset).exists()


def test_download_network_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(updates.shutil, "which", lambda _: None)

    def offline(url, timeout):
        raise OSError("unreachable")

    monkeypatch.setattr(updates.urllib.request, "urlopen", offline)
    with pytest.raises(UpdateError, match="couldn't download"):
        updates.download(Release("0.2.0", SHA), tmp_path)


# --------------------------------------------------------------------------- keyedit update


def test_cli_update(monkeypatch, capsys, tmp_path):
    from keyeditor.cli import main as cli

    monkeypatch.setattr(updates, "check", lambda: None)
    assert cli.main(["update"]) == 0
    assert "up to date" in capsys.readouterr().out

    new = Release("9.9.9", SHA)
    monkeypatch.setattr(updates, "check", lambda: new)
    assert cli.main(["update", "--check"]) == 0
    assert "-> 9.9.9" in capsys.readouterr().out

    monkeypatch.setattr(updates, "download", lambda rel, work: work / "x.tar.gz")
    ran = []

    def fake_run(cmd, check):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert cli.main(["update"]) == 0
    assert ran[0][0] == "pkexec" and ran[0][4:] == ["keyeditor.root_install"] + ran[0][5:]
    assert ran[0][6:] == [SHA, "key-editor-9.9.9", "scripts/install.sh"]
    assert "9.9.9 is installed" in capsys.readouterr().out

    def offline():
        raise UpdateError("couldn't reach GitHub (offline)")

    monkeypatch.setattr(updates, "check", offline)
    assert cli.main(["update"]) == 1
    assert "couldn't reach GitHub" in capsys.readouterr().err


# --------------------------------------------------------------------------- window bar

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)


@pytest.fixture
def bar(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox

    from keyeditor.gui import updater

    QApplication.instance() or QApplication([])
    store = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(updater, "settings", lambda: store)
    monkeypatch.setattr(updater, "CACHE", tmp_path / "cache")
    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.No)  # fmt: skip
    b = updater.UpdateBar(check=lambda: Release("9.9.9", SHA))
    b.shown = shown
    return b


def wait_for(condition, ms=3000):
    from PySide6.QtCore import QCoreApplication, QElapsedTimer

    t = QElapsedTimer()
    t.start()
    while not condition() and t.elapsed() < ms:
        QCoreApplication.processEvents()
    return condition()


def test_bar_appears_when_newer_release(bar):
    assert not bar.isVisibleTo(bar.parentWidget() or bar)
    bar.check_now()
    assert wait_for(lambda: bar.release is not None)
    assert not bar.isHidden() and bar.text.text() == "Key Editor 9.9.9 is available."

    bar._check = lambda: None
    bar.check_now()
    assert wait_for(lambda: bar.release is None and bar.isHidden())


def test_bar_quietly_ignores_offline(bar):
    def offline():
        raise UpdateError("offline")

    bar._check = offline
    bar.check_now()
    assert wait_for(lambda: not bar.busy)
    assert bar.isHidden() and not bar.shown


def test_bar_checks_at_most_daily(bar, monkeypatch):
    from keyeditor.gui import updater

    started = []
    monkeypatch.setattr(updater.QTimer, "singleShot", lambda ms, fn: started.append(ms))
    bar.start()
    assert started == [updater.FIRST_CHECK_MS] and bar.timer.isActive()
    updater.settings().setValue("last_update_check", __import__("time").time())
    bar.start()
    assert len(started) == 1  # checked recently: no new start-up check


def test_bar_install_success_and_failure(bar, tmp_path):
    bar.check_now()
    assert wait_for(lambda: bar.release is not None)

    bar._download = lambda rel: (_ for _ in ()).throw(UpdateError("doesn't match its fingerprint"))
    bar.install()
    assert wait_for(lambda: bar.shown)
    assert "fingerprint" in bar.shown[-1] and bar.button.isEnabled() and not bar.busy

    work = tmp_path / "work"
    work.mkdir()
    archive = work / "key-editor-9.9.9.tar.gz"
    bar._download = lambda rel: str(archive)
    commands = []
    bar.run_installer = lambda cmd, cleanup: commands.append((cmd, cleanup))
    bar.install()
    assert wait_for(lambda: commands)
    cmd, cleanup = commands[0]
    assert cmd[5:] == [str(archive), SHA, "key-editor-9.9.9", "scripts/install.sh"]
    assert cleanup == work


def test_bar_installer_result(bar, tmp_path):
    bar.release = Release("9.9.9", SHA)
    bar.show()
    bar.busy = True
    bar.run_installer(["sh", "-c", "echo denied >&2; exit 126"], tmp_path / "gone")
    assert wait_for(lambda: bar.shown)
    assert "code 126" in bar.shown[-1] and "denied" in bar.shown[-1]

    bar.busy = True
    bar.run_installer(["true"])
    assert wait_for(lambda: not bar.busy)
    assert bar.isHidden()  # installed; the restart question was answered "No"


def test_window_has_update_bar(monkeypatch, tmp_path):
    from test_cli_gui import InProcessClient

    from keyeditor.gui.app import MainWindow

    w = MainWindow(InProcessClient(tmp_path))
    assert w.update_bar.isHidden()


@pytest.mark.parametrize("tag", ["v1.0/../../x", "v1.0; rm -rf ~", "vlatest", "v-1"])
def test_odd_version_tags_are_never_offered(tag):
    assert latest(lambda repo: release(tag[1:])) is None
