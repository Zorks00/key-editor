"""The installer and service file must agree with the commands the package really installs."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def scripts():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    return {**data["project"]["scripts"], **data["project"]["gui-scripts"]}


def test_service_command_exists():
    unit = (ROOT / "data" / "keyeditord.service").read_text()
    command = Path(re.search(r"^ExecStart=(\S+)", unit, re.M).group(1)).name
    assert command in scripts(), f"service runs '{command}' but no such command is installed"


def test_installer_links_real_commands():
    installer = (ROOT / "scripts" / "install.sh").read_text()
    for name in re.findall(r"venv/bin/([\w-]+)\"? /usr/local/bin/", installer):
        assert name in scripts(), f"installer links '{name}', which isn't installed"
    assert "keyeditord" in scripts()


def test_versions_match():
    from keyeditor import __version__

    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert data["project"]["version"] == __version__


def test_installer_trims_qt():
    installer = (ROOT / "scripts" / "install.sh").read_text()
    assert "trim_qt.py" in installer and (ROOT / "scripts" / "trim_qt.py").is_file()
    assert "PySide6-Essentials" in (ROOT / "pyproject.toml").read_text()
