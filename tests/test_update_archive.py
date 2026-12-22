"""Updating the user install, a release, against a stand-in for GitHub on localhost.

The stand-in serves GitHub's API the way GitHub Enterprise does, under /api/v3, so the updater
talks to it as it would to github.com and nothing here needs the network. pip is stood in for,
except where its own handling is what the test is about.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from importlib import metadata
from pathlib import Path

import pytest
from fake_github import API, NAME, OWNER, FakeGitHub

from media_tagger import APP_ID, __version__, app, update
from media_tagger.update import Installation, Method, Status, UpdateError

ROOT = Path(__file__).resolve().parents[1]


def _release(version: str) -> dict[str, str]:
    """The files of a release: enough of Media Tagger for the install to tell its version."""
    return {
        "pyproject.toml": "[project]\n",
        "scripts/install.sh": "#!/bin/sh\n",
        "src/media_tagger/__init__.py": f'__version__ = "{version}"\n',
    }


FIRST = _release("0.1.0")
SECOND = _release("0.2.0")


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    server = FakeGitHub()
    yield server
    server.close()


@pytest.fixture
def installed(
    github: FakeGitHub, tmp_path: Path, venv: Path, pip: list[dict[str, str]]
) -> Installation:
    """The user install, of the first release."""
    first = github.release("0.1.0", FIRST)
    update.install_archive(github.save_archive(first, tmp_path / "first.zip"), github.repo)
    installation = update.read_record(venv)
    assert installation is not None
    return installation


@pytest.fixture
def in_site_packages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app running from the venv that pip installed it into, not from this checkout."""
    monkeypatch.setattr(update, "PACKAGE_DIR", tmp_path / "venv" / "site-packages" / APP_ID)


def _files(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): path.read_text()
        for path in folder.rglob("*")
        if path.is_file()
    }


@pytest.mark.usefixtures("in_site_packages")
def test_the_install_keeps_the_releases_files_and_records_where_updates_come_from(
    github: FakeGitHub, tmp_path: Path, venv: Path, pip: list[dict[str, str]]
) -> None:
    first = github.release("0.1.0", FIRST)
    archive = github.save_archive(first, tmp_path / "first.zip")
    assert update.install_archive(archive, github.repo) == "0.1.0"
    assert pip == [FIRST]
    source = update.install_source()
    assert _files(source) == FIRST
    assert (source / "scripts/install.sh").stat().st_mode & stat.S_IXUSR
    assert not (source / "pyproject.toml").stat().st_mode & stat.S_IXUSR
    assert update.detect() == Installation(
        Method.USER_INSTALL, installed=first, repo=github.repo, version="0.1.0"
    )


@pytest.mark.usefixtures("in_site_packages")
def test_the_user_install_is_known_by_its_record(
    venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert update.detect() == Installation(Method.OTHER)
    repo = "https://github.com/someone/media-tagger.git"
    recorded = Installation(Method.USER_INSTALL, installed="abc1234", repo=repo, version="0.1.0")
    update.write_record(venv, recorded)
    assert update.detect() == recorded
    (venv / update.RECORD_NAME).write_text("{not json", encoding="utf-8")
    assert update.detect() == Installation(Method.USER_INSTALL)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert update.detect() == Installation(Method.PACKAGE)


@pytest.mark.usefixtures("in_site_packages")
@pytest.mark.parametrize(
    "record",
    [
        {"clone": "/home/someone/.local/share/media-tagger/source", "commit": "a" * 40},
        {"repo": "https://github.com/someone/media-tagger.git", "commit": "a", "version": "1"},
        {"repo": "https://github.com/someone/media-tagger.git", "commit": "a", "version": "٠.١.٠"},
    ],
    ids=["clone gone", "not a version", "not ASCII digits"],
)
def test_a_record_that_doesnt_say_enough_sends_the_user_to_the_install_script(
    venv: Path, record: dict[str, str]
) -> None:
    (venv / update.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    installation = update.detect()
    assert installation == Installation(Method.USER_INSTALL)
    repair = r"doesn't say which release .*\. Run scripts/install\.sh again to repair"
    with pytest.raises(UpdateError, match=repair):
        update.check(installation)


@pytest.mark.usefixtures("in_site_packages")
def test_a_record_whose_local_mark_is_no_yes_or_no_reads_as_unrecorded(venv: Path) -> None:
    repo = "https://github.com/someone/media-tagger.git"
    record = {"repo": repo, "version": "0.1.0", "commit": "a" * 40, "local": False}
    (venv / update.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    assert update.detect() == Installation(
        Method.USER_INSTALL, installed="a" * 40, repo=repo, version="0.1.0"
    )
    (venv / update.RECORD_NAME).write_text(json.dumps({**record, "local": "yes"}))
    assert update.detect() == Installation(Method.USER_INSTALL)


def test_credentials_in_the_recorded_repository_stay_out_of_its_addresses(
    github: FakeGitHub, installed: Installation
) -> None:
    github.release("0.2.0", SECOND)
    with_token = replace(installed, repo=github.repo.replace("http://", "http://me:ghp_secret@"))
    status = update.check(with_token)
    assert (status.target, status.available) == ("0.2.0", True)


def _clone(path: Path, origin: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """Make ``path`` a clone of the first release that came from ``origin``; returns HEAD."""
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Tester")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "tester@example.com")
    for name, content in FIRST.items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(content, encoding="utf-8")
    for args in (["init", "--quiet"], ["add", "--all"], ["commit", "--quiet", "-m", "0.1.0"]):
        subprocess.run(["git", "-C", str(path), *args], check=True)
    subprocess.run(["git", "-C", str(path), "remote", "add", "origin", origin], check=True)
    head = ["git", "-C", str(path), "rev-parse", "HEAD"]
    return subprocess.run(head, capture_output=True, text=True, check=True).stdout.strip()


@pytest.mark.usefixtures("in_site_packages")
def test_an_install_from_before_releases_reads_as_the_version_running_it(
    github: FakeGitHub, tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its updater installed the newest main, then restarted into this version."""
    github.release(__version__, _release(__version__))
    record = {"repo": github.repo, "commit": "a" * 40}
    (venv / update.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    from_archive = update.detect()
    assert from_archive == Installation(
        Method.USER_INSTALL, installed="a" * 40, repo=github.repo, version=__version__
    )
    assert update.summary(update.check(from_archive)) == "Media Tagger is up to date."


@pytest.mark.usefixtures("in_site_packages")
@pytest.mark.parametrize(
    "origin",
    [
        "git@github.com:someone/media-tagger.git",
        "ssh://git@github.com/someone/media-tagger.git",
        "https://me:ghp_secret@github.com/someone/media-tagger.git",
    ],
    ids=["scp", "ssh", "credentials"],
)
def test_a_clone_install_from_before_releases_takes_the_clones_origin(
    tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    clone = tmp_path / "source"
    _clone(clone, origin, monkeypatch)
    record = {"clone": str(clone), "commit": "b" * 40}
    (venv / update.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
    repo = "https://github.com/someone/media-tagger.git"
    assert update.detect() == Installation(
        Method.USER_INSTALL, installed="b" * 40, repo=repo, version=__version__
    )


def test_an_install_script_from_before_releases_hands_its_clone_over(
    venv: Path,
    pip: list[dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """It moves its clone to the newest main, then hands over ``install CLONE``."""
    source = update.install_source()
    head = _clone(source, "https://me:ghp_secret@github.com/someone/media-tagger.git", monkeypatch)
    assert update.main(["install", str(source)]) == 0
    assert capsys.readouterr().out == "Installed Media Tagger 0.1.0\n"
    repo = "https://github.com/someone/media-tagger.git"
    assert update.read_record(venv) == Installation(
        Method.USER_INSTALL, installed=head, repo=repo, version="0.1.0"
    )
    assert pip == [FIRST] and _files(source) == FIRST


def test_a_clone_from_an_address_downloads_cant_use_isnt_installed(
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clone = tmp_path / "clone"
    _clone(clone, "git@github-work:someone/media-tagger.git", monkeypatch)
    assert update.main(["install", str(clone)]) == 1
    assert "came from git@github-work:someone/media-tagger.git, which isn't a web address" in (
        capsys.readouterr().err
    )
    assert pip == [] and update.read_record(venv) is None


def _without_comment(archive: Path) -> None:
    with zipfile.ZipFile(archive, "a") as files:
        files.comment = b""


def _with_two_folders(archive: Path) -> None:
    with zipfile.ZipFile(archive, "a") as files:
        files.writestr("elsewhere/file.txt", "stray\n")


def _not_a_zip(archive: Path) -> None:
    archive.write_text("<html>Not Found</html>\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("spoil", "reason"),
    [
        (_without_comment, "doesn't say which commit it holds"),
        (_with_two_folders, "should hold one folder"),
        (_not_a_zip, "Couldn't unpack first.zip"),
    ],
)
def test_an_archive_unlike_githubs_is_refused_before_anything_changes(
    spoil: object,
    reason: str,
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
) -> None:
    archive = github.save_archive(github.publish("first", FIRST), tmp_path / "first.zip")
    assert callable(spoil)
    spoil(archive)
    with pytest.raises(UpdateError, match=reason):
        update.install_archive(archive, github.repo)
    assert pip == []
    assert update.read_record(venv) is None
    assert not update.install_source().exists()


def test_an_archive_that_doesnt_say_its_version_is_refused(
    github: FakeGitHub, tmp_path: Path, venv: Path, pip: list[dict[str, str]]
) -> None:
    files = {**FIRST, "src/media_tagger/__init__.py": '__version__ = "main"\n'}
    archive = github.save_archive(github.publish("unversioned", files), tmp_path / "main.zip")
    with pytest.raises(UpdateError, match=r"main\.zip doesn't say which version"):
        update.install_archive(archive, github.repo)
    assert pip == []
    assert update.read_record(venv) is None


def test_a_failed_pip_install_keeps_what_was_installed(
    github: FakeGitHub,
    installed: Installation,
    tmp_path: Path,
    venv: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(source: Path, *, quiet: bool, log: Path | None = None) -> None:
        raise UpdateError("pip refused")

    monkeypatch.setattr(update, "_pip_install", refuse)
    second = github.release("0.2.0", SECOND)
    with pytest.raises(UpdateError, match="pip refused"):
        update.install_archive(github.save_archive(second, tmp_path / "second.zip"), github.repo)
    assert update.read_record(venv) == installed
    assert _files(update.install_source()) == FIRST


def test_the_install_wants_a_venv(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pip: list[dict[str, str]]
) -> None:
    archive = github.save_archive(github.publish("first", FIRST), tmp_path / "first.zip")
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    with pytest.raises(UpdateError, match="isn't in a venv"):
        update.install_archive(archive, github.repo)
    assert pip == []
    assert not update.install_source().exists()


def _fake_python(path: Path, script: str) -> Path:
    path.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_pip_runs_in_this_python_without_pythonpath(
    github: FakeGitHub, tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = github.save_archive(github.publish("first", FIRST), tmp_path / "first.zip")
    log = tmp_path / "pip.log"
    python = _fake_python(
        tmp_path / "python", f'printf "%s\\n" "$*" "${{PYTHONPATH-unset}}" > {log}'
    )
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setenv("PYTHONPATH", "/somewhere/src")
    update.install_archive(archive, github.repo, quiet=True)
    arguments, pythonpath = log.read_text(encoding="utf-8").splitlines()
    assert arguments.startswith("-m pip install ") and arguments.endswith("/build")
    assert pythonpath == "unset"


def test_the_user_install_stays_below_qt_6_12(
    github: FakeGitHub, tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Qt 6.12 needs libva, which Ubuntu 22.04 and 24.04 desktops don't ship."""
    archive = github.save_archive(github.publish("first", FIRST), tmp_path / "first.zip")
    log = tmp_path / "pip.log"
    python = _fake_python(tmp_path / "python", f'printf "%s\\n" "$@" > {log}')
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.delenv("PIP_CACHE_DIR", raising=False)
    update.install_archive(archive, github.repo, quiet=True)
    *options, folder = log.read_text(encoding="utf-8").splitlines()
    assert options == [
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "--no-cache-dir",
        "PySide6<6.12",
    ]
    assert folder.endswith("/build")


@pytest.mark.parametrize(
    "cache", [None, "", "/somewhere/pip-cache"], ids=["unset", "empty", "named"]
)
def test_pip_keeps_no_cache_unless_one_is_named(
    cache: str | None,
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What pip downloads, Qt's few hundred MB among it, would stay in its cache."""
    archive = github.save_archive(github.publish("first", FIRST), tmp_path / "first.zip")
    log = tmp_path / "pip.log"
    python = _fake_python(tmp_path / "python", f'printf "%s\\n" "$@" > {log}')
    monkeypatch.setattr(sys, "executable", str(python))
    if cache is None:
        monkeypatch.delenv("PIP_CACHE_DIR", raising=False)
    else:
        monkeypatch.setenv("PIP_CACHE_DIR", cache)
    update.install_archive(archive, github.repo, quiet=True)
    options = log.read_text(encoding="utf-8").splitlines()
    assert ("--no-cache-dir" in options) == (not cache)


def test_what_was_printed_comes_before_the_output_of_pip(tmp_path: Path) -> None:
    python = _fake_python(tmp_path / "python", "echo 'pip says this'")
    child = (
        "import sys\n"
        "from pathlib import Path\n"
        "from media_tagger import update\n"
        f"sys.executable = {str(python)!r}\n"
        "print('listed first')\n"
        "update._pip_install(Path('.'), quiet=False)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", child],
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert result.stdout == "listed first\npip says this\n"


def test_a_failed_pip_install_says_why_and_records_nothing(
    github: FakeGitHub, tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = github.save_archive(github.publish("first", FIRST), tmp_path / "first.zip")
    python = _fake_python(
        tmp_path / "python",
        "echo 'Collecting PySide6'\necho 'ERROR: No matching distribution found' >&2\nexit 1",
    )
    monkeypatch.setattr(sys, "executable", str(python))
    with pytest.raises(UpdateError, match="No matching distribution found") as caught:
        update.install_archive(archive, github.repo, quiet=True)
    assert "Collecting PySide6" in str(caught.value)
    assert update.read_record(venv) is None
    assert not update.install_source().exists()


def test_with_a_log_pip_says_all_there_and_nothing_on_the_terminal(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """scripts/install.sh names the log, and has written to it already."""
    archive = github.save_archive(github.release("0.1.0", FIRST), tmp_path / "first.zip")
    python = _fake_python(tmp_path / "python", 'echo "pip says this: $*"')
    monkeypatch.setattr(sys, "executable", str(python))
    log = tmp_path / "install.log"
    log.write_text("what the script wrote\n")
    monkeypatch.setenv(update.INSTALL_LOG, str(log))
    monkeypatch.delenv("PIP_CACHE_DIR", raising=False)
    assert update.main(["install-archive", str(archive), github.repo]) == 0
    assert capsys.readouterr() == ("", "")
    first, pip_said, *rest = log.read_text().splitlines()
    assert first == "what the script wrote"
    verbose = (
        "-m pip install --disable-pip-version-check --no-input --no-cache-dir --verbose "
        "PySide6<6.12 "
    )
    assert pip_said.startswith(f"pip says this: {verbose}"), pip_said
    assert rest == [f"Installed Media Tagger 0.1.0 from {github.repo}"]
    assert update.read_record(venv) is not None


def test_a_failed_pip_says_why_from_its_own_lines_in_the_log(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive = github.save_archive(github.release("0.1.0", FIRST), tmp_path / "first.zip")
    python = _fake_python(
        tmp_path / "python",
        "echo 'Collecting PySide6'\necho 'ERROR: No matching distribution found' >&2\nexit 1",
    )
    monkeypatch.setattr(sys, "executable", str(python))
    log = tmp_path / "install.log"
    log.write_text("ERROR: what the script wrote\n")
    monkeypatch.setenv(update.INSTALL_LOG, str(log))
    assert update.main(["install-archive", str(archive), github.repo]) == 1
    error = (
        "media-tagger: pip couldn't install Media Tagger: Collecting PySide6\n"
        "ERROR: No matching distribution found\n"
    )
    assert capsys.readouterr() == ("", error)
    assert log.read_text() == (
        "ERROR: what the script wrote\nCollecting PySide6\nERROR: No matching distribution found\n"
        + error
    )
    assert update.read_record(venv) is None


def test_a_log_that_cant_be_written_says_so(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive = github.save_archive(github.release("0.1.0", FIRST), tmp_path / "first.zip")
    monkeypatch.setattr(sys, "executable", str(_fake_python(tmp_path / "python", "exit 0")))
    log = tmp_path / "gone" / "install.log"
    monkeypatch.setenv(update.INSTALL_LOG, str(log))
    assert update.main(["install-archive", str(archive), github.repo]) == 1
    said = capsys.readouterr().err
    assert f"media-tagger: Couldn't write pip's output to {log}: " in said
    assert f"media-tagger: couldn't add to {log}: " in said
    assert update.read_record(venv) is None


def test_with_a_log_the_terminal_gets_what_the_user_must_see(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _qt_from_pip(venv)
    tools = tmp_path / "tools"
    tools.mkdir()
    _ldd(tools, {"libqwayland.so": ["libEGL.so.1"]})
    monkeypatch.setenv("PATH", str(tools))
    log = tmp_path / "install.log"
    monkeypatch.setenv(update.INSTALL_LOG, str(log))
    archive = github.save_archive(github.release("0.1.0", FIRST), tmp_path / "first.zip")
    assert update.main(["install-archive", str(archive), github.repo]) == 0
    report = [
        "Media Tagger needs system libraries that aren't installed:",
        "  in Wayland sessions: libEGL.so.1",
        "Install them with your package manager.",
    ]
    assert capsys.readouterr().out.splitlines() == report
    assert log.read_text().splitlines() == [
        f"Installed Media Tagger 0.1.0 from {github.repo}",
        *report,
    ]


def test_check_offers_the_newest_release_by_its_numbers(
    github: FakeGitHub, installed: Installation
) -> None:
    github.release("0.10.0", _release("0.10.0"))
    status = update.check(replace(installed, version="0.9.0"))
    assert (status.current, status.target) == ("0.9.0", "0.10.0")
    assert status.available and status.blocker == ""


def test_an_install_of_the_newest_release_costs_github_one_question(
    github: FakeGitHub, installed: Installation
) -> None:
    github.requests.clear()
    status = update.check(installed)
    assert (status.target, status.available) == ("0.1.0", False)
    assert [(seen.path, seen.accept) for seen in github.requests] == [
        (f"{API}/releases/latest", "application/vnd.github+json")
    ]


def test_a_newest_release_older_than_the_install_is_no_update(
    github: FakeGitHub, installed: Installation
) -> None:
    status = update.check(replace(installed, version="0.10.0"))
    assert (status.current, status.target, status.available) == ("0.10.0", "0.1.0", False)


def test_apply_downloads_the_newest_release_and_installs_it(
    github: FakeGitHub, installed: Installation, venv: Path, pip: list[dict[str, str]]
) -> None:
    second = github.release("0.2.0", SECOND)
    assert update.apply(update.check(installed)) == "0.2.0"
    assert pip[-1] == SECOND
    assert _files(update.install_source()) == SECOND
    assert not update.install_source().with_name("source.old").exists()
    after = update.read_record(venv)
    assert after == replace(installed, installed=second, version="0.2.0")
    assert not update.check(after).available
    paths = [seen.path for seen in github.requests]
    assert f"/{OWNER}/{NAME}/archive/refs/tags/v0.2.0.zip" in paths
    assert "/codeload/refs/tags/v0.2.0.zip" in paths


def test_a_release_whose_files_say_another_version_is_refused(
    github: FakeGitHub, installed: Installation, venv: Path, pip: list[dict[str, str]]
) -> None:
    github.release("0.2.0", _release("0.1.9"))
    with pytest.raises(UpdateError, match=r"archive of Media Tagger 0\.2\.0 holds 0\.1\.9"):
        update.apply(update.check(installed))
    assert pip == [FIRST]
    assert update.read_record(venv) == installed


def test_a_repository_without_releases_says_so(github: FakeGitHub, installed: Installation) -> None:
    github.releases.clear()
    with pytest.raises(UpdateError, match=f"GitHub has no release of {OWNER}/{NAME}"):
        update.check(installed)


def test_a_newest_release_that_isnt_a_version_is_refused(
    github: FakeGitHub, installed: Installation
) -> None:
    github.refusals[f"{API}/releases/latest"] = (200, json.dumps({"tag_name": "nightly"}).encode())
    with pytest.raises(UpdateError, match="release “nightly” isn't a version of Media Tagger"):
        update.check(installed)
    github.refusals[f"{API}/releases/latest"] = (200, b"<html>Unicorn!</html>")
    with pytest.raises(UpdateError, match="Couldn't read GitHub's description of a release"):
        update.check(installed)


def test_a_release_named_is_found_by_asking_github_about_it_alone(
    github: FakeGitHub, installed: Installation
) -> None:
    github.release("0.2.0", SECOND)
    github.release("0.3.0", _release("0.3.0"))
    github.requests.clear()
    found = update.find_release(installed, " v0.2.0 ")
    assert found == Status(installed, "0.1.0", "0.2.0", available=True)
    assert [seen.path for seen in github.requests] == [f"{API}/releases/tags/v0.2.0"]


@pytest.mark.parametrize("typed", ["0.4.0", "0.2", "latest", "", "v", "0.2.0-beta", "00.2.0"])
def test_a_name_that_isnt_exactly_a_release_finds_nothing(
    github: FakeGitHub, installed: Installation, typed: str
) -> None:
    github.release("0.2.0", SECOND)
    assert update.find_release(installed, typed) is None


def test_names_that_arent_versions_ask_github_nothing(
    github: FakeGitHub, installed: Installation
) -> None:
    github.requests.clear()
    for typed in ("0.2", "latest", "", "0.2.0.1", "۰.۲.۰", "٠.٢.٠"):
        assert update.find_release(installed, typed) is None
    assert github.requests == []


def test_a_release_named_is_installed_even_an_older_one_or_the_one_installed(
    github: FakeGitHub, installed: Installation, venv: Path, pip: list[dict[str, str]]
) -> None:
    second = github.release("0.2.0", SECOND)
    assert update.apply(update.check(installed)) == "0.2.0"
    newer = update.read_record(venv)
    assert newer == replace(installed, installed=second, version="0.2.0")
    older = update.find_release(newer, "0.1.0")
    assert older is not None
    assert update.apply(older) == "0.1.0"
    assert update.read_record(venv) == installed
    again = update.find_release(installed, "0.1.0")
    assert again == Status(installed, "0.1.0", "0.1.0", available=True)
    assert update.apply(again) == "0.1.0"
    assert pip == [FIRST, SECOND, FIRST, FIRST]


def test_github_hears_only_the_name_and_version_of_the_app(
    github: FakeGitHub, installed: Installation
) -> None:
    github.release("0.2.0", SECOND)
    update.apply(update.check(installed))
    assert {seen.agent for seen in github.requests} == {f"media-tagger/{__version__}"}


def test_github_refusing_says_why(github: FakeGitHub, installed: Installation) -> None:
    limit = {
        "message": "API rate limit exceeded for 127.0.0.1. (But here's the good news: "
        "Authenticated requests get a higher rate limit.)",
    }
    github.refusals[f"{API}/releases/latest"] = (403, json.dumps(limit).encode())
    with pytest.raises(
        UpdateError, match=r"answered 403: API rate limit exceeded for 127\.0\.0\.1$"
    ):
        update.check(installed)
    github.refusals[f"{API}/releases/latest"] = (500, b"<html>Oops</html>")
    with pytest.raises(UpdateError, match=r"answered 500: Internal Server Error$"):
        update.check(installed)


def test_an_unreachable_github_says_so(github: FakeGitHub, installed: Installation) -> None:
    github.close()
    with pytest.raises(UpdateError, match=r"Couldn't reach 127\.0\.0\.1:\d+"):
        update.check(installed)


def test_a_repository_without_a_web_address_cant_update_without_git(
    installed: Installation,
) -> None:
    with pytest.raises(UpdateError, match="isn't the web address of a GitHub repository"):
        update.check(replace(installed, repo="git@github.com:someone/media-tagger.git"))


@pytest.mark.parametrize(
    ("repo", "host"),
    [
        ("https://github.com/someone/media-tagger.git", "github.com"),
        ("https://me:ghp_secret@GitHub.com/someone/media-tagger.git", "GitHub.com"),
    ],
    ids=["plain", "credentials"],
)
def test_github_com_is_asked_on_its_api_host_and_downloaded_from_its_site(
    monkeypatch: pytest.MonkeyPatch, repo: str, host: str
) -> None:
    asked: list[str] = []

    def offline(request: urllib.request.Request, timeout: float) -> object:
        asked.append(request.full_url)
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    installation = Installation(Method.USER_INSTALL, installed="0" * 40, repo=repo, version="0.1.0")
    with pytest.raises(UpdateError, match=r"Couldn't reach api\.github\.com: offline"):
        update.check(installation)
    with pytest.raises(UpdateError, match=rf"Couldn't reach {host}: offline"):
        update.apply(Status(installation, "0.1.0", "0.2.0", available=True))
    assert asked == [
        "https://api.github.com/repos/someone/media-tagger/releases/latest",
        f"https://{host}/someone/media-tagger/archive/refs/tags/v0.2.0.zip",
    ]


def test_the_install_archive_command_reports_what_it_installed(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = github.release("0.1.0", FIRST)
    archive = github.save_archive(first, tmp_path / "first.zip")
    assert update.main(["install-archive", str(archive), github.repo]) == 0
    assert capsys.readouterr().out == f"Installed Media Tagger 0.1.0 from {github.repo}\n"
    assert update.main(["install-archive", str(tmp_path / "missing.zip"), github.repo]) == 1
    assert "Couldn't unpack missing.zip" in capsys.readouterr().err


QT_FILES = (
    "lib/libQt6Widgets.so.6",
    "lib/libQt6Multimedia.so.6",
    "plugins/multimedia/libffmpegmediaplugin.so",
    "plugins/platforms/libqxcb.so",
    "plugins/platforms/libqwayland.so",
)


def _qt(venv: Path) -> Path:
    """The folder of the Qt pip installs in ``venv``."""
    python = f"python{sys.version_info.major}.{sys.version_info.minor}"
    return venv / "lib" / python / "site-packages" / "PySide6" / "Qt"


def _qt_from_pip(venv: Path) -> None:
    """The files of PySide6's wheels whose system libraries the install looks for."""
    qt = _qt(venv)
    for name in QT_FILES:
        (qt / name).parent.mkdir(parents=True, exist_ok=True)
        (qt / name).touch()


def _ldd(folder: Path, missing: dict[str, list[str]]) -> Path:
    """An ldd in ``folder`` that finds the C library for every file, and can't find what
    ``missing`` gives for the file's name. Returns the log of the files it is asked about."""
    log = folder / "ldd.log"
    cases = "".join(
        f'*/{name}) printf "\\t%s => not found\\n" {" ".join(libraries)} ;;\n'
        for name, libraries in missing.items()
    )
    ldd = folder / "ldd"
    ldd.write_text(
        "#!/bin/sh\n"
        f'echo "$1" >> {shlex.quote(str(log))}\n'
        'printf "\\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f1c2a000000)\\n"\n'
        f'case "$1" in\n{cases}esac\n'
    )
    ldd.chmod(0o755)
    return log


def test_the_install_names_the_system_libraries_its_qt_cant_find(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    apt: bool,
) -> None:
    _qt_from_pip(venv)
    _ldd(
        Path(os.environ["PATH"]),
        {
            "libqxcb.so": ["libxcb-cursor.so.0"],
            "libqwayland.so": ["libEGL.so.1"],
            "libQt6Multimedia.so.6": ["libEGL.so.1", "libva-drm.so.2", "libva.so.2"],
            "libffmpegmediaplugin.so": ["libva.so.2", "libva-x11.so.2"],
        },
    )
    archive = github.save_archive(github.release("0.1.0", FIRST), tmp_path / "first.zip")
    assert update.main(["install-archive", str(archive), github.repo]) == 0
    packages = "libxcb-cursor0 libegl1 libva-drm2 libva2 libva-x11-2"
    assert capsys.readouterr().out.splitlines() == [
        f"Installed Media Tagger 0.1.0 from {github.repo}",
        "Media Tagger needs system libraries that aren't installed:",
        "  in X11 sessions: libxcb-cursor.so.0",
        "  in Wayland sessions: libEGL.so.1",
        "  for videos: libva-drm.so.2, libva.so.2, libva-x11.so.2",
        f"To install them: sudo apt install {packages}"
        if apt
        else "Install them with your package manager.",
    ]


def test_with_every_library_found_there_is_nothing_to_add(
    venv: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    asked = _ldd(tmp_path, {})
    assert update.missing_libraries() == ""
    assert not asked.exists()
    _qt_from_pip(venv)
    assert update.missing_libraries() == ""
    files = {Path(line).name for line in asked.read_text().splitlines()}
    assert files == {Path(name).name for name in QT_FILES}


XCB_CURSOR_ADDED = (
    "Added libxcb-cursor0 to Media Tagger's Qt, from apt without sudo: X11 sessions need it."
)
UNREACHABLE = (
    "E: Failed to fetch http://archive.ubuntu.com/ubuntu/pool/universe/libx/libxcb-cursor/"
    "libxcb-cursor0_0.1.4-1_amd64.deb  Temporary failure resolving 'archive.ubuntu.com'"
)


def _script(folder: Path, name: str, body: str) -> None:
    (folder / name).write_text(f"#!/bin/sh\n{body}")
    (folder / name).chmod(0o755)


def _debian(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Debian's tools, as stand-ins in ``folder``, which becomes PATH, that do as files there
    say: dpkg-query has libxcb-cursor0 installed with "installed"; apt-get downloads it as a
    package of "library", or can't reach the archive with "unreachable"; dpkg-deb unpacks the
    library as Debian packs it; and ldd finds libxcb-cursor.so.0 for Qt's X11 plugin in Qt's
    lib folder, which Qt looks in first, else on the system with "on-system". Returns the log
    of apt-get's runs."""
    folder.mkdir()
    for command in ("cp", "dirname", "ln", "mkdir"):
        real = shutil.which(command)
        assert real is not None, command
        (folder / command).symlink_to(real)
    (folder / "library").write_text("the library")
    log = folder / "apt.log"
    _script(folder, "dpkg-query", f"[ -e {folder}/installed ] || exit 1\nprintf 'ii '\n")
    _script(
        folder,
        "apt-get",
        f'echo "$*" >> {log}\n'
        f'[ -e {folder}/unreachable ] && {{ echo "{UNREACHABLE}" >&2; exit 100; }}\n'
        f"cp {folder}/library libxcb-cursor0_0.1.4-1_amd64.deb\n",
    )
    _script(
        folder,
        "dpkg-deb",
        '[ "$1" = --extract ] || exit 2\n'
        'lib="$3/usr/lib/x86_64-linux-gnu"\n'
        'mkdir -p "$lib" && cp "$2" "$lib/libxcb-cursor.so.0.0.0" &&\n'
        '    ln -s libxcb-cursor.so.0.0.0 "$lib/libxcb-cursor.so.0"\n',
    )
    _script(
        folder,
        "ldd",
        'printf "\\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f1c2a000000)\\n"\n'
        'case "$1" in */libqxcb.so)\n'
        '    copy="$(dirname "$1")/../../lib/libxcb-cursor.so.0"\n'
        '    if [ -e "$copy" ]; then printf "\\tlibxcb-cursor.so.0 => %s\\n" "$copy"\n'
        f"    elif [ -e {folder}/on-system ]; then\n"
        '        printf "\\tlibxcb-cursor.so.0 => /lib/x86_64-linux-gnu/libxcb-cursor.so.0\\n"\n'
        '    else printf "\\tlibxcb-cursor.so.0 => not found\\n"; fi ;;\n'
        "esac\n",
    )
    monkeypatch.setenv("PATH", str(folder))
    return log


def _ran(log: Path) -> list[str]:
    return log.read_text().splitlines() if log.exists() else []


def test_the_install_adds_xcb_cursor_to_its_qt_where_x11_needs_it(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _qt_from_pip(venv)
    apt = _debian(tmp_path / "debian", monkeypatch)
    archive = github.save_archive(github.release("0.1.0", FIRST), tmp_path / "first.zip")
    assert update.main(["install-archive", str(archive), github.repo]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"Installed Media Tagger 0.1.0 from {github.repo}",
        XCB_CURSOR_ADDED,
    ]
    assert (_qt(venv) / "lib" / "libxcb-cursor.so.0").read_text() == "the library"
    assert _ran(apt) == ["download libxcb-cursor0"]


def test_the_copy_is_renewed_until_the_system_has_the_package(
    venv: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _qt_from_pip(venv)
    debian = tmp_path / "debian"
    apt = _debian(debian, monkeypatch)
    copy = _qt(venv) / "lib" / "libxcb-cursor.so.0"
    copy.write_text("an older copy")
    assert update.add_xcb_cursor() == ""
    assert copy.read_text() == "the library"
    assert _ran(apt) == ["download libxcb-cursor0"]
    (debian / "installed").touch()
    (debian / "on-system").touch()
    assert update.add_xcb_cursor() == (
        "Removed Media Tagger's copy of libxcb-cursor0: the system has the package now."
    )
    assert not copy.exists()
    assert _ran(apt) == ["download libxcb-cursor0"], "the system's own needs no download"
    assert update.missing_libraries() == ""


def test_when_apt_cant_get_it_the_install_says_why_and_what_to_install(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _qt_from_pip(venv)
    debian = tmp_path / "debian"
    _debian(debian, monkeypatch)
    (debian / "unreachable").touch()
    archive = github.save_archive(github.release("0.1.0", FIRST), tmp_path / "first.zip")
    assert update.main(["install-archive", str(archive), github.repo]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"Installed Media Tagger 0.1.0 from {github.repo}",
        f"Couldn't get libxcb-cursor0 for Media Tagger's Qt without sudo: apt-get failed: "
        f"{UNREACHABLE}",
        "Media Tagger needs system libraries that aren't installed:",
        "  in X11 sessions: libxcb-cursor.so.0",
        "To install them: sudo apt install libxcb-cursor0",
    ]
    assert not (_qt(venv) / "lib" / "libxcb-cursor.so.0").exists()


def test_a_copy_apt_cant_renew_stays_as_it_was(
    venv: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _qt_from_pip(venv)
    debian = tmp_path / "debian"
    _debian(debian, monkeypatch)
    (debian / "unreachable").touch()
    copy = _qt(venv) / "lib" / "libxcb-cursor.so.0"
    copy.write_text("an older copy")
    assert update.add_xcb_cursor() == (
        "Couldn't update Media Tagger's copy of libxcb-cursor0, so it stays as it was: "
        f"apt-get failed: {UNREACHABLE}"
    )
    assert copy.read_text() == "an older copy"
    assert update.missing_libraries() == ""


def test_a_copy_that_cant_be_removed_says_so(
    venv: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _qt_from_pip(venv)
    debian = tmp_path / "debian"
    _debian(debian, monkeypatch)
    (debian / "installed").touch()
    copy = _qt(venv) / "lib" / "libxcb-cursor.so.0"
    copy.mkdir()
    note = update.add_xcb_cursor()
    assert note.startswith("Couldn't remove Media Tagger's copy of libxcb-cursor0: "), note
    assert copy.is_dir()


@pytest.mark.parametrize("system", ["without Qt", "without dpkg-deb", "with the library already"])
def test_nothing_is_fetched_where_qt_doesnt_need_it_or_apt_cant_get_it(
    system: str, venv: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    debian = tmp_path / "debian"
    apt = _debian(debian, monkeypatch)
    if system != "without Qt":
        _qt_from_pip(venv)
    if system == "without dpkg-deb":
        (debian / "dpkg-deb").unlink()
    if system == "with the library already":
        (debian / "on-system").touch()
    assert update.add_xcb_cursor() == ""
    assert _ran(apt) == []
    assert not (_qt(venv) / "lib" / "libxcb-cursor.so.0").exists()


XCB_CURSOR_WANTED = (
    "its Qt lacks libxcb-cursor0, which X11 sessions need; apt has it, no sudo needed"
)


def test_libraries_says_what_it_would_add_then_adds_it_and_renews_nothing(
    venv: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """install.sh asks before it changes anything; renewing a copy is for installs."""
    _qt_from_pip(venv)
    apt = _debian(tmp_path / "debian", monkeypatch)
    copy = _qt(venv) / "lib" / "libxcb-cursor.so.0"
    assert update.main(["libraries", "--check"]) == 0
    assert capsys.readouterr().out == f"{XCB_CURSOR_WANTED}\n"
    assert not copy.exists()
    assert _ran(apt) == []
    assert update.main(["libraries"]) == 0
    assert capsys.readouterr().out == f"{XCB_CURSOR_ADDED}\n"
    assert copy.read_text() == "the library"
    copy.write_text("a copy in place")
    assert update.main(["libraries", "--check"]) == 0
    assert update.main(["libraries"]) == 0
    assert capsys.readouterr().out == ""
    assert copy.read_text() == "a copy in place"
    assert _ran(apt) == ["download libxcb-cursor0"]


def test_libraries_says_a_copy_is_to_go_once_the_system_has_the_package(
    venv: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _qt_from_pip(venv)
    debian = tmp_path / "debian"
    _debian(debian, monkeypatch)
    for marker in ("installed", "on-system"):
        (debian / marker).touch()
    copy = _qt(venv) / "lib" / "libxcb-cursor.so.0"
    copy.write_text("a copy in place")
    assert update.main(["libraries", "--check"]) == 0
    assert capsys.readouterr().out == (
        "its copy of libxcb-cursor0 is to go: the system has the package now\n"
    )
    assert copy.exists()
    assert update.main(["libraries"]) == 0
    assert capsys.readouterr().out == (
        "Removed Media Tagger's copy of libxcb-cursor0: the system has the package now.\n"
    )
    assert not copy.exists()


def test_libraries_names_what_is_still_missing(
    venv: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _qt_from_pip(venv)
    debian = tmp_path / "debian"
    _debian(debian, monkeypatch)
    (debian / "unreachable").touch()
    assert update.main(["libraries"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"Couldn't get libxcb-cursor0 for Media Tagger's Qt without sudo: apt-get failed: "
        f"{UNREACHABLE}",
        "Media Tagger needs system libraries that aren't installed:",
        "  in X11 sessions: libxcb-cursor.so.0",
        "To install them: sudo apt install libxcb-cursor0",
    ]


RELEASED = {"media-tagger": "0.1.0", "PySide6": "6.11.3"}
PIP_CHECK_FAILED = (
    "pyside6-addons 6.12.1 has requirement PySide6-Essentials==6.12.1, but you have "
    "pyside6-essentials 6.11.3."
)


def _packages(monkeypatch: pytest.MonkeyPatch, installed: dict[str, str]) -> None:
    """The distributions importlib.metadata finds, by name, with their versions."""

    def version(name: str) -> str:
        if name not in installed:
            raise metadata.PackageNotFoundError(name)
        return installed[name]

    monkeypatch.setattr(update.metadata, "version", version)


def _pip_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> Path:
    """This Python stood in for by ``script``, for pip check; returns where it notes its
    arguments and its PYTHONPATH."""
    log = tmp_path / "pip-check.log"
    python = _fake_python(
        tmp_path / "python", f'printf "%s\\n" "$*" "${{PYTHONPATH-unset}}" > {log}\n{script}'
    )
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setenv("PYTHONPATH", "/somewhere/src")
    return log


@pytest.mark.parametrize(
    ("installed", "problem"),
    [
        ({"PySide6": "6.11.3"}, "Media Tagger's own package is missing"),
        ({**RELEASED, "media-tagger": "0.0.9"}, "the package installed is Media Tagger 0.0.9"),
        ({"media-tagger": "0.1.0"}, "Qt (PySide6) is missing"),
        (
            {**RELEASED, "PySide6": "6.12.0"},
            "its Qt is 6.12.0, and the user install keeps below 6.12",
        ),
        (
            {**RELEASED, "PySide6": "6.12.0rc1"},
            "its Qt is 6.12.0rc1, and the user install keeps below 6.12",
        ),
    ],
    ids=["no app", "another version", "no Qt", "Qt 6.12", "Qt 6.12 to come"],
)
def test_check_packages_says_what_keeps_them_from_the_releases(
    installed: dict[str, str],
    problem: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _packages(monkeypatch, installed)
    asked = _pip_check(tmp_path, monkeypatch, "exit 0")
    assert update.main(["check-packages", "0.1.0"]) == 1
    assert capsys.readouterr().out == f"{problem}\n"
    assert not asked.exists(), "what is plain without pip check runs none"


def test_check_packages_takes_pip_checks_word_on_what_needs_what(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _packages(monkeypatch, {**RELEASED, "PySide6": "6.9.2"})
    asked = _pip_check(tmp_path, monkeypatch, "echo 'No broken requirements found.'")
    assert update.main(["check-packages", "0.1.0"]) == 0
    assert capsys.readouterr().out == ""
    assert asked.read_text().splitlines() == ["-m pip check --disable-pip-version-check", "unset"]
    _pip_check(tmp_path, monkeypatch, f"echo '{PIP_CHECK_FAILED}'\nexit 1")
    assert update.main(["check-packages", "0.1.0"]) == 1
    assert capsys.readouterr().out == f"pip check says {PIP_CHECK_FAILED}\n"
    _pip_check(tmp_path, monkeypatch, "exit 1")
    assert update.package_problem("0.1.0") == "pip check exited 1"


@pytest.mark.parametrize("pip", ["missing", "hanging"])
def test_check_packages_says_when_pip_check_cant_run(
    pip: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _packages(monkeypatch, RELEASED)
    if pip == "missing":
        monkeypatch.setattr(sys, "executable", str(tmp_path / "no-python"))
    else:
        _pip_check(tmp_path, monkeypatch, "exec sleep 5")
        monkeypatch.setattr(update, "_PIP_CHECK_TIMEOUT_S", 0.2)
    assert update.package_problem("0.1.0").startswith("pip check couldn't run: ")


def test_a_local_build_is_recorded_so_and_the_newest_release_replaces_it(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    release = github.release("0.1.0", FIRST)
    archive = github.save_archive(github.publish("work", FIRST), tmp_path / "local.zip")
    _without_comment(archive)
    commit = "d" * 40
    assert update.install_archive(archive, github.repo, local=commit) == "0.1.0"
    local = update.read_record(venv)
    assert local == Installation(
        Method.USER_INSTALL, installed=commit, repo=github.repo, version="0.1.0", local=True
    )
    status = update.check(local)
    assert (status.target, status.available) == ("0.1.0", True)
    assert update.summary(status) == "This is a local build."
    monkeypatch.setattr(update, "detect", lambda: local)
    assert app.main(["--update"]) == 0
    assert capsys.readouterr().out == (
        "Checking for updates…\n"
        "This is a local build.\n"
        "Updated. Restart Media Tagger to use the new version.\n"
    )
    released = update.read_record(venv)
    assert released == replace(local, installed=release, local=False)
    assert update.summary(update.check(released)) == "Media Tagger is up to date."
    assert '"local"' not in (venv / update.RECORD_NAME).read_text(encoding="utf-8")


def test_the_install_archive_command_installs_a_local_build(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    archive = github.save_archive(github.publish("work", FIRST), tmp_path / "local.zip")
    _without_comment(archive)
    command = ["install-archive", str(archive), github.repo, "--local"]
    assert update.main([*command, "e" * 40]) == 0
    assert capsys.readouterr().out == "Installed a local build of Media Tagger 0.1.0\n"
    assert update.main([*command, "HEAD"]) == 1
    assert "HEAD isn't the id of a commit" in capsys.readouterr().err


def test_the_install_archive_command_refuses_files_of_another_version(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    archive = github.save_archive(github.publish("work", FIRST), tmp_path / "release.zip")
    command = ["install-archive", str(archive), github.repo, "--version"]
    assert update.main([*command, "0.2.0"]) == 1
    assert "The archive of Media Tagger 0.2.0 holds 0.1.0 instead." in capsys.readouterr().err
    assert update.read_record(venv) is None
    assert update.main([*command, "0.1.0"]) == 0
    assert capsys.readouterr().out == f"Installed Media Tagger 0.1.0 from {github.repo}\n"


def test_the_install_command_runs_from_the_downloaded_files(tmp_path: Path) -> None:
    """scripts/install.sh runs it from the release it downloaded, before the venv has it."""
    result = subprocess.run(
        [sys.executable, "-P", "-m", "media_tagger.update", "--help"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "install-archive" in result.stdout


@pytest.mark.usefixtures("in_site_packages")
def test_the_update_option_updates_the_install_without_git(
    github: FakeGitHub, installed: Installation, capsys: pytest.CaptureFixture[str]
) -> None:
    second = github.release("0.2.0", SECOND)
    assert app.main(["--update"]) == 0
    assert capsys.readouterr().out == (
        "Checking for updates…\n"
        "An update is available.\n"
        "Updated. Restart Media Tagger to use the new version.\n"
    )
    assert update.detect() == replace(installed, installed=second, version="0.2.0")
    assert app.main(["--update"]) == 0
    assert capsys.readouterr().out == "Checking for updates…\nMedia Tagger is up to date.\n"


@pytest.mark.usefixtures("in_site_packages")
def test_the_update_option_names_the_system_libraries_qt_cant_find(
    github: FakeGitHub,
    installed: Installation,
    venv: Path,
    capsys: pytest.CaptureFixture[str],
    apt: bool,
) -> None:
    _qt_from_pip(venv)
    _ldd(Path(os.environ["PATH"]), {"libqxcb.so": ["libxcb-cursor.so.0"]})
    github.release("0.2.0", SECOND)
    assert app.main(["--update"]) == 0
    assert capsys.readouterr().out.splitlines()[-3:] == [
        "Media Tagger needs system libraries that aren't installed:",
        "  in X11 sessions: libxcb-cursor.so.0",
        "To install them: sudo apt install libxcb-cursor0"
        if apt
        else "Install them with your package manager.",
    ]


@pytest.mark.usefixtures("in_site_packages")
def test_the_update_option_adds_xcb_cursor_where_x11_needs_it(
    github: FakeGitHub,
    installed: Installation,
    venv: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _qt_from_pip(venv)
    _debian(tmp_path / "debian", monkeypatch)
    github.release("0.2.0", SECOND)
    assert app.main(["--update"]) == 0
    assert capsys.readouterr().out.splitlines()[-2:] == [
        "Updated. Restart Media Tagger to use the new version.",
        XCB_CURSOR_ADDED,
    ]
