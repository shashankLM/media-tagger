"""scripts/install.sh, as far as it runs offline: where it installs, its questions, --uninstall.

Installing downloads Qt, so a real install is run by hand in a throwaway home instead. The
install without git runs here against a stand-in for GitHub, into a venv whose pip only takes
notes. The script runs in a session of its own, without a terminal, so its questions take
their defaults.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fake_github import FakeGitHub

from media_tagger import update
from media_tagger.desktop import installed_files
from media_tagger.update import Installation, Method

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install.sh"

_PIP_STAND_IN = """\
import json, sys
from pathlib import Path

if sys.argv[1:] != ["--version"]:
    notes = Path(sys.prefix) / "pip-installs.json"
    installs = json.loads(notes.read_text()) if notes.exists() else []
    installs.append((Path(sys.argv[-1]) / "pyproject.toml").read_text())
    notes.write_text(json.dumps(installs))
    program = Path(sys.prefix) / "bin" / "media-tagger"
    program.write_text("#!/bin/sh\\n")
    program.chmod(0o755)
print("pip, standing in")
"""


def _run(*args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["sh", str(SCRIPT), *args],
        env={**os.environ, **env},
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


def _path_without(folder: Path, *missing: str) -> str:
    """A PATH with this system's commands, but not those named ``missing``."""
    folder.mkdir()
    for directory in ("/usr/local/bin", "/usr/bin", "/bin"):
        if not Path(directory).is_dir():
            continue
        for command in Path(directory).iterdir():
            link = folder / command.name
            if command.name not in missing and not link.is_symlink():
                link.symlink_to(command)
    return str(folder)


def _app_files(version: str) -> dict[str, str | bytes]:
    """The files of a commit of Media Tagger: this checkout's package and install script."""
    package = ROOT / "src" / "media_tagger"
    files: dict[str, str | bytes] = {
        f"src/media_tagger/{path.relative_to(package).as_posix()}": path.read_bytes()
        for path in package.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    return {**files, "scripts/install.sh": SCRIPT.read_bytes(), "pyproject.toml": f"# {version}\n"}


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    server = FakeGitHub()
    yield server
    server.close()


def _venv_with_pip_stand_in() -> Path:
    """The install's venv, made already, with a pip that notes what it was to install."""
    venv = update.install_clone().parent / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    python = venv / "bin" / "python"
    purelib = subprocess.run(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    pip = Path(purelib) / "pip"
    pip.mkdir(parents=True)
    (pip / "__init__.py").write_text("", encoding="utf-8")
    (pip / "__main__.py").write_text(_PIP_STAND_IN, encoding="utf-8")
    return venv


@pytest.mark.parametrize("downloader", ["curl", "wget"])
def test_without_git_it_installs_and_updates_from_githubs_archive(
    downloader: str, github: FakeGitHub, tmp_path: Path
) -> None:
    if shutil.which(downloader) is None:
        pytest.skip(f"{downloader} isn't installed")
    others = {"curl", "wget"} - {downloader}
    path = _path_without(tmp_path / "bin", "git", *others)
    venv = _venv_with_pip_stand_in()
    first = github.publish("first", _app_files("first"))
    result = _run(PATH=path, MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    assert "git isn't installed, so it comes as GitHub's archive of main." in result.stdout
    assert f"Getting main from {github.web}/archive/refs/heads/main.zip" in result.stdout
    assert f"Media Tagger {first[:7]} is installed." in result.stdout
    assert update.read_record(venv) == Installation(
        Method.USER_ARCHIVE, installed=first, repo=github.repo
    )
    assert os.access(update.install_clone() / "scripts" / "install.sh", os.X_OK)

    second = github.publish("second", _app_files("second"))
    result = _run(PATH=path)
    assert result.returncode == 0, result.stderr
    assert f"Media Tagger {second[:7]} is installed." in result.stdout
    assert update.read_record(venv) == Installation(
        Method.USER_ARCHIVE, installed=second, repo=github.repo
    )
    assert json.loads((venv / "pip-installs.json").read_text()) == ["# first\n", "# second\n"]
    assert (update.install_clone() / "pyproject.toml").read_text() == "# second\n"


def test_without_git_curl_or_wget_it_says_what_it_needs(tmp_path: Path) -> None:
    result = _run(PATH=_path_without(tmp_path / "bin", "git", "curl", "wget"))
    assert result.returncode == 1
    assert "comes down with git, curl or wget, and none of them is installed" in result.stderr
    assert not update.install_clone().parent.exists()


def test_without_git_it_wants_the_repository_on_the_web(tmp_path: Path) -> None:
    result = _run(
        PATH=_path_without(tmp_path / "bin", "git"),
        MEDIA_TAGGER_REPO="git@github.com:someone/media-tagger.git",
    )
    assert result.returncode == 1
    assert "git@github.com:someone/media-tagger.git isn't a web address" in result.stderr
    assert not update.install_clone().parent.exists()
