"""Updating from origin's main, against real git repositories.

Origin is a bare repository in a temp folder, so nothing here needs the network. pip is
stood in for, except where its own handling is what the test is about.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from media_tagger import __version__, app, update
from media_tagger.update import BRANCH, Installation, Method, UpdateError

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Tester")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "tester@example.com")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _commit(repo: Path, message: str) -> str:
    (repo / f"{message}.txt").write_text(f"{message}\n", encoding="utf-8")
    _git(repo, "add", "--all")
    _git(repo, "commit", "--quiet", "--message", message)
    return _git(repo, "rev-parse", "HEAD")


class Remote:
    """A bare origin, and a clone of it that publishes commits to main."""

    def __init__(self, root: Path) -> None:
        self.origin = root / "origin.git"
        subprocess.run(
            ["git", "init", "--quiet", "--bare", "--initial-branch", BRANCH, str(self.origin)],
            check=True,
        )
        self.publisher = self.clone(root / "publisher")
        _git(self.publisher, "symbolic-ref", "HEAD", f"refs/heads/{BRANCH}")
        self.publish("first")

    def clone(self, path: Path) -> Path:
        subprocess.run(
            ["git", "clone", "--quiet", str(self.origin), str(path)],
            capture_output=True,
            check=True,
        )
        return path

    def publish(self, *messages: str) -> str:
        shas = [_commit(self.publisher, message) for message in messages]
        _git(self.publisher, "push", "--quiet", "origin", f"HEAD:{BRANCH}")
        return shas[-1]


@pytest.fixture
def remote(tmp_path: Path) -> Remote:
    return Remote(tmp_path)


@pytest.fixture
def checkout(remote: Remote, tmp_path: Path) -> Installation:
    return Installation(Method.CHECKOUT, remote.clone(tmp_path / "checkout"))


@pytest.fixture
def venv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """This Python, made to look as if it ran in a venv in a temp folder."""
    prefix = tmp_path / "venv"
    prefix.mkdir()
    monkeypatch.setattr(sys, "prefix", str(prefix))
    return prefix


@pytest.fixture
def pip(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Stands in for pip, keeping the files of every folder it was given to install."""
    installs: list[dict[str, str]] = []

    def install(source: Path, *, quiet: bool) -> None:
        files = (path for path in source.rglob("*") if path.is_file())
        installs.append({path.relative_to(source).as_posix(): path.read_text() for path in files})

    monkeypatch.setattr(update, "_pip_install", install)
    return installs


@pytest.fixture
def user_install(remote: Remote, venv: Path, pip: list[dict[str, str]]) -> Installation:
    clone = remote.clone(update.install_clone())
    update.install(clone)
    installation = update.read_record(venv)
    assert installation is not None
    return installation


def test_this_checkout_runs_as_a_checkout() -> None:
    assert update.detect() == Installation(Method.CHECKOUT, ROOT)


def test_the_user_install_is_known_by_its_record(
    tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update, "PACKAGE_DIR", tmp_path / "site-packages" / "media_tagger")
    assert update.detect() == Installation(Method.OTHER)
    recorded = Installation(Method.USER_INSTALL, tmp_path / "clone", "abc1234")
    update.write_record(venv, recorded)
    assert update.detect() == recorded
    (venv / update.RECORD_NAME).write_text("{not json", encoding="utf-8")
    assert update.detect() == Installation(Method.USER_INSTALL)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert update.detect() == Installation(Method.PACKAGE)


def test_a_checkout_behind_main_lists_what_is_new_and_moves_forward(
    remote: Remote, checkout: Installation
) -> None:
    latest = remote.publish("second", "third")
    status = update.check(checkout)
    assert [commit.subject for commit in status.commits] == ["third", "second"]
    assert (status.latest, status.remote, status.blocker) == (latest, str(remote.origin), "")
    assert not status.up_to_date
    assert update.apply(status) == latest
    assert checkout.clone is not None
    assert _git(checkout.clone, "rev-parse", "HEAD") == latest
    assert (checkout.clone / "third.txt").is_file()
    assert update.check(checkout).up_to_date


def _edit(clone: Path) -> None:
    (clone / "first.txt").write_text("edited\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_edit, "has changes that aren't committed"),
        (lambda clone: _git(clone, "switch", "--quiet", "-c", "work"), "is on work, not main"),
        (lambda clone: _git(clone, "switch", "--quiet", "--detach"), "isn't on a branch"),
        (lambda clone: _commit(clone, "mine"), "has a commit on main that origin doesn't have"),
    ],
    ids=["uncommitted", "other branch", "detached", "own commit"],
)
def test_a_checkout_holding_work_is_left_alone(
    remote: Remote, checkout: Installation, change: Callable[[Path], object], reason: str
) -> None:
    clone = checkout.clone
    assert clone is not None
    change(clone)
    head = _git(clone, "rev-parse", "HEAD")
    remote.publish("second")
    status = update.check(checkout)
    assert reason in status.blocker
    with pytest.raises(UpdateError, match=re.escape(reason)):
        update.apply(status)
    assert _git(clone, "rev-parse", "HEAD") == head


def test_untracked_files_dont_hold_a_checkout_back(remote: Remote, checkout: Installation) -> None:
    assert checkout.clone is not None
    (checkout.clone / "scratch.txt").write_text("mine\n", encoding="utf-8")
    remote.publish("second")
    status = update.check(checkout)
    assert status.blocker == ""
    update.apply(status)
    assert (checkout.clone / "scratch.txt").is_file()


def test_a_checkout_ahead_of_main_is_up_to_date(checkout: Installation) -> None:
    assert checkout.clone is not None
    _commit(checkout.clone, "mine")
    status = update.check(checkout)
    assert status.up_to_date and status.blocker == ""


def test_an_unreachable_origin_says_so(remote: Remote, checkout: Installation) -> None:
    shutil.rmtree(remote.origin)
    with pytest.raises(
        UpdateError, match=f"Couldn't get main from {re.escape(str(remote.origin))}"
    ):
        update.check(checkout)


def test_a_clone_without_origin_says_so(checkout: Installation) -> None:
    assert checkout.clone is not None
    _git(checkout.clone, "remote", "remove", "origin")
    with pytest.raises(UpdateError, match="has no remote named origin"):
        update.check(checkout)


def test_only_the_top_of_a_git_clone_updates(tmp_path: Path, checkout: Installation) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(UpdateError, match="isn't a git clone"):
        update.check(Installation(Method.CHECKOUT, plain))
    assert checkout.clone is not None
    inner = checkout.clone / "inner"
    inner.mkdir()
    with pytest.raises(UpdateError, match="isn't a git clone: it is inside"):
        update.check(Installation(Method.CHECKOUT, inner))


def test_the_user_install_moves_its_own_clone_by_force_and_installs_the_commit(
    remote: Remote, user_install: Installation, venv: Path, pip: list[dict[str, str]]
) -> None:
    clone = user_install.clone
    assert clone is not None
    _edit(clone)
    _git(clone, "switch", "--quiet", "-c", "elsewhere")
    latest = remote.publish("second")
    status = update.check(user_install)
    assert [commit.subject for commit in status.commits] == ["second"]
    assert status.blocker == ""
    assert update.apply(status) == latest
    assert _git(clone, "rev-parse", "--abbrev-ref", "HEAD") == BRANCH
    assert _git(clone, "rev-parse", "HEAD") == latest
    assert pip[-1] == {"first.txt": "first\n", "second.txt": "second\n"}
    assert update.read_record(venv) == Installation(Method.USER_INSTALL, clone, latest)


def test_the_record_says_what_is_installed_when_the_clone_moved_alone(
    remote: Remote, user_install: Installation, venv: Path, pip: list[dict[str, str]]
) -> None:
    assert user_install.clone is not None
    latest = remote.publish("second")
    _git(user_install.clone, "pull", "--quiet")
    status = update.check(user_install)
    assert [commit.subject for commit in status.commits] == ["second"]
    update.apply(status)
    assert update.read_record(venv) == Installation(Method.USER_INSTALL, user_install.clone, latest)
    assert len(pip) == 2


def test_a_recorded_clone_elsewhere_keeps_its_work(
    remote: Remote, tmp_path: Path, venv: Path, pip: list[dict[str, str]]
) -> None:
    clone = remote.clone(tmp_path / "mine")
    update.install(clone)
    installation = update.read_record(venv)
    assert installation is not None
    _edit(clone)
    remote.publish("second")
    status = update.check(installation)
    assert "has changes that aren't committed" in status.blocker


def test_install_takes_the_commit_not_the_working_tree(
    remote: Remote, tmp_path: Path, venv: Path, pip: list[dict[str, str]]
) -> None:
    clone = remote.clone(tmp_path / "clone")
    _edit(clone)
    (clone / "untracked.txt").write_text("untracked\n", encoding="utf-8")
    commit = update.install(clone)
    assert pip == [{"first.txt": "first\n"}]
    assert commit == _git(clone, "rev-parse", "HEAD")
    assert update.read_record(venv) == Installation(Method.USER_INSTALL, clone.resolve(), commit)


def test_install_wants_a_venv(
    remote: Remote, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pip: list[dict[str, str]]
) -> None:
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    with pytest.raises(UpdateError, match="isn't in a venv"):
        update.install(remote.clone(tmp_path / "clone"))
    assert pip == []


def _fake_python(path: Path, script: str) -> Path:
    path.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_pip_runs_in_this_python_without_pythonpath(
    remote: Remote, tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "pip.log"
    python = _fake_python(
        tmp_path / "python", f'printf "%s\\n" "$*" "${{PYTHONPATH-unset}}" > {log}'
    )
    monkeypatch.setattr(sys, "executable", str(python))
    monkeypatch.setenv("PYTHONPATH", "/somewhere/src")
    update.install(remote.clone(tmp_path / "clone"), quiet=True)
    arguments, pythonpath = log.read_text(encoding="utf-8").splitlines()
    assert arguments.startswith("-m pip install ") and arguments.endswith("/source")
    assert pythonpath == "unset"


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
    remote: Remote, tmp_path: Path, venv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    python = _fake_python(
        tmp_path / "python",
        "echo 'Collecting PySide6'\necho 'ERROR: No matching distribution found' >&2\nexit 1",
    )
    monkeypatch.setattr(sys, "executable", str(python))
    with pytest.raises(UpdateError, match="No matching distribution found") as caught:
        update.install(remote.clone(tmp_path / "clone"), quiet=True)
    assert "Collecting PySide6" in str(caught.value)
    assert update.read_record(venv) is None


def test_installations_that_cant_update_themselves_say_how() -> None:
    package = update.manual_steps(Installation(Method.PACKAGE))
    assert "make deb" in package
    assert f"sudo apt install --reinstall ./dist/media-tagger_{__version__}_" in package
    assert f"{sys.executable} -m pip install ." in update.manual_steps(Installation(Method.OTHER))
    assert update.manual_steps(Installation(Method.CHECKOUT, ROOT)) == ""
    with pytest.raises(UpdateError, match="make deb"):
        update.check(Installation(Method.PACKAGE))


def test_the_install_command_reports_what_it_installed(
    remote: Remote,
    tmp_path: Path,
    venv: Path,
    pip: list[dict[str, str]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    clone = remote.clone(tmp_path / "clone")
    assert update.main(["install", str(clone)]) == 0
    short = _git(clone, "rev-parse", "HEAD")[:7]
    assert capsys.readouterr().out == f"Installed Media Tagger {short} from {clone}\n"
    assert update.main(["install", str(tmp_path / "missing")]) == 1
    assert "isn't a git clone" in capsys.readouterr().err


def test_the_install_command_runs_from_a_checkout(tmp_path: Path) -> None:
    """scripts/install.sh runs it from the clone, before anything is installed in the venv."""
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    result = subprocess.run(
        [sys.executable, "-P", "-m", "media_tagger.update", "--help"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "install" in result.stdout


def test_the_update_option_lists_the_commits_and_moves_the_checkout(
    remote: Remote,
    checkout: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    latest = remote.publish("second")
    monkeypatch.setattr(update, "detect", lambda: checkout)
    assert app.main(["--update"]) == 0
    out = capsys.readouterr().out
    assert f"1 new commit on main at {remote.origin}:\n  {latest[:7]}  second\n" in out
    assert out.endswith(f"Updated to {latest[:7]}. Restart Media Tagger to use it.\n")
    assert app.main(["--update"]) == 0
    assert capsys.readouterr().out.endswith(f"Media Tagger is up to date ({latest[:7]}).\n")


def test_the_update_option_cuts_a_long_list_short(
    remote: Remote,
    checkout: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    remote.publish(*(f"change-{n}" for n in range(app.LISTED_COMMITS + 3)))
    monkeypatch.setattr(update, "detect", lambda: checkout)
    assert app.main(["--update"]) == 0
    out = capsys.readouterr().out
    assert f"{app.LISTED_COMMITS + 3} new commits" in out
    assert "  … and 3 more\n" in out and "change-2\n" not in out


def test_the_update_option_leaves_held_work_alone(
    remote: Remote,
    checkout: Installation,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert checkout.clone is not None
    _edit(checkout.clone)
    remote.publish("second")
    monkeypatch.setattr(update, "detect", lambda: checkout)
    assert app.main(["--update"]) == 1
    assert "has changes that aren't committed" in capsys.readouterr().err


def test_the_update_option_says_how_when_it_cant(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(update, "detect", lambda: Installation(Method.PACKAGE))
    assert app.main(["--update"]) == 1
    assert "make deb" in capsys.readouterr().out


def test_the_update_option_reports_failures(
    checkout: Installation, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert checkout.clone is not None
    _git(checkout.clone, "remote", "remove", "origin")
    monkeypatch.setattr(update, "detect", lambda: checkout)
    assert app.main(["--update"]) == 1
    assert capsys.readouterr().err.startswith("media-tagger: ")


def test_the_update_option_takes_no_paths(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        app.main(["--update", "photos"])
    assert caught.value.code == 2
    assert "take no paths" in capsys.readouterr().err
