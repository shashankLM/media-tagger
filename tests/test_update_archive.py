"""Updating the user install without git, against a stand-in for GitHub on localhost.

The stand-in serves GitHub's API the way GitHub Enterprise does, under /api/v3, so the updater
talks to it as it would to github.com and nothing here needs the network. pip is stood in for.
"""

from __future__ import annotations

import json
import stat
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from fake_github import API, NAME, OWNER, FakeGitHub

from media_tagger import APP_ID, __version__, app, update
from media_tagger.update import Commit, Installation, Method, Status, UpdateError

FIRST = {"pyproject.toml": "[project]\n", "scripts/install.sh": "#!/bin/sh\n"}
SECOND = {"pyproject.toml": "[project]\nversion = 2\n"}


@pytest.fixture
def github() -> Iterator[FakeGitHub]:
    server = FakeGitHub()
    yield server
    server.close()


@pytest.fixture
def installed(
    github: FakeGitHub, tmp_path: Path, venv: Path, pip: list[dict[str, str]]
) -> Installation:
    """The user install without git, of the first commit on main."""
    first = github.publish("first", FIRST)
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
def test_the_install_keeps_the_commits_files_and_records_where_updates_come_from(
    github: FakeGitHub, tmp_path: Path, venv: Path, pip: list[dict[str, str]]
) -> None:
    first = github.publish("first", FIRST)
    archive = github.save_archive(first, tmp_path / "first.zip")
    assert update.install_archive(archive, github.repo) == first
    assert pip == [FIRST]
    source = update.install_clone()
    assert _files(source) == FIRST
    assert (source / "scripts/install.sh").stat().st_mode & stat.S_IXUSR
    assert not (source / "pyproject.toml").stat().st_mode & stat.S_IXUSR
    assert update.detect() == Installation(Method.USER_ARCHIVE, installed=first, repo=github.repo)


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
    assert not update.install_clone().exists()


def test_a_failed_pip_install_keeps_what_was_installed(
    github: FakeGitHub,
    installed: Installation,
    tmp_path: Path,
    venv: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(source: Path, *, quiet: bool) -> None:
        raise UpdateError("pip refused")

    monkeypatch.setattr(update, "_pip_install", refuse)
    second = github.publish("second", SECOND)
    with pytest.raises(UpdateError, match="pip refused"):
        update.install_archive(github.save_archive(second, tmp_path / "second.zip"), github.repo)
    assert update.read_record(venv) == installed
    assert _files(update.install_clone()) == FIRST


def test_check_lists_what_main_has_that_the_install_lacks_newest_first(
    github: FakeGitHub, installed: Installation
) -> None:
    github.publish("second", SECOND)
    third = github.publish("third", SECOND)
    status = update.check(installed)
    assert status.remote == github.web
    assert (status.current, status.latest) == (installed.installed, third)
    assert [commit.subject for commit in status.commits] == ["third", "second"]
    assert status.commits[0] == Commit(third[:7], "third")
    assert status.blocker == ""


def test_an_install_of_the_newest_main_costs_github_one_question(
    github: FakeGitHub, installed: Installation
) -> None:
    github.requests.clear()
    status = update.check(installed)
    assert status.up_to_date
    assert status.latest == installed.installed
    assert [(seen.path, seen.accept) for seen in github.requests] == [
        (f"{API}/commits/main", "application/vnd.github.sha")
    ]


def test_apply_downloads_the_newest_main_and_installs_it(
    github: FakeGitHub, installed: Installation, venv: Path, pip: list[dict[str, str]]
) -> None:
    second = github.publish("second", SECOND)
    assert update.apply(update.check(installed)) == second
    assert pip[-1] == SECOND
    assert _files(update.install_clone()) == SECOND
    assert not update.install_clone().with_name("source.old").exists()
    after = update.read_record(venv)
    assert after == replace(installed, installed=second)
    assert update.check(after).up_to_date
    paths = [seen.path for seen in github.requests]
    assert f"/{OWNER}/{NAME}/archive/{second}.zip" in paths
    assert f"/codeload/{second}.zip" in paths


def test_github_hears_only_the_name_and_version_of_the_app(
    github: FakeGitHub, installed: Installation
) -> None:
    github.publish("second", SECOND)
    update.apply(update.check(installed))
    assert {seen.agent for seen in github.requests} == {f"media-tagger/{__version__}"}


def test_a_commit_github_cant_compare_lists_the_newest_main_alone(
    github: FakeGitHub, installed: Installation
) -> None:
    second = github.publish("second", SECOND)
    dropped = replace(installed, installed="0" * 40)
    assert update.check(dropped).commits == (Commit(second[:7], "second"),)


def test_github_refusing_says_why(github: FakeGitHub, installed: Installation) -> None:
    limit = {
        "message": "API rate limit exceeded for 127.0.0.1. (But here's the good news: "
        "Authenticated requests get a higher rate limit.)",
    }
    github.refusals[f"{API}/commits/main"] = (403, json.dumps(limit).encode())
    with pytest.raises(
        UpdateError, match=r"answered 403: API rate limit exceeded for 127\.0\.0\.1$"
    ):
        update.check(installed)
    github.refusals[f"{API}/commits/main"] = (500, b"<html>Oops</html>")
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


def test_github_com_is_asked_on_its_api_host_and_downloaded_from_its_site(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []

    def offline(request: urllib.request.Request, timeout: float) -> object:
        asked.append(request.full_url)
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", offline)
    repo, commit = "https://github.com/someone/media-tagger.git", "1" * 40
    installation = Installation(Method.USER_ARCHIVE, installed="0" * 40, repo=repo)
    with pytest.raises(UpdateError, match=r"Couldn't reach api\.github\.com: offline"):
        update.check(installation)
    with pytest.raises(UpdateError, match=r"Couldn't reach github\.com: offline"):
        update.apply(Status(installation, repo, "0" * 40, commit, (Commit(commit[:7], "new"),)))
    assert asked == [
        "https://api.github.com/repos/someone/media-tagger/commits/main",
        f"https://github.com/someone/media-tagger/archive/{commit}.zip",
    ]


def test_the_install_archive_command_reports_what_it_installed(
    github: FakeGitHub,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = github.publish("first", FIRST)
    archive = github.save_archive(first, tmp_path / "first.zip")
    assert update.main(["install-archive", str(archive), github.repo]) == 0
    assert capsys.readouterr().out == f"Installed Media Tagger {first[:7]} from {github.repo}\n"
    assert update.main(["install-archive", str(tmp_path / "missing.zip"), github.repo]) == 1
    assert "Couldn't unpack missing.zip" in capsys.readouterr().err


@pytest.mark.usefixtures("in_site_packages")
def test_the_update_option_updates_the_install_without_git(
    github: FakeGitHub, installed: Installation, capsys: pytest.CaptureFixture[str]
) -> None:
    second = github.publish("second", SECOND)
    assert app.main(["--update"]) == 0
    out = capsys.readouterr().out
    assert f"1 new commit on main at {github.web}:\n  {second[:7]}  second\n" in out
    assert out.endswith(f"Updated to {second[:7]}. Restart Media Tagger to use it.\n")
    assert app.main(["--update"]) == 0
    assert capsys.readouterr().out.endswith(f"Media Tagger is up to date ({second[:7]}).\n")
