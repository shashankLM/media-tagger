"""scripts/install.sh, as far as it runs offline: where it installs, its questions, --uninstall.

Installing downloads Qt, so that part is run by hand in a throwaway home instead. The script
runs in a session of its own, without a terminal, so its questions take their defaults.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from media_tagger import update
from media_tagger.desktop import installed_files

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "install.sh"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(SCRIPT), *args],
        env=dict(os.environ),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        start_new_session=True,
    )


def test_the_script_installs_where_the_updater_looks() -> None:
    result = _run("--help")
    assert result.returncode == 0, result.stderr
    assert f"in {update.install_clone().parent}." in result.stdout


def test_unknown_options_are_refused() -> None:
    result = _run("--bogus")
    assert result.returncode == 2
    assert result.stderr.startswith("usage: install.sh")


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
def test_saying_no_to_the_install_changes_nothing(tmp_path: Path) -> None:
    result = subprocess.run(
        ["script", "-qec", f"sh {shlex.quote(str(SCRIPT))}", "/dev/null"],
        input="n\n",
        # Were the answer ignored, the clone would fail here rather than reach the network.
        env={**os.environ, "MEDIA_TAGGER_REPO": str(tmp_path / "no-such-repo")},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout
    assert "Install Media Tagger? [Y/n]" in result.stdout
    assert "Nothing was changed." in result.stdout
    assert not update.install_clone().parent.exists()


class _UserInstall:
    """The files an install leaves, with a stand-in for the installed command."""

    def __init__(self, home: Path) -> None:
        self.app_dir = update.install_clone().parent
        self.venv = self.app_dir / "venv"
        self.program = self.venv / "bin" / "media-tagger"
        self.link = home / ".local" / "bin" / "media-tagger"
        self.entry, self.icon = installed_files()
        self.tags = self.app_dir / "workspaces" / "0123456789abcdef" / "tags.jsonl"
        for path in (self.program, self.link, self.entry, self.icon, self.tags):
            path.parent.mkdir(parents=True, exist_ok=True)
        update.install_clone().mkdir()
        self.program.write_text(
            f'#!/bin/sh\n[ "$1" = --uninstall-desktop ] && rm -f "{self.entry}" "{self.icon}"\n',
            encoding="utf-8",
        )
        self.program.chmod(0o755)
        self.link.symlink_to(self.program)
        self.entry.write_text(f"[Desktop Entry]\nExec={self.program} %F\n", encoding="utf-8")
        self.icon.write_text("<svg/>", encoding="utf-8")
        self.tags.write_text("{}\n", encoding="utf-8")


def test_uninstall_takes_away_the_install_and_keeps_tags(isolated_home: Path) -> None:
    installed = _UserInstall(isolated_home)
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert "Settings and tags are kept" in result.stdout
    for path in (installed.venv, update.install_clone(), installed.entry, installed.icon):
        assert not path.exists(), path
    assert not installed.link.is_symlink()
    assert installed.tags.is_file()


def test_uninstall_leaves_what_another_installation_owns(isolated_home: Path) -> None:
    installed = _UserInstall(isolated_home)
    installed.entry.write_text(
        "[Desktop Entry]\nExec=/checkout/bin/media-tagger %F\n", encoding="utf-8"
    )
    installed.link.unlink()
    installed.link.write_text("#!/bin/sh\n", encoding="utf-8")
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert installed.entry.is_file() and installed.icon.is_file()
    assert installed.link.is_file()
    assert not installed.venv.exists()


def test_uninstall_with_nothing_installed_says_so() -> None:
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (
        f"Media Tagger isn't installed in {update.install_clone().parent}: nothing to remove.\n"
    )
