"""scripts/install.sh, as far as it runs offline: where it installs, its questions, what it
changes when run again, --uninstall.

Installing downloads Qt, so a real install is run by hand in a throwaway home instead. Here
it downloads from a stand-in for GitHub, into a venv whose pip only takes notes. The script
runs in a session of its own, without a terminal, so its questions take their defaults.
"""

from __future__ import annotations

import json
import os
import platform
import pwd
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import venv_stand_in
from fake_github import FakeGitHub

from media_tagger import update
from media_tagger.desktop import installed_files
from media_tagger.update import Installation, Method

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install.sh"
STAND_IN = Path(venv_stand_in.__file__)


@pytest.fixture(autouse=True)
def temp_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The script's TMPDIR, where it keeps its logs and works: one of the test's own."""
    folder = tmp_path / "tmp"
    folder.mkdir()
    monkeypatch.setenv("TMPDIR", str(folder))
    return folder


@pytest.fixture(autouse=True)
def without_pip_and_uv_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep out the settings for pip and uv this session may have, which reach the script."""
    for variable in (
        "PIP_CACHE_DIR",
        "PIP_NO_CACHE_DIR",
        "UV_CACHE_DIR",
        "UV_NO_CACHE",
        "UV_LINK_MODE",
        "UV_PYTHON_PREFERENCE",
    ):
        monkeypatch.delenv(variable, raising=False)


def _logs(temp_folder: Path) -> list[Path]:
    return sorted(temp_folder.glob("media-tagger-install.*"))


def _run(
    *args: str, script: Path = SCRIPT, piped: bool = False, **env: str
) -> subprocess.CompletedProcess[str]:
    """Run ``script``; ``piped`` hands it to sh on standard input, as ``curl … | sh`` does."""
    return subprocess.run(
        ["sh", "-s", "--", *args] if piped else ["sh", str(script), *args],
        input=script.read_text(encoding="utf-8") if piped else None,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        start_new_session=True,
    )


def _on_terminal(
    *args: str,
    answer: str,
    script: Path = SCRIPT,
    piped: bool = False,
    redirect: str = "",
    **env: str,
) -> subprocess.CompletedProcess[str]:
    """Run ``script`` on a terminal, typing ``answer`` to its question; ``piped`` hands it to sh
    on standard input, as ``curl … | sh`` does, and ``redirect`` follows its command. Its output
    is plain unless ``env`` sets ``NO_COLOR`` empty."""
    words = " ".join(shlex.quote(argument) for argument in args)
    quoted = shlex.quote(str(script))
    command = f"cat {quoted} | sh -s -- {words}" if piped else f"sh {quoted} {words}"
    command += redirect
    return subprocess.run(
        ["script", "-qec", command, "/dev/null"],
        input=f"{answer}\n",
        env={**os.environ, "NO_COLOR": "1", **env},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def _shown(path: Path) -> str:
    """``path`` as the script shows it on the terminal, with ~ for the home folder."""
    home = Path(os.environ["HOME"])
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def test_the_script_installs_where_the_updater_looks() -> None:
    result = _run("--help")
    assert result.returncode == 0, result.stderr
    assert f"in {update.install_source().parent}." in result.stdout


def test_unknown_options_are_refused() -> None:
    result = _run("--bogus")
    assert result.returncode == 2
    assert result.stderr.startswith("usage: install.sh")


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
def test_saying_no_to_the_install_changes_nothing(temp_folder: Path) -> None:
    # Were the answer ignored, the download would fail here rather than reach the network.
    result = _on_terminal(answer="n", MEDIA_TAGGER_REPO="http://127.0.0.1:9/someone/media-tagger")
    assert result.returncode == 0, result.stdout
    assert "Install Media Tagger? [Y/n]" in result.stdout
    assert "Nothing was changed." in result.stdout
    assert not update.install_source().parent.exists()
    assert _logs(temp_folder) == [], "a run that changes nothing keeps no log"


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
def test_from_a_clone_made_over_ssh_it_downloads_from_github_over_https(tmp_path: Path) -> None:
    clone = tmp_path / "clone"
    (clone / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPT, clone / "scripts" / "install.sh")
    (clone / "src" / "media_tagger").mkdir(parents=True)
    (clone / "src" / "media_tagger" / "__init__.py").write_text("", encoding="utf-8")
    subprocess.run(["git", "init", "--quiet", str(clone)], check=True)
    ssh = "git@github.com:someone/media-tagger.git"
    subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", ssh], check=True)
    result = _on_terminal(answer="n", script=clone / "scripts" / "install.sh")
    assert "It comes from https://github.com/someone/media-tagger, and updates" in result.stdout
    assert "Nothing was changed." in result.stdout


class _Places:
    """Where the user install keeps its parts."""

    def __init__(self, home: Path) -> None:
        self.source = update.install_source()
        self.app_dir = self.source.parent
        self.venv = self.app_dir / "venv"
        self.program = self.venv / "bin" / "media-tagger"
        self.bin = home / ".local" / "bin"
        self.link = self.bin / "media-tagger"
        self.entry, self.icon = installed_files()
        self.downloaded_uv = self.app_dir / "downloaded-uv"


class _UserInstall(_Places):
    """The files an install leaves, with a stand-in for the installed command."""

    def __init__(self, home: Path) -> None:
        super().__init__(home)
        self.tags = self.app_dir / "workspaces" / "0123456789abcdef" / "tags.jsonl"
        for path in (self.program, self.link, self.entry, self.icon, self.tags):
            path.parent.mkdir(parents=True, exist_ok=True)
        update.install_source().mkdir()
        self.program.write_text(
            f'#!/bin/sh\n[ "$1" = --uninstall-desktop ] && rm -f "{self.entry}" "{self.icon}" &&\n'
            "    echo 'Removed Media Tagger from the app menu'\n",
            encoding="utf-8",
        )
        self.program.chmod(0o755)
        self.link.symlink_to(self.program)
        self.entry.write_text(f"[Desktop Entry]\nExec={self.program} %F\n", encoding="utf-8")
        self.icon.write_text("<svg/>", encoding="utf-8")
        self.tags.write_text("{}\n", encoding="utf-8")


def test_uninstall_takes_away_the_install_and_keeps_tags(
    isolated_home: Path, temp_folder: Path
) -> None:
    installed = _UserInstall(isolated_home)
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Removed Media Tagger. Settings and tags are kept.\n"
    for path in (installed.venv, update.install_source(), installed.entry, installed.icon):
        assert not path.exists(), path
    assert not installed.link.is_symlink()
    assert installed.tags.is_file()
    assert _logs(temp_folder) == []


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
    app_dir = _shown(update.install_source().parent)
    assert result.stdout == f"Media Tagger isn't installed in {app_dir}: nothing to remove.\n"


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
    """The files of a release of Media Tagger: this checkout's package and install script,
    saying they are ``version``."""
    package = ROOT / "src" / "media_tagger"
    files: dict[str, str | bytes] = {
        f"src/media_tagger/{path.relative_to(package).as_posix()}": path.read_bytes()
        for path in package.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    init = (package / "__init__.py").read_text(encoding="utf-8")
    init = re.sub(r'^__version__ = ".*"$', f'__version__ = "{version}"', init, flags=re.MULTILINE)
    files["src/media_tagger/__init__.py"] = init
    return {**files, "scripts/install.sh": SCRIPT.read_bytes(), "pyproject.toml": f"# {version}\n"}


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    server = FakeGitHub()
    yield server
    server.close()


def _venv_with_pip_stand_in() -> Path:
    """The install's venv, made already, with a pip that notes what it was to install."""
    return venv_stand_in.make(update.install_source().parent / "venv")


def _python_saying(version: tuple[int, int], path: Path) -> Path:
    """A Python at ``path`` that says it is ``version`` to code it runs, makes venvs with the
    pip stand-in, and runs anything else as this Python."""
    path.parent.mkdir(parents=True, exist_ok=True)
    claim = f"import sys; sys.version_info = {(*version, 0)!r}; exec(sys.argv[1])"
    path.write_text(
        "#!/bin/sh\n"
        f'[ "$1 $2" = "-m venv" ] && exec {sys.executable} {STAND_IN} "$3"\n'
        f'[ "$1" = -c ] && exec {sys.executable} -c {shlex.quote(claim)} "$2"\n'
        f'exec {sys.executable} "$@"\n',
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def _uv_stand_in(path: Path, log: Path) -> Path:
    """A uv at ``path`` that notes how it was run, after the settings the script gives uv. It
    makes venvs with the pip stand-in, and as uv does, says where it keeps Pythons and removes
    one by the name of its folder, with the links that led to it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "#!/bin/sh\n"
        "{ env | grep -E '^UV_(PYTHON_PREFERENCE|LINK_MODE|NO_CACHE)=' | sort | tr '\\n' ' '\n"
        f'  printf "%s\\n" "$*"; }} >> {log}\n'
        "pythons=${UV_PYTHON_INSTALL_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/uv/python}\n"
        'case "$1 $2" in\n'
        '"python dir") echo "$pythons"; exit 0 ;;\n'
        '"python uninstall")\n'
        '    [ -n "$3" ] || exit 2\n'
        '    rm -rf "$pythons/$3"\n'
        '    for link in "$pythons"/*; do\n'
        '        [ -L "$link" ] && [ ! -e "$link" ] && rm -f "$link"\n'
        "    done\n"
        "    exit 0 ;;\n"
        "esac\n"
        "echo 'uv, standing in'\n"
        'for venv in "$@"; do :; done\n'
        f'exec {sys.executable} {STAND_IN} "$venv"\n',
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def _installed(version: str, commit: str, github: FakeGitHub) -> Installation:
    return Installation(Method.USER_INSTALL, installed=commit, repo=github.repo, version=version)


@pytest.mark.parametrize("downloader", ["curl", "wget"])
def test_the_install_command_installs_the_newest_release_even_with_git_at_hand(
    downloader: str, github: FakeGitHub, tmp_path: Path
) -> None:
    if shutil.which(downloader) is None:
        pytest.skip(f"{downloader} isn't installed")
    path = _path_without(tmp_path / "bin", *({"curl", "wget"} - {downloader}))
    assert shutil.which("git", path=path) is not None
    venv = _venv_with_pip_stand_in()
    first = github.release("0.1.0", _app_files("0.1.0"))
    result = _run(piped=True, PATH=path, MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    assert "This installs the newest Media Tagger for" in result.stdout
    assert "astral.sh" not in result.stdout, "a venv ready already needs no uv"
    assert f"It comes from {github.web}, and updates itself from the releases" in result.stdout
    assert "==> Downloading Media Tagger 0.1.0\n" in result.stdout
    assert "Media Tagger 0.1.0 is installed." in result.stdout
    assert update.read_record(venv) == _installed("0.1.0", first, github)
    assert os.access(update.install_source() / "scripts" / "install.sh", os.X_OK)
    assert not (update.install_source() / ".git").exists()

    github.release("0.2.0", _app_files("0.2.0"))
    third = github.release("0.10.0", _app_files("0.10.0"))
    result = _run(piped=True, PATH=path)
    assert result.returncode == 0, result.stderr
    assert "Media Tagger 0.10.0 is installed." in result.stdout
    assert update.read_record(venv) == _installed("0.10.0", third, github)
    assert json.loads((venv / "pip-installs.json").read_text()) == ["# 0.1.0\n", "# 0.10.0\n"]
    assert (update.install_source() / "pyproject.toml").read_text() == "# 0.10.0\n"


@pytest.mark.parametrize("downloader", ["curl", "wget", "busybox"])
def test_the_newest_release_is_found_through_every_redirect(
    downloader: str, github: FakeGitHub, tmp_path: Path, isolated_home: Path
) -> None:
    """A renamed repository adds a redirect, curl may follow them by itself, and busybox's
    wget takes few options."""
    program = shutil.which(downloader)
    if program is None:
        pytest.skip(f"{downloader} isn't installed")
    tools = tmp_path / "bin"
    if downloader == "busybox":
        path = _path_without(tools, "curl", "wget")
        (tools / "wget").symlink_to(program)
    else:
        path = _path_without(tools, *({"curl", "wget"} - {downloader}))
    (isolated_home / ".curlrc").write_text("location\n", encoding="utf-8")
    github.old_name = "tagger"
    _venv_with_pip_stand_in()
    github.release("0.1.0", _app_files("0.1.0"))
    old_address = github.web.removesuffix(github.web.rsplit("/", 1)[1]) + "tagger"
    result = _run(PATH=path, MEDIA_TAGGER_REPO=old_address)
    assert result.returncode == 0, result.stderr
    assert "Media Tagger 0.1.0 is installed." in result.stdout


def test_a_version_named_is_installed_even_an_older_one(github: FakeGitHub) -> None:
    venv = _venv_with_pip_stand_in()
    first = github.release("0.1.0", _app_files("0.1.0"))
    github.release("0.2.0", _app_files("0.2.0"))
    result = _run(piped=True, MEDIA_TAGGER_REPO=github.repo, MEDIA_TAGGER_VERSION="v0.1.0")
    assert result.returncode == 0, result.stderr
    assert "This installs Media Tagger 0.1.0 for" in result.stdout
    assert "Media Tagger 0.1.0 is installed." in result.stdout
    assert update.read_record(venv) == _installed("0.1.0", first, github)
    assert not [seen for seen in github.requests if seen.path.endswith("/releases/latest")]


@pytest.mark.parametrize(
    ("setting", "reason"),
    [
        ({"MEDIA_TAGGER_VERSION": "latest"}, "MEDIA_TAGGER_VERSION=latest isn't a version"),
        ({"MEDIA_TAGGER_VERSION": "0.9.0"}, "couldn't download http://.*/v0\\.9\\.0\\.zip"),
        ({}, "couldn't find the newest release at http://"),
    ],
    ids=["not a version", "no such release", "no release at all"],
)
def test_what_cant_be_installed_changes_nothing(
    github: FakeGitHub, setting: dict[str, str], reason: str, temp_folder: Path
) -> None:
    if "MEDIA_TAGGER_VERSION" in setting:
        github.release("0.1.0", _app_files("0.1.0"))
    result = _run(piped=True, MEDIA_TAGGER_REPO=github.repo, **setting)
    assert result.returncode == 1
    assert re.search(reason, result.stderr), result.stderr
    assert not update.install_source().parent.exists()
    [log] = _logs(temp_folder)
    assert result.stderr.endswith(f"Log of this install, for what went wrong: {log}\n")


def test_a_release_whose_files_say_another_version_isnt_installed(
    github: FakeGitHub, temp_folder: Path
) -> None:
    venv = _venv_with_pip_stand_in()
    github.release("0.2.0", _app_files("0.1.9"))
    result = _run(MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 1
    reason = "The archive of Media Tagger 0.2.0 holds 0.1.9 instead."
    assert reason in result.stderr
    assert update.read_record(venv) is None
    [log] = _logs(temp_folder)
    assert reason in log.read_text()


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


@pytest.fixture
def clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A clone of Media Tagger 0.3.0 whose origin is on GitHub."""
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Tester")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "tester@example.com")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    clone = tmp_path / "clone"
    files = {**_app_files("0.3.0"), ".gitignore": "scratch/\n"}
    for name, content in files.items():
        path = clone / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)
    (clone / "scripts" / "install.sh").chmod(0o755)
    subprocess.run(["git", "init", "--quiet", str(clone)], check=True)
    _git(clone, "add", "--all")
    _git(clone, "commit", "--quiet", "--message", "0.3.0")
    _git(clone, "remote", "add", "origin", "https://github.com/someone/media-tagger.git")
    return clone.resolve()


_GITHUB_REPO = "https://github.com/someone/media-tagger.git"


def _local_build(commit: str) -> Installation:
    return Installation(
        Method.USER_INSTALL, installed=commit, repo=_GITHUB_REPO, version="0.3.0", local=True
    )


def test_local_installs_the_clone_as_it_is_and_leaves_the_clone_alone(clone: Path) -> None:
    venv = _venv_with_pip_stand_in()
    head = _git(clone, "rev-parse", "HEAD")
    (clone / "pyproject.toml").write_text("# changed, not committed\n", encoding="utf-8")
    (clone / "NOTES.md").write_text("new, not added\n", encoding="utf-8")
    (clone / "scratch").mkdir()
    (clone / "scratch" / "ignored.txt").write_text("ignored\n", encoding="utf-8")
    before = _git(clone, "status", "--porcelain", "--untracked-files=all")
    result = _run("--local", script=clone / "scripts" / "install.sh")
    assert result.returncode == 0, result.stderr
    assert f"This installs a local build of {clone} for" in result.stdout
    assert "changes not yet committed included" in result.stdout
    assert f"==> Packing {clone}\n==> Installing the local build and Qt" in result.stdout
    assert "Media Tagger 0.3.0 (local build) is installed." in result.stdout
    assert update.read_record(venv) == _local_build(head)
    source = update.install_source()
    assert (source / "pyproject.toml").read_text() == "# changed, not committed\n"
    assert (source / "NOTES.md").is_file()
    assert os.access(source / "scripts" / "install.sh", os.X_OK)
    assert not (source / "scratch").exists() and not (source / ".git").exists()
    assert _git(clone, "status", "--porcelain", "--untracked-files=all") == before


def test_local_with_a_commit_installs_that_commit_alone(clone: Path) -> None:
    venv = _venv_with_pip_stand_in()
    head = _git(clone, "rev-parse", "HEAD")
    (clone / "pyproject.toml").write_text("# changed, not committed\n", encoding="utf-8")
    result = _run("--local=HEAD", script=clone / "scripts" / "install.sh")
    assert result.returncode == 0, result.stderr
    assert "It is built from HEAD, and the releases at" in result.stdout
    assert f"==> Packing {clone} at HEAD\n" in result.stdout
    assert (update.install_source() / "pyproject.toml").read_text() == "# 0.3.0\n"
    assert update.read_record(venv) == _local_build(head)


@pytest.mark.parametrize(
    ("origin", "recorded"),
    [
        ("ssh://git@github.com/someone/media-tagger.git", _GITHUB_REPO),
        ("git@github.com:someone/media-tagger.git", _GITHUB_REPO),
        ("https://me:ghp_secret@github.com/someone/media-tagger.git", _GITHUB_REPO),
        (
            "git@github-work:someone/media-tagger.git",
            "https://github.com/shashankLM/media-tagger.git",
        ),
    ],
    ids=["ssh", "scp", "token", "host alias"],
)
def test_a_local_build_takes_the_origin_as_a_web_address_without_credentials(
    clone: Path, origin: str, recorded: str
) -> None:
    venv = _venv_with_pip_stand_in()
    _git(clone, "remote", "set-url", "origin", origin)
    result = _run("--local=HEAD", script=clone / "scripts" / "install.sh")
    assert result.returncode == 0, result.stderr
    installed = update.read_record(venv)
    assert installed is not None and installed.repo == recorded
    assert "ghp_secret" not in result.stdout + result.stderr


def test_a_repository_given_with_credentials_is_recorded_without_them(
    github: FakeGitHub,
) -> None:
    venv = _venv_with_pip_stand_in()
    first = github.release("0.1.0", _app_files("0.1.0"))
    given = github.repo.replace("http://", "http://me:ghp_secret@")
    result = _run(MEDIA_TAGGER_REPO=given)
    assert result.returncode == 0, result.stderr
    assert update.read_record(venv) == _installed("0.1.0", first, github)
    assert "ghp_secret" not in result.stdout + result.stderr


def test_local_wants_a_clone_and_a_commit_it_has(clone: Path) -> None:
    result = _run("--local", piped=True)
    assert result.returncode == 1
    assert "--local installs the clone this script is in, and it doesn't run" in result.stderr
    result = _run("--local=nowhere", script=clone / "scripts" / "install.sh")
    assert result.returncode == 1
    assert f"{clone} has no commit nowhere" in result.stderr
    assert not update.install_source().parent.exists()
    assert _run("--local=", script=clone / "scripts" / "install.sh").returncode == 2


@pytest.mark.skipif(shutil.which("make") is None, reason="make reads the Makefile")
@pytest.mark.parametrize(
    ("variables", "command"),
    [
        ([], "MEDIA_TAGGER_VERSION= sh scripts/install.sh --local"),
        (["REV=HEAD"], "MEDIA_TAGGER_VERSION= sh scripts/install.sh --local=HEAD"),
        (["VERSION=0.2.0"], "MEDIA_TAGGER_VERSION=0.2.0 sh scripts/install.sh"),
    ],
)
def test_make_install_installs_the_checkout_a_commit_of_it_or_a_release(
    variables: list[str], command: str
) -> None:
    result = subprocess.run(
        ["make", "--no-print-directory", "-n", "-C", str(ROOT), "install", *variables],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == command


def test_running_it_again_puts_a_release_in_place_of_an_install_from_before_releases(
    github: FakeGitHub,
) -> None:
    venv = _venv_with_pip_stand_in()
    clone = update.install_source()
    (clone / ".git").mkdir(parents=True)
    record = {"clone": str(clone), "commit": "a" * 40}
    (venv / update.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    first = github.release("0.1.0", _app_files("0.1.0"))
    result = _run(piped=True, MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    assert "Media Tagger 0.1.0 is installed." in result.stdout
    assert update.read_record(venv) == _installed("0.1.0", first, github)
    assert not (clone / ".git").exists()


def test_the_installed_script_updates_from_its_record_in_a_home_kept_in_git(
    github: FakeGitHub, isolated_home: Path
) -> None:
    venv = _venv_with_pip_stand_in()
    github.release("0.1.0", _app_files("0.1.0"))
    assert _run(piped=True, MEDIA_TAGGER_REPO=github.repo).returncode == 0
    subprocess.run(["git", "init", "--quiet", str(isolated_home)], check=True)
    dotfiles = "http://127.0.0.1:9/someone/dotfiles.git"
    subprocess.run(
        ["git", "-C", str(isolated_home), "remote", "add", "origin", dotfiles], check=True
    )
    second = github.release("0.2.0", _app_files("0.2.0"))
    result = _run(script=update.install_source() / "scripts" / "install.sh")
    assert result.returncode == 0, result.stderr
    assert "Media Tagger 0.2.0 is installed." in result.stdout
    assert update.read_record(venv) == _installed("0.2.0", second, github)


def test_without_curl_or_wget_it_says_what_it_needs(tmp_path: Path) -> None:
    result = _run(PATH=_path_without(tmp_path / "bin", "curl", "wget"))
    assert result.returncode == 1
    assert "downloads with curl or wget, and neither is installed" in result.stderr
    assert not update.install_source().parent.exists()


def test_it_wants_the_repository_on_the_web(tmp_path: Path) -> None:
    bare = tmp_path / "media-tagger.git"
    result = _run(MEDIA_TAGGER_REPO=str(bare))
    assert result.returncode == 1
    assert f"{bare} isn't a web address" in result.stderr
    assert not update.install_source().parent.exists()


@pytest.mark.parametrize(
    ("version", "taken"),
    [((3, 10), False), ((3, 11), True), ((3, 14), True), ((3, 15), False)],
    ids=["3.10", "3.11", "3.14", "3.15"],
)
def test_the_venv_is_made_with_a_python_the_installed_qt_runs_on(
    version: tuple[int, int], taken: bool, github: FakeGitHub, tmp_path: Path
) -> None:
    python = _python_saying(version, tmp_path / "named" / "python3")
    github.release("0.1.0", _app_files("0.1.0"))
    tools = _tools(tmp_path / "bin")
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo, MEDIA_TAGGER_PYTHON=str(python))
    assert "astral.sh" not in result.stdout, "a Python named needs no uv"
    venv = update.install_source().parent / "venv"
    if taken:
        assert result.returncode == 0, result.stderr
        assert update.read_record(venv) is not None
    else:
        assert result.returncode == 1
        assert f"{python} isn't Python 3.11 to 3.14" in result.stderr
        assert not venv.exists()


def test_a_venv_on_a_python_the_installed_qt_doesnt_run_on_is_made_again(
    github: FakeGitHub, tmp_path: Path
) -> None:
    venv = _venv_with_pip_stand_in()
    (venv / "bin" / "python").unlink()
    _python_saying((3, 15), venv / "bin" / "python")
    (venv / "left-behind").touch()
    python = _python_saying((3, 14), tmp_path / "bin" / "python3")
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(MEDIA_TAGGER_REPO=github.repo, MEDIA_TAGGER_PYTHON=str(python))
    assert result.returncode == 0, result.stderr
    assert f"==> Making a Python environment with {python}\n" in result.stdout
    assert not (venv / "left-behind").exists()
    assert update.read_record(venv) is not None


def _tools(folder: Path, *missing: str, python: tuple[int, int] = (3, 14)) -> Path:
    """This system's commands for PATH, without uv or those ``missing``, and python3 a
    stand-in for ``python`` that makes venvs with the pip stand-in."""
    _path_without(folder, "uv", "python3", *missing)
    _python_saying(python, folder / "python3")
    return folder


def _astral(tools: Path, uv_log: Path, *, reachable: bool = True) -> Path:
    """A curl in ``tools`` that hands out a uv installer for astral.sh, which puts uv, a stand-in
    noting its runs in ``uv_log``, and uvx in place, and leaves its receipt, as uv's does; other
    addresses go to the real curl. Returns the folder of the release, where the installer notes
    how it ran."""
    real = shutil.which("curl")
    if real is None:
        pytest.skip("curl isn't installed")
    release = tools.parent / "uv-release"
    _uv_stand_in(release / "uv", uv_log)
    installer = release / "install.sh"
    installer.write_text(
        "#!/bin/sh\n"
        'echo "uv\'s installer, standing in"\n'
        'mkdir -p "$UV_INSTALL_DIR"\n'
        f'cp {release / "uv"} "$UV_INSTALL_DIR/uv"\n'
        'touch "$UV_INSTALL_DIR/uvx"\n'
        'receipts="${XDG_CONFIG_HOME:-$HOME/.config}/uv"\n'
        'mkdir -p "$receipts" && echo "{}" > "$receipts/uv-receipt.json"\n'
        f'echo "UV_NO_MODIFY_PATH=$UV_NO_MODIFY_PATH" > {release / "installer.log"}\n',
        encoding="utf-8",
    )
    serve = (
        f'while [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done\ncp {installer} "$out"\n'
        if reachable
        else "exit 6\n"
    )
    (tools / "curl").write_text(
        f'#!/bin/sh\ncase "$*" in *https://astral.sh/*) ;; *) exec {real} "$@" ;; esac\n{serve}',
        encoding="utf-8",
    )
    (tools / "curl").chmod(0o755)
    return release


def _uv_ran(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _new_venv(venv: Path, *, cache_named: bool = False) -> str:
    """How the script has uv make ``venv``, as the uv stand-in notes it."""
    no_cache = "" if cache_named else "UV_NO_CACHE=1 "
    return (
        f"UV_LINK_MODE=copy {no_cache}UV_PYTHON_PREFERENCE=only-managed "
        f"venv --seed --python >=3.11,<3.15 {venv}"
    )


def _pip_runs(venv: Path) -> list[dict[str, object]]:
    """How the pip stand-in in ``venv`` was run to install: its options, and PIP_NO_CACHE_DIR."""
    return json.loads((venv / "pip-runs.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("where", ["PATH", ".local/bin", ".cargo/bin"])
def test_the_uv_at_hand_makes_the_venv_on_a_python_of_its_own(
    where: str, github: FakeGitHub, tmp_path: Path, isolated_home: Path
) -> None:
    """uv's own Python, which neither apt nor conda changing theirs can break."""
    log = tmp_path / "uv.log"
    tools = _tools(tmp_path / "bin")
    _uv_stand_in((tools if where == "PATH" else isolated_home / where) / "uv", log)
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    venv = update.install_source().parent / "venv"
    assert _uv_ran(log) == [_new_venv(venv)]
    assert "==> Making a Python environment with uv\n" in result.stdout
    assert "astral.sh" not in result.stdout + result.stderr
    assert update.read_record(venv) is not None
    assert not _Places(isolated_home).downloaded_uv.exists(), "a uv at hand is the user's"


@pytest.mark.parametrize(
    "named",
    [(), ("PIP",), ("UV",), ("PIP", "UV")],
    ids=["no cache named", "pip cache named", "uv cache named", "both named"],
)
def test_pip_and_uv_keep_no_cache_unless_one_is_named(
    named: tuple[str, ...], github: FakeGitHub, tmp_path: Path
) -> None:
    """What they download, Qt's few hundred MB among it, would stay in their caches. A cache
    named for one of them leaves the other without."""
    log = tmp_path / "uv.log"
    tools = _tools(tmp_path / "bin")
    _uv_stand_in(tools / "uv", log)
    caches = {f"{tool}_CACHE_DIR": str(tmp_path / tool.lower()) for tool in named}
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo, **caches)
    assert result.returncode == 0, result.stderr
    venv = update.install_source().parent / "venv"
    assert _uv_ran(log) == [_new_venv(venv, cache_named="UV" in named)]
    [run] = _pip_runs(venv)
    assert run["PIP_NO_CACHE_DIR"] == (None if "PIP" in named else "1")
    assert isinstance(run["options"], list)
    assert ("--no-cache-dir" in run["options"]) == ("PIP" not in named)


def test_without_uv_the_install_gets_it_from_astral(
    github: FakeGitHub, tmp_path: Path, isolated_home: Path
) -> None:
    log = tmp_path / "uv.log"
    tools = _tools(tmp_path / "bin", "curl")
    release = _astral(tools, log)
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    bin_dir = isolated_home / ".local" / "bin"
    shown = f"  uv, from astral.sh, for the Python it runs on, in {_shown(bin_dir)}\n"
    assert shown in result.stdout
    assert "==> Downloading uv from astral.sh\n" in result.stderr
    assert (release / "installer.log").read_text(encoding="utf-8") == "UV_NO_MODIFY_PATH=1\n"
    venv = update.install_source().parent / "venv"
    assert _uv_ran(log) == [_new_venv(venv)]
    assert (bin_dir / "uv").is_file()
    assert update.read_record(venv) is not None
    assert _Places(isolated_home).downloaded_uv.is_file(), "--uninstall offers to remove it"


def test_a_reinstall_says_it_gets_uv_even_with_a_python_environment_there(
    github: FakeGitHub, tmp_path: Path, isolated_home: Path
) -> None:
    _venv_with_pip_stand_in()
    tools = _tools(tmp_path / "bin", "curl")
    _astral(tools, tmp_path / "uv.log")
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run("--reinstall", PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    bin_dir = _shown(isolated_home / ".local" / "bin")
    assert f"  uv, from astral.sh, for the Python it runs on, in {bin_dir}\n" in result.stdout
    assert "==> Making a Python environment with uv\n" in result.stdout


@pytest.mark.parametrize("uv", ["out of reach", "failing"])
def test_python3_makes_the_venv_when_uv_cant(uv: str, github: FakeGitHub, tmp_path: Path) -> None:
    log = tmp_path / "uv.log"
    tools = _tools(tmp_path / "bin", "curl")
    _astral(tools, log, reachable=False)
    if uv == "failing":
        (tools / "uv").write_text(
            '#!/bin/sh\nfor venv in "$@"; do :; done\n'
            f'mkdir -p "$venv" && touch "$venv/left-by-uv" && echo uv failed >> {log}\nexit 2\n',
            encoding="utf-8",
        )
        (tools / "uv").chmod(0o755)
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    why = {
        "out of reach": "Couldn't get uv to make the Python environment with",
        "failing": "uv couldn't make the Python environment",
    }[uv]
    fallback = (
        f"{why}, so python3 makes it instead.\n==> Making a Python environment with python3\n"
    )
    assert fallback in result.stdout
    venv = update.install_source().parent / "venv"
    assert _uv_ran(log) == ([] if uv == "out of reach" else ["uv failed"])
    assert not (venv / "left-by-uv").exists()
    assert update.read_record(venv) is not None


def test_with_neither_uv_nor_a_python3_to_use_it_says_what_it_needs(
    github: FakeGitHub, tmp_path: Path
) -> None:
    tools = _tools(tmp_path / "bin", "curl", python=(3, 10))
    _astral(tools, tmp_path / "uv.log", reachable=False)
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 1
    assert (
        "Media Tagger needs uv (https://docs.astral.sh/uv/, no sudo needed) or Python 3.11 to "
        "3.14 that can make a venv, and python3 isn't Python 3.11 to 3.14. Install uv, or point "
        "MEDIA_TAGGER_PYTHON at such a Python, then run this again."
    ) in result.stderr
    assert not (update.install_source().parent / "venv").exists()


def test_a_python_named_makes_the_venv_even_with_uv_at_hand(
    github: FakeGitHub, tmp_path: Path
) -> None:
    log = tmp_path / "uv.log"
    tools = _tools(tmp_path / "bin")
    _uv_stand_in(tools / "uv", log)
    python = _python_saying((3, 11), tmp_path / "elsewhere" / "python3.11")
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo, MEDIA_TAGGER_PYTHON=str(python))
    assert result.returncode == 0, result.stderr
    assert _uv_ran(log) == []
    assert "astral.sh" not in result.stdout
    assert f"==> Making a Python environment with {python}\n" in result.stdout


def test_the_uv_the_install_downloaded_goes_with_it(
    github: FakeGitHub, tmp_path: Path, isolated_home: Path
) -> None:
    tools = _tools(tmp_path / "bin", "curl")
    _astral(tools, tmp_path / "uv.log")
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    installed = _Places(isolated_home)
    result = _run("--uninstall", PATH=str(tools))
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Removed Media Tagger and uv. Settings and tags are kept.\n"
    receipt = _uv_receipt()
    for path in (installed.bin / "uv", installed.bin / "uvx", receipt.parent, installed.app_dir):
        assert not path.exists(), path


def test_uninstall_takes_away_the_uv_a_failed_install_downloaded(
    github: FakeGitHub, tmp_path: Path, isolated_home: Path
) -> None:
    """Such an install leaves nothing of Media Tagger's but its note that it downloaded uv."""
    tools = _tools(tmp_path / "bin", "curl", python=(3, 10))
    release = _astral(tools, tmp_path / "uv.log")
    (release / "uv").write_text(
        "#!/bin/sh\necho 'error: Failed to download Python' >&2\nexit 2\n", encoding="utf-8"
    )
    github.release("0.1.0", _app_files("0.1.0"))
    failed = _run(PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert failed.returncode == 1
    installed = _Places(isolated_home)
    assert installed.downloaded_uv.is_file() and not installed.venv.exists()
    result = _run("--uninstall", PATH=str(tools))
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Removed Media Tagger and uv. Settings and tags are kept.\n"
    receipt = _uv_receipt()
    for path in (installed.bin / "uv", installed.bin / "uvx", receipt.parent, installed.app_dir):
        assert not path.exists(), path


UV_PYTHON = "cpython-3.14.11-linux-x86_64-gnu"


def _uv_receipt() -> Path:
    """Where uv's installer leaves its receipt."""
    return Path(os.environ["XDG_CONFIG_HOME"]) / "uv" / "uv-receipt.json"


def _downloaded_uv(installed: _Places, log: Path, *, on_its_python: bool = True) -> Path:
    """What the install leaves when it downloaded uv: the uv stand-in, noting its runs in
    ``log``, uvx, the receipt of uv's installer and the install's note. The venv runs on the
    Python uv got for it, which uv names by a link with the minor version alone, unless not
    ``on_its_python``. Returns the folder uv keeps its Pythons in."""
    _uv_stand_in(installed.bin / "uv", log)
    (installed.bin / "uvx").touch()
    receipt = _uv_receipt()
    receipt.parent.mkdir(parents=True)
    receipt.write_text("{}\n", encoding="utf-8")
    installed.downloaded_uv.touch()
    pythons = Path(os.environ["XDG_DATA_HOME"]) / "uv" / "python"
    (pythons / UV_PYTHON / "bin").mkdir(parents=True)
    (pythons / "cpython-3.14-linux-x86_64-gnu").symlink_to(pythons / UV_PYTHON)
    (pythons / ".gitignore").write_text("*\n", encoding="utf-8")
    (pythons / ".lock").touch()
    (pythons / ".temp").mkdir()
    python = pythons / "cpython-3.14-linux-x86_64-gnu" if on_its_python else Path(sys.base_prefix)
    (installed.venv / "pyvenv.cfg").write_text(f"home = {python / 'bin'}\n", encoding="utf-8")
    return pythons


def test_uninstall_takes_away_the_uv_the_install_downloaded_with_its_python(
    isolated_home: Path, tmp_path: Path, temp_folder: Path
) -> None:
    installed = _UserInstall(isolated_home)
    log = tmp_path / "uv.log"
    pythons = _downloaded_uv(installed, log)
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Removed Media Tagger, uv and its Python. Settings and tags are kept.\n"
    assert _uv_ran(log) == [
        "UV_NO_CACHE=1 python dir",
        f"UV_NO_CACHE=1 python uninstall {UV_PYTHON}",
    ]
    receipt = _uv_receipt()
    for path in (installed.bin / "uv", installed.bin / "uvx", receipt.parent, pythons.parent):
        assert not path.exists(), path
    assert not installed.downloaded_uv.exists()
    assert installed.tags.is_file()
    assert _logs(temp_folder) == []


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
def test_uninstall_asks_before_it_takes_away_uv(isolated_home: Path, tmp_path: Path) -> None:
    installed = _UserInstall(isolated_home)
    log = tmp_path / "uv.log"
    pythons = _downloaded_uv(installed, log)
    result = _on_terminal("--uninstall", answer="y\nn")
    assert result.returncode == 0, result.stdout
    assert (
        "Remove uv too, which the install downloaded, and the Python uv got for Media Tagger? [Y/n]"
    ) in result.stdout
    assert "Removed Media Tagger. Settings and tags are kept.\n" in result.stdout
    assert _uv_ran(log) == ["UV_NO_CACHE=1 python dir"]
    for path in (installed.bin / "uv", installed.bin / "uvx", _uv_receipt(), pythons / UV_PYTHON):
        assert path.exists(), path
    assert not installed.downloaded_uv.exists(), "a uv kept is the user's now"
    assert not installed.venv.exists()


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
def test_uninstall_takes_away_uv_alone_when_the_venv_runs_on_another_python(
    isolated_home: Path, tmp_path: Path
) -> None:
    installed = _UserInstall(isolated_home)
    log = tmp_path / "uv.log"
    pythons = _downloaded_uv(installed, log, on_its_python=False)
    result = _on_terminal("--uninstall", answer="y\ny")
    assert result.returncode == 0, result.stdout
    assert "Remove uv too, which the install downloaded? [Y/n]" in result.stdout
    assert "Removed Media Tagger and uv. Settings and tags are kept.\n" in result.stdout
    assert _uv_ran(log) == ["UV_NO_CACHE=1 python dir"]
    assert not (installed.bin / "uv").exists() and not _uv_receipt().exists()
    assert (pythons / UV_PYTHON).is_dir()


def test_uninstall_finds_uvs_python_through_a_linked_data_folder(
    isolated_home: Path, tmp_path: Path
) -> None:
    """As when ~/.local/share is a link to another disk: uv names the folder of its Pythons
    through the link."""
    disk = tmp_path / "disk"
    disk.mkdir()
    (isolated_home / ".local").mkdir()
    (isolated_home / ".local" / "share").symlink_to(disk)
    installed = _UserInstall(isolated_home)
    pythons = _downloaded_uv(installed, tmp_path / "uv.log")
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Removed Media Tagger, uv and its Python. Settings and tags are kept.\n"
    assert not (pythons / UV_PYTHON).exists()


def test_uninstall_leaves_what_else_uv_holds(isolated_home: Path, tmp_path: Path) -> None:
    installed = _UserInstall(isolated_home)
    pythons = _downloaded_uv(installed, tmp_path / "uv.log")
    other = pythons / "cpython-3.12.8-linux-x86_64-gnu"
    other.mkdir()
    settings = _uv_receipt().with_name("uv.toml")
    settings.write_text("", encoding="utf-8")
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert not (pythons / UV_PYTHON).exists()
    assert not (pythons / "cpython-3.14-linux-x86_64-gnu").is_symlink()
    assert other.is_dir() and (pythons / ".lock").is_file()
    assert settings.is_file() and not _uv_receipt().exists()


def test_uninstall_leaves_a_uv_the_install_didnt_download(
    isolated_home: Path, tmp_path: Path
) -> None:
    installed = _UserInstall(isolated_home)
    log = tmp_path / "uv.log"
    pythons = _downloaded_uv(installed, log)
    installed.downloaded_uv.unlink()
    result = _run("--uninstall")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Removed Media Tagger. Settings and tags are kept.\n"
    assert _uv_ran(log) == []
    for path in (installed.bin / "uv", installed.bin / "uvx", _uv_receipt(), pythons / UV_PYTHON):
        assert path.exists(), path


def test_when_uv_cant_remove_its_python_the_uninstall_says_why_and_can_run_again(
    isolated_home: Path, tmp_path: Path, temp_folder: Path
) -> None:
    installed = _UserInstall(isolated_home)
    uv_log = tmp_path / "uv.log"
    pythons = _downloaded_uv(installed, uv_log)
    (installed.bin / "uv").write_text(
        "#!/bin/sh\n"
        f'[ "$1 $2" = "python dir" ] && echo {shlex.quote(str(pythons))} && exit 0\n'
        "echo 'error: Python 3.14.11 is in use' >&2\n"
        "exit 2\n",
        encoding="utf-8",
    )
    result = _run("--uninstall")
    assert result.returncode == 1
    [log] = _logs(temp_folder)
    python = (pythons / UV_PYTHON).resolve()
    assert result.stderr == (
        f"install.sh: couldn't remove the Python in {python}: error: Python 3.14.11 is in use\n"
        f"Log of this install, for what went wrong: {log}\n"
    )
    assert (installed.bin / "uv").is_file() and installed.downloaded_uv.is_file()
    _uv_stand_in(installed.bin / "uv", uv_log)
    again = _run("--uninstall")
    assert again.returncode == 0, again.stderr
    assert again.stdout == "Removed Media Tagger, uv and its Python. Settings and tags are kept.\n"
    assert not python.exists() and not installed.venv.exists()


def test_the_terminal_gets_a_line_a_step_and_the_log_everything(
    github: FakeGitHub, tmp_path: Path, isolated_home: Path, temp_folder: Path
) -> None:
    tools = _tools(tmp_path / "bin", "curl")
    _astral(tools, tmp_path / "uv.log")
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(piped=True, PATH=str(tools), MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    [log] = _logs(temp_folder)
    app_dir = update.install_source().parent
    bin_dir = isolated_home / ".local" / "bin"
    shown = result.stdout.splitlines()
    assert shown == [
        f"This installs the newest Media Tagger for {pwd.getpwuid(os.getuid()).pw_name}, "
        "without sudo:",
        f"  the app and a Python environment for it, in {_shown(app_dir)}",
        f"  uv, from astral.sh, for the Python it runs on, in {_shown(bin_dir)}",
        f"  the media-tagger command, in {_shown(bin_dir)}",
        "  an entry in the app menu, with its icon",
        f"It comes from {github.web}, and updates itself from the releases there.",
        "==> Downloading Media Tagger 0.1.0",
        "==> Making a Python environment with uv",
        "==> Installing Media Tagger 0.1.0 and Qt, which can take a few minutes",
        "",
        "Media Tagger 0.1.0 is installed.",
        "Start it from the app menu, or with: media-tagger",
        f"({_shown(bin_dir)} isn't on your PATH yet: log in again, or run "
        f"{_shown(bin_dir / 'media-tagger')})",
        "To update: Help > Update Media Tagger…, or media-tagger --update",
        f"To remove: {_shown(update.install_source() / 'scripts' / 'install.sh')} --uninstall",
        f"Log of this install: {log}",
    ]
    assert result.stderr == "==> Downloading uv from astral.sh\n"
    assert stat.S_IMODE(log.stat().st_mode) == 0o600, "the log is the user's alone"
    written = log.read_text()
    assert written.startswith("Media Tagger install, ")
    for said in (
        "uv's installer, standing in",
        "uv, standing in",
        "pip, standing in",
        f"{github.web}/archive/refs/tags/v0.1.0.zip",
        f"Made {app_dir / 'venv'}, on Python {platform.python_version()}",
        f"$ rm -rf {app_dir / 'venv'}\n",
        f"$ ln -sfn {app_dir / 'venv' / 'bin' / 'media-tagger'} {bin_dir / 'media-tagger'}\n",
    ):
        assert said in written, said
        assert said not in result.stdout + result.stderr, said
    timed = re.compile(r"\d\d:\d\d:\d\d ")
    assert timed.match(written.splitlines()[-1]), "the script's own lines say when"
    noted = {timed.sub("", line, count=1) for line in written.splitlines()}
    terminal = [*shown, *result.stderr.splitlines()]
    assert set(terminal) <= noted, "the log has what the terminal showed"
    assert [path.name for path in temp_folder.iterdir()] == [log.name], "the work folder goes"


def test_an_install_stopped_halfway_names_its_log(
    github: FakeGitHub, tmp_path: Path, temp_folder: Path
) -> None:
    tools = _tools(tmp_path / "bin")
    started = tmp_path / "uv-started"
    (tools / "uv").write_text(f"#!/bin/sh\ntouch {started}\nexec sleep 30\n", encoding="utf-8")
    (tools / "uv").chmod(0o755)
    github.release("0.1.0", _app_files("0.1.0"))
    environment = {**os.environ, "PATH": str(tools), "MEDIA_TAGGER_REPO": github.repo}
    script = subprocess.Popen(
        ["sh", str(SCRIPT)],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 30
        while not started.exists():
            assert time.monotonic() < deadline, "uv never started"
            time.sleep(0.05)
        os.killpg(script.pid, signal.SIGTERM)
        _, said = script.communicate(timeout=30)
    finally:
        if script.poll() is None:
            os.killpg(script.pid, signal.SIGKILL)
            script.wait()
    assert script.returncode == 143
    [log] = _logs(temp_folder)
    assert said.endswith(f"Log of this install, for what went wrong: {log}\n")
    assert [path.name for path in temp_folder.iterdir()] == [log.name], "the work folder goes"


NOTHING_TO_CHANGE = (
    "Media Tagger 0.1.0 is installed already, and all in order: nothing to change.\n"
)
PIP_CHECK_FAILED = "pyside6-addons 6.12.0 requires shiboken6, which is not installed.\n"


@pytest.fixture
def installed(github: FakeGitHub, isolated_home: Path, temp_folder: Path) -> _Places:
    """Media Tagger 0.1.0, the newest release, as the script installs it, without its log."""
    _venv_with_pip_stand_in()
    github.release("0.1.0", _app_files("0.1.0"))
    result = _run(piped=True, MEDIA_TAGGER_REPO=github.repo)
    assert result.returncode == 0, result.stderr
    for log in _logs(temp_folder):
        log.unlink()
    return _Places(isolated_home)


def _archives(github: FakeGitHub) -> list[str]:
    """The archives of releases the script downloaded."""
    return [seen.path for seen in github.requests if seen.path.startswith("/codeload/")]


def _pip_installs(venv: Path) -> list[str]:
    return json.loads((venv / "pip-installs.json").read_text(encoding="utf-8"))


def _uv_at_hand(tmp_path: Path) -> tuple[Path, Path]:
    """This system's commands and a uv stand-in, for runs that make the venv again; returns the
    folder of commands and the file of uv's notes."""
    tools = _tools(tmp_path / "bin")
    notes = tmp_path / "uv.log"
    _uv_stand_in(tools / "uv", notes)
    return tools, notes


def _site(places: _Places) -> Path:
    return venv_stand_in.site_packages(places.venv)


def _updater(places: _Places, code: str) -> None:
    """Put ``code`` in place of the installed release's updater, which the script asks about
    its packages and libraries."""
    package = _site(places) / "media_tagger"
    shutil.rmtree(package / "__pycache__", ignore_errors=True)
    (package / "update.py").write_text(code, encoding="utf-8")


def _metadata(places: _Places, folder: str, name: str, version: str) -> None:
    """Have the venv's dist-info ``folder`` say that ``name`` is ``version``."""
    (_site(places) / folder / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n", encoding="utf-8"
    )


@pytest.mark.parametrize("args", [[], ["--yes"]], ids=["no terminal", "--yes"])
def test_run_again_over_the_release_installed_it_changes_nothing(
    args: list[str], installed: _Places, github: FakeGitHub, temp_folder: Path
) -> None:
    downloaded = _archives(github)
    result = _run(*args, piped=True)
    assert result.returncode == 0, result.stderr
    assert (result.stdout, result.stderr) == (NOTHING_TO_CHANGE, "")
    assert _archives(github) == downloaded
    assert _pip_installs(installed.venv) == ["# 0.1.0\n"]
    assert _logs(temp_folder) == [], "a run that changes nothing keeps no log"


def test_the_repository_named_without_git_is_the_one_installed_from(
    installed: _Places, github: FakeGitHub
) -> None:
    result = _run(piped=True, MEDIA_TAGGER_REPO=github.web)
    assert (result.stdout, result.stderr) == (NOTHING_TO_CHANGE, "")


def test_a_release_of_another_repository_goes_in_place_of_the_one_installed(
    installed: _Places, github: FakeGitHub, temp_folder: Path
) -> None:
    github.old_name = "tagger"
    other = github.web.removesuffix(github.web.rsplit("/", 1)[1]) + "tagger"
    result = _run(piped=True, MEDIA_TAGGER_REPO=other)
    assert result.returncode == 0, result.stderr
    assert "Media Tagger 0.1.0 is installed.\n" in result.stdout
    [log] = _logs(temp_folder)
    asked = f"Install Media Tagger 0.1.0 from {other} in its place? [Y/n] y (no terminal to ask on)"
    assert asked in log.read_text()


def test_an_update_shows_its_steps_and_how_it_ended_alone(
    installed: _Places, github: FakeGitHub, temp_folder: Path
) -> None:
    github.release("0.2.0", _app_files("0.2.0"))
    result = _run(piped=True)
    assert result.returncode == 0, result.stderr
    [log] = _logs(temp_folder)
    assert (result.stdout, result.stderr) == (
        "==> Downloading Media Tagger 0.2.0\n==> Installing Media Tagger 0.2.0\n\n"
        f"Media Tagger 0.2.0 is installed.\nLog of this install: {log}\n",
        "",
    )
    asked = "Media Tagger 0.1.0 is installed. Install Media Tagger 0.2.0 in its place? [Y/n] y"
    assert asked in log.read_text()


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
def test_a_reinstall_is_offered_and_not_taken_by_default(
    installed: _Places, github: FakeGitHub
) -> None:
    downloaded = _archives(github)
    result = _on_terminal(answer="", piped=True)
    assert result.returncode == 0, result.stdout
    assert "nothing to change.\n" in result.stdout
    assert "Reinstall it anyway? [y/N]" in result.stdout
    assert _archives(github) == downloaded


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
@pytest.mark.parametrize(
    ("setting", "styled"),
    [
        ({"TERM": "xterm", "NO_COLOR": ""}, True),
        ({"TERM": "xterm", "NO_COLOR": "1"}, False),
        ({"TERM": "dumb", "NO_COLOR": ""}, False),
    ],
    ids=["terminal", "NO_COLOR", "dumb terminal"],
)
def test_a_terminal_shows_the_steps_how_it_ended_and_errors_in_color(
    setting: dict[str, str], styled: bool, installed: _Places
) -> None:
    installed.link.unlink()
    result = _on_terminal(answer="y", piped=True, **setting)
    assert result.returncode == 0, result.stdout
    failed = _on_terminal(answer="", piped=True, MEDIA_TAGGER_VERSION="latest", **setting)
    assert failed.returncode == 1, failed.stdout
    styles = ("\x1b[1;34m", "\x1b[1;32m", "\x1b[1;31m", "\x1b[0m") if styled else ("",) * 4
    blue, green, red, plain = styles
    assert f"{blue}==>{plain} Putting the media-tagger command back\n" in result.stdout
    assert f"\n{green}Media Tagger 0.1.0 is installed.{plain}\n" in result.stdout
    assert f"{red}install.sh:{plain} MEDIA_TAGGER_VERSION=latest isn't a version" in failed.stdout
    assert ("\x1b[" in result.stdout + failed.stdout) == styled


@pytest.mark.skipif(shutil.which("script") is None, reason="script(1) gives it a terminal")
@pytest.mark.parametrize(
    "redirect", [" | cat", " 2>/dev/null"], ids=["output piped", "errors elsewhere"]
)
def test_output_that_doesnt_all_reach_the_terminal_stays_plain(
    redirect: str, installed: _Places
) -> None:
    installed.link.unlink()
    result = _on_terminal(answer="y", piped=True, redirect=redirect, TERM="xterm", NO_COLOR="")
    assert result.returncode == 0, result.stdout
    assert "==> Putting the media-tagger command back\n" in result.stdout
    assert "\x1b[" not in result.stdout


@pytest.mark.parametrize("how", ["--reinstall", "yes on the terminal"])
def test_a_reinstall_makes_the_python_environment_again(
    how: str, installed: _Places, github: FakeGitHub, tmp_path: Path
) -> None:
    if how != "--reinstall" and shutil.which("script") is None:
        pytest.skip("script(1) gives it a terminal")
    tools, uv_notes = _uv_at_hand(tmp_path)
    (installed.venv / "left-behind").touch()
    downloaded = len(_archives(github))
    if how == "--reinstall":
        result = _run("--reinstall", piped=True, PATH=str(tools))
    else:
        result = _on_terminal(answer="y", piped=True, PATH=str(tools))
        assert "Reinstall it anyway? [y/N]" in result.stdout
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Media Tagger 0.1.0 is installed.\n" in result.stdout
    assert _uv_ran(uv_notes) == [_new_venv(installed.venv)]
    assert not (installed.venv / "left-behind").exists()
    assert _pip_installs(installed.venv) == ["# 0.1.0\n"]
    assert len(_archives(github)) == downloaded + 1


def _command_elsewhere(places: _Places) -> None:
    places.link.unlink()
    places.link.symlink_to("/elsewhere/media-tagger")


def _entry_of_another(places: _Places) -> None:
    places.entry.write_text(
        "[Desktop Entry]\nExec=/checkout/bin/media-tagger %F\n", encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("damage", "lacking", "done"),
    [
        (
            lambda places: places.link.unlink(),
            "the media-tagger command is missing from {bin}",
            "==> Putting the media-tagger command back",
        ),
        (
            _command_elsewhere,
            "the media-tagger command in {bin} leads to /elsewhere/media-tagger",
            "==> Putting the media-tagger command back",
        ),
        (
            lambda places: places.entry.unlink(),
            "its entry in the app menu is missing",
            "==> Putting Media Tagger back in the app menu",
        ),
        (
            _entry_of_another,
            "the entry in the app menu starts another Media Tagger",
            "==> Putting Media Tagger back in the app menu",
        ),
        (
            lambda places: places.icon.unlink(),
            "its icon in the app menu is missing",
            "==> Putting Media Tagger back in the app menu",
        ),
        (
            lambda places: (places.link.unlink(), places.icon.unlink()),
            "the media-tagger command is missing from {bin}\n  its icon in the app menu is missing",
            "==> Putting the media-tagger command back\n"
            "==> Putting Media Tagger back in the app menu",
        ),
    ],
    ids=["no command", "command elsewhere", "no entry", "entry of another", "no icon", "both"],
)
def test_what_the_install_lacks_is_put_back_alone(
    damage: Callable[[_Places], object],
    lacking: str,
    done: str,
    installed: _Places,
    github: FakeGitHub,
    temp_folder: Path,
) -> None:
    damage(installed)
    downloaded = _archives(github)
    result = _run(piped=True)
    assert result.returncode == 0, result.stderr
    [log] = _logs(temp_folder)
    assert result.stdout == (
        f"Media Tagger 0.1.0 is installed, but:\n  {lacking.format(bin=_shown(installed.bin))}\n"
        f"{done}\n\nMedia Tagger 0.1.0 is installed.\nLog of this install: {log}\n"
    ), "how to start, update and remove it follow a first install alone"
    assert installed.link.readlink() == installed.program
    assert f"Exec={installed.program} %F\n" in installed.entry.read_text(encoding="utf-8")
    assert installed.icon.is_file()
    assert _archives(github) == downloaded
    assert _pip_installs(installed.venv) == ["# 0.1.0\n"]
    assert "Repair it? [Y/n] y (no terminal to ask on)\n" in log.read_text()


@pytest.mark.parametrize(
    ("damage", "lacking"),
    [
        (
            lambda places: shutil.rmtree(places.source),
            "its copy of the release, which --uninstall runs, is missing from {source}",
        ),
        (
            lambda places: places.program.unlink(),
            "the media-tagger program is missing from its Python environment",
        ),
    ],
    ids=["release copy", "program"],
)
def test_a_part_of_the_release_missing_installs_it_again_in_its_python_environment(
    damage: Callable[[_Places], object],
    lacking: str,
    installed: _Places,
    github: FakeGitHub,
    tmp_path: Path,
) -> None:
    tools, uv_notes = _uv_at_hand(tmp_path)
    damage(installed)
    result = _run(piped=True, PATH=str(tools))
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(
        "Media Tagger 0.1.0 is installed, but:\n"
        f"  {lacking.format(source=_shown(installed.source))}\n"
        "==> Downloading Media Tagger 0.1.0\n==> Installing Media Tagger 0.1.0\n\n"
    ), "a Python environment with Qt in it takes no download of Qt"
    assert _uv_ran(uv_notes) == [], "its Python environment stays"
    assert _pip_installs(installed.venv) == ["# 0.1.0\n", "# 0.1.0\n"]
    assert os.access(installed.source / "scripts" / "install.sh", os.X_OK)
    assert os.access(installed.program, os.X_OK)


def _python_3_15(places: _Places) -> None:
    (places.venv / "bin" / "python").unlink()
    _python_saying((3, 15), places.venv / "bin" / "python")


@pytest.mark.parametrize(
    ("damage", "lacking"),
    [
        (
            lambda places: (places.venv / venv_stand_in.CHECK_FAILS).write_text(PIP_CHECK_FAILED),
            f"pip check says {PIP_CHECK_FAILED.strip()}",
        ),
        (
            lambda places: _metadata(
                places, f"PySide6-{venv_stand_in.QT_VERSION}.dist-info", "PySide6", "6.12.0"
            ),
            "its Qt is 6.12.0, and the user install keeps below 6.12",
        ),
        (
            lambda places: _metadata(
                places, "media_tagger-0.1.0.dist-info", "media-tagger", "0.0.9"
            ),
            "the package installed is Media Tagger 0.0.9",
        ),
        (
            lambda places: shutil.rmtree(_site(places) / "media_tagger"),
            "Media Tagger's own package is missing or broken",
        ),
        (
            lambda places: shutil.rmtree(_site(places) / "pip"),
            "its Python environment has no pip that works",
        ),
        (_python_3_15, "its Python environment runs a Python other than 3.11 to 3.14"),
    ],
    ids=["pip check", "Qt 6.12", "another version", "no package", "no pip", "Python 3.15"],
)
def test_packages_out_of_order_get_a_new_python_environment(
    damage: Callable[[_Places], object],
    lacking: str,
    installed: _Places,
    github: FakeGitHub,
    tmp_path: Path,
) -> None:
    tools, uv_notes = _uv_at_hand(tmp_path)
    damage(installed)
    result = _run(piped=True, PATH=str(tools))
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(
        f"Media Tagger 0.1.0 is installed, but:\n  {lacking}\n"
        "==> Downloading Media Tagger 0.1.0\n==> Making a Python environment with uv\n"
        "==> Installing Media Tagger 0.1.0 and Qt, which can take a few minutes\n\n"
    )
    assert _uv_ran(uv_notes) == [_new_venv(installed.venv)]
    assert _pip_installs(installed.venv) == ["# 0.1.0\n"]
    record = update.read_record(installed.venv)
    assert record is not None and record.version == "0.1.0"


def test_a_new_release_gets_a_new_python_environment_when_its_packages_are_out_of_order(
    installed: _Places, github: FakeGitHub, tmp_path: Path, temp_folder: Path
) -> None:
    """As a release before the Qt pin can leave them: the new release's own check finds it."""
    tools, uv_notes = _uv_at_hand(tmp_path)
    (installed.venv / venv_stand_in.CHECK_FAILS).write_text(PIP_CHECK_FAILED, encoding="utf-8")
    second = github.release("0.2.0", _app_files("0.2.0"))
    downloaded = len(_archives(github))
    result = _run(piped=True, PATH=str(tools))
    assert result.returncode == 0, result.stderr
    assert (
        "==> Installing Media Tagger 0.2.0\n"
        "The Python environment has packages out of order, so it is made again.\n"
        "==> Making a Python environment with uv\n"
        "==> Installing Media Tagger 0.2.0 and Qt, which can take a few minutes\n"
    ) in result.stdout
    assert PIP_CHECK_FAILED not in result.stdout, "what is out of order is for the log"
    [log] = _logs(temp_folder)
    assert f"Its packages are out of order: pip check says {PIP_CHECK_FAILED}" in log.read_text()
    assert _uv_ran(uv_notes) == [_new_venv(installed.venv)]
    assert _pip_installs(installed.venv) == ["# 0.2.0\n"]
    assert update.read_record(installed.venv) == _installed("0.2.0", second, github)
    assert len(_archives(github)) == downloaded + 1, "the release is downloaded once"


@pytest.mark.parametrize(
    ("check", "fix", "shown"),
    [
        (
            "its Qt lacks libxcb-cursor0",
            "Added libxcb-cursor0 to its Qt.",
            "Media Tagger 0.1.0 is installed, but:\n  its Qt lacks libxcb-cursor0\n"
            "Added libxcb-cursor0 to its Qt.\n\nMedia Tagger 0.1.0 is installed.\n",
        ),
        (
            "",
            "It needs libxkbcommon-x11.so.0.",
            f"{NOTHING_TO_CHANGE}It needs libxkbcommon-x11.so.0.\n",
        ),
    ],
    ids=["libxcb-cursor", "libraries missing"],
)
def test_the_releases_own_updater_sees_to_its_libraries(
    check: str, fix: str, shown: str, installed: _Places, github: FakeGitHub
) -> None:
    _updater(
        installed,
        "import sys\n"
        'if sys.argv[1:] == ["libraries", "--check"]:\n'
        f"    print({check!r})\n"
        'elif sys.argv[1:] == ["libraries"]:\n'
        f"    print({fix!r})\n",
    )
    downloaded = _archives(github)
    result = _run(piped=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(shown)
    assert _archives(github) == downloaded


OLD_UPDATER = (
    "import argparse\n"
    'parser = argparse.ArgumentParser(prog="python -m media_tagger.update")\n'
    'parser.add_argument("command", choices=["install-archive", "install"])\n'
    "parser.parse_known_args()\n"
)


def test_a_release_from_before_its_checks_is_looked_over_as_far_as_the_script_can(
    installed: _Places, temp_folder: Path
) -> None:
    _updater(installed, OLD_UPDATER)
    installed.link.unlink()
    result = _run(piped=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(
        "Media Tagger 0.1.0 is installed, but:\n"
        f"  the media-tagger command is missing from {_shown(installed.bin)}\n"
        "==> Putting the media-tagger command back\n\n"
    )
    assert result.stderr == ""
    [log] = _logs(temp_folder)
    assert "invalid choice: 'check-packages'" in log.read_text()
    assert _run(piped=True).stdout == NOTHING_TO_CHANGE


def test_a_local_build_gives_way_to_the_release_of_its_version(
    clone: Path, github: FakeGitHub
) -> None:
    venv = _venv_with_pip_stand_in()
    _git(clone, "remote", "set-url", "origin", github.repo)
    assert _run("--local=HEAD", script=clone / "scripts" / "install.sh").returncode == 0
    release = github.release("0.3.0", _app_files("0.3.0"))
    result = _run(piped=True)
    assert result.returncode == 0, result.stderr
    assert "Media Tagger 0.3.0 is installed.\n" in result.stdout
    assert update.read_record(venv) == _installed("0.3.0", release, github)
