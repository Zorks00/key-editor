"""Find, download and verify a newer Key Editor release on GitHub.

A release is offered only when its tag is a plain version number, it has
``key-editor-<version>.tar.gz`` and GitHub reports that file's SHA-256 fingerprint. The download
is checked against it, then ``pkexec`` (which asks for the password) runs
``keyeditor.root_install``: it checks the fingerprint again on a root-only copy, unpacks it
safely and runs the installer from there.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from keyeditor import __version__
from keyeditor.root_install import VERSION_PATTERN

REPO = "Zorks00/key-editor"
APP = "key-editor"

Fetch = Callable[[str], "dict[str, Any] | None"]


class UpdateError(Exception):
    """Checking or downloading failed. The message is safe to show."""


@dataclass(frozen=True)
class Release:
    version: str
    sha256: str

    @property
    def tag(self) -> str:
        return f"v{self.version}"

    @property
    def asset(self) -> str:
        return f"{APP}-{self.version}.tar.gz"

    @property
    def url(self) -> str:
        return f"https://github.com/{REPO}/releases/download/{self.tag}/{self.asset}"


def version_key(version: str) -> tuple:
    """'0.2.0' > '0.2.0rc1' > '0.2.0.dev0' > '0.1.9'. A '+local' part is ignored; other
    unknown text sorts lowest."""
    m = re.match(r"v?(\d+(?:\.\d+)*)(.*)", version.strip().split("+", 1)[0])
    if not m:
        return ((), 0, 0)
    nums = tuple(int(n) for n in m.group(1).split("."))
    nums += (0,) * (3 - len(nums))
    rest = m.group(2).lower().lstrip(".-")
    if not rest:
        return (nums, 3, 0)
    pre = re.match(r"(dev|a|alpha|b|beta|rc)(\d*)", rest)
    if not pre:
        return (nums, 0, 0)
    rank = {"dev": 0, "a": 1, "alpha": 1, "b": 1, "beta": 1, "rc": 2}
    return (nums, rank[pre.group(1)], int(pre.group(2) or 0))


def is_newer(candidate: str, current: str | None) -> bool:
    return current is None or version_key(candidate) > version_key(current)


def fetch_latest(repo: str = REPO) -> dict[str, Any] | None:
    """GitHub's latest-release JSON, or None if there are no releases."""
    if shutil.which("gh"):
        # The user's GitHub login: works for private repositories too.
        r = subprocess.run(
            ["gh", "api", f"repos/{repo}/releases/latest"],
            capture_output=True, text=True, timeout=30, check=False,
        )  # fmt: skip
        if r.returncode == 0:
            return json.loads(r.stdout)
        if "Not Found" in r.stderr or "404" in r.stderr:
            return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "key-editor"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # no releases yet, or a private repo without a gh login
            return None
        raise UpdateError(f"GitHub answered {e.code}") from e
    except (OSError, ValueError) as e:
        raise UpdateError(f"couldn't reach GitHub ({e})") from e


def latest(fetch: Fetch = fetch_latest) -> Release | None:
    data = fetch(REPO)
    if not data or data.get("draft") or data.get("prerelease"):
        return None
    version = str(data.get("tag_name", "")).removeprefix("v")
    if not re.fullmatch(VERSION_PATTERN, version):
        return None  # not a plain version number: never used in file names or commands
    for a in data.get("assets", []):
        digest = str(a.get("digest") or "")
        if a.get("name") == f"{APP}-{version}.tar.gz" and re.fullmatch(
            r"sha256:[0-9a-f]{64}", digest
        ):
            return Release(version, digest.split(":", 1)[1])
    return None


def check(current: str = __version__, fetch: Fetch = fetch_latest) -> Release | None:
    """A newer release than ``current``, or None. Raises UpdateError."""
    new = latest(fetch)
    return new if new is not None and is_newer(new.version, current) else None


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def download(release: Release, dest: Path) -> Path:
    """Fetch the release archive into ``dest`` and check its fingerprint."""
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / release.asset
    if shutil.which("gh"):
        r = subprocess.run(
            ["gh", "release", "download", release.tag, "-R", REPO, "-p", release.asset,
             "-D", str(dest), "--clobber"],
            capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip
        if r.returncode != 0:
            target.unlink(missing_ok=True)
    if not target.exists():
        try:
            with urllib.request.urlopen(release.url, timeout=60) as r, target.open("wb") as f:
                shutil.copyfileobj(r, f)
        except OSError as e:
            target.unlink(missing_ok=True)
            raise UpdateError(f"couldn't download Key Editor {release.version} ({e})") from e
    if sha256_of(target) != release.sha256:
        target.unlink(missing_ok=True)
        raise UpdateError("the download doesn't match its fingerprint, so it was not installed")
    return target


def install_command(archive: Path, release: Release) -> list[str]:
    """pkexec command that re-checks ``archive`` as root and runs its installer.

    The archive sits in the user's cache, so ``keyeditor.root_install`` copies it somewhere
    only root can write and checks the fingerprint again before running anything.
    """
    from keyeditor.root_install import command

    return command(archive, release.sha256, f"{APP}-{release.version}", "scripts/install.sh")
