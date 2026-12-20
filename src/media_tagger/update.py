"""Updating this installation from the main branch it came from.

How depends on how Media Tagger runs:

- **The user install** (``scripts/install.sh``) keeps its own copy of main and a venv in
  ``~/.local/share/media-tagger``. With git the copy is a clone, which nobody works in, so
  it is moved to the remote's main by force. Without git it is GitHub's archive of main,
  and GitHub's API says what is new. Either way the commit is installed into the venv, and
  a record beside the venv's ``pyvenv.cfg`` says where updates come from and which commit
  is installed, so an update that failed halfway shows up as not done.
- **A checkout** (``python main.py``, ``bin/media-tagger``, ``pip install -e``) moves to the
  remote's main only forward. A checkout on another branch, with uncommitted changes or with
  commits of its own holds someone's work, so it is left alone and the reason given.
- **Anything else** (the system package, a copy pip installed) can't update itself:
  ``manual_steps`` says how to.

Installs come from an export of the commit, never from a working tree, so uncommitted files
and setuptools' stale ``build/`` stay out. Nothing here touches Qt or prompts: git runs with
terminal prompts off, so a remote that wants a password fails instead of waiting for one.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from media_tagger import APP_ID, APP_NAME, __version__
from media_tagger.core import paths
from media_tagger.core.atomic import write_text_atomic

REMOTE = "origin"
BRANCH = "main"
TRACKING = f"refs/remotes/{REMOTE}/{BRANCH}"
#: Beside the user install's pyvenv.cfg: the clone it came from and the commit installed.
RECORD_NAME = f"{APP_ID}-install.json"

PACKAGE_DIR = Path(__file__).resolve().parent

_GIT_TIMEOUT_S = 60
_FETCH_TIMEOUT_S = 300
_HTTP_TIMEOUT_S = 60
_SHA = re.compile(r"[0-9a-f]{40}")
_REPAIR = "Run scripts/install.sh again to repair the install."
_TAIL_LINES = 12
_DEB_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}


class UpdateError(Exception):
    """Why an update can't go ahead, worded for the user."""


class Method(Enum):
    USER_INSTALL = "user install"
    USER_ARCHIVE = "user install without git"
    CHECKOUT = "checkout"
    PACKAGE = "system package"
    OTHER = "pip install"


@dataclass(frozen=True)
class Installation:
    method: Method
    #: Where updates come through: the user install's clone, or the checkout itself.
    clone: Path | None = None
    #: The commit the user install was installed from. A checkout runs its HEAD.
    installed: str | None = None
    #: The GitHub repository the user install without git downloads from.
    repo: str | None = None

    @property
    def updates_itself(self) -> bool:
        return self.method in (Method.USER_INSTALL, Method.USER_ARCHIVE, Method.CHECKOUT)


@dataclass(frozen=True)
class Commit:
    short: str
    subject: str


@dataclass(frozen=True)
class Status:
    """The remote's main, against what runs now."""

    installation: Installation
    #: The remote's URL, to say where updates come from.
    remote: str
    current: str
    latest: str
    #: On the remote's main but not in ``current``, newest first.
    commits: tuple[Commit, ...]
    #: Why the clone can't move to ``latest``; empty when it can.
    blocker: str = ""

    @property
    def up_to_date(self) -> bool:
        return not self.commits


def detect() -> Installation:
    """How the running Media Tagger is installed."""
    if getattr(sys, "frozen", False):
        return Installation(Method.PACKAGE)
    root = PACKAGE_DIR.parent.parent
    if PACKAGE_DIR.parent.name == "src" and (root / "pyproject.toml").is_file():
        return Installation(Method.CHECKOUT, root)
    prefix = Path(sys.prefix)
    if (prefix / RECORD_NAME).is_file():
        return read_record(prefix) or Installation(Method.USER_INSTALL)
    return Installation(Method.OTHER)


def install_clone() -> Path:
    """The user install's own clone of main, which scripts/install.sh makes."""
    return paths.data_dir() / "source"


def read_record(prefix: Path) -> Installation | None:
    """The user install recorded in ``prefix``, if its record is readable."""
    try:
        record = json.loads((prefix / RECORD_NAME).read_text(encoding="utf-8"))
        commit, clone, repo = record["commit"], record.get("clone"), record.get("repo")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not isinstance(commit, str) or not commit:
        return None
    if isinstance(clone, str) and clone:
        return Installation(Method.USER_INSTALL, Path(clone), commit)
    if isinstance(repo, str) and repo:
        return Installation(Method.USER_ARCHIVE, installed=commit, repo=repo)
    return None


def write_record(prefix: Path, installation: Installation) -> None:
    source = (
        {"clone": str(installation.clone)}
        if installation.clone is not None
        else {"repo": installation.repo}
    )
    record = {**source, "commit": installation.installed}
    write_text_atomic(prefix / RECORD_NAME, json.dumps(record, indent=2) + "\n")


def manual_steps(installation: Installation) -> str:
    """How to update an installation that can't update itself; empty for one that can."""
    if installation.method is Method.PACKAGE:
        arch = _DEB_ARCH.get(platform.machine(), platform.machine())
        return (
            "This is the system package, which can't update itself. To update it, build the "
            "package again in a clone of the repository and install it over this one:\n\n"
            "    git pull\n"
            "    make deb\n"
            f"    sudo apt install --reinstall ./dist/{APP_ID}_{__version__}_{arch}.deb\n\n"
            "The user install needs no sudo and updates itself: see scripts/install.sh."
        )
    if installation.method is Method.OTHER:
        return (
            "This copy was installed with pip, so it can't update itself. In the clone it "
            "was installed from, get the new code and install it again:\n\n"
            "    git pull\n"
            f"    {shlex.quote(sys.executable)} -m pip install .\n\n"
            "The user install updates itself: see scripts/install.sh."
        )
    return ""


def check(installation: Installation) -> Status:
    """Fetch the remote's main and compare it with what runs now."""
    if installation.method is Method.USER_ARCHIVE:
        return _check_archive(installation)
    clone = _clone_of(installation)
    remote = _git(
        clone, "remote", "get-url", REMOTE, failure=f"{clone} has no remote named {REMOTE}"
    )
    _git(
        clone,
        "fetch",
        "--quiet",
        "--no-tags",
        REMOTE,
        f"+refs/heads/{BRANCH}:{TRACKING}",
        failure=f"Couldn't get {BRANCH} from {remote}",
        timeout=_FETCH_TIMEOUT_S,
    )
    latest = _commit(clone, TRACKING)
    head = _commit(clone, "HEAD")
    current = installation.installed or head
    since = current if _has_commit(clone, current) else head
    commits = _log(clone, f"{since}..{latest}")
    blocker = "" if not commits or _owned(installation) else _blocker(clone, head, latest)
    return Status(installation, remote, current, latest, commits, blocker)


def apply(status: Status, *, quiet: bool = True) -> str:
    """Bring the installation to ``status.latest``, and return that commit.

    ``quiet`` keeps pip's output for the error message rather than printing it.
    """
    installation = status.installation
    if installation.method is Method.USER_ARCHIVE:
        repo, _ = _archive_of(installation)
        return download(repo, status.latest, quiet=quiet)
    clone = _clone_of(installation)
    latest = status.latest
    moved = f"Couldn't move {clone} to the new {BRANCH}"
    if _owned(installation):
        _git(clone, "checkout", "--quiet", "--force", "-B", BRANCH, latest, failure=moved)
    else:
        head = _commit(clone, "HEAD")
        blocker = _blocker(clone, head, latest)
        if blocker:
            raise UpdateError(blocker)
        _git(clone, "merge", "--ff-only", "--quiet", latest, failure=moved)
    if installation.method is Method.USER_INSTALL:
        install(clone, latest, quiet=quiet)
    return latest


def install(clone: Path, commit: str = "HEAD", *, quiet: bool = False) -> str:
    """Install ``commit`` of ``clone`` into the venv this Python runs in, and record it.

    The commit is exported first, so pip gets exactly its files and the clone gets no build
    output. Returns the full commit id.
    """
    _require_venv()
    clone = clone.resolve()
    _require_work_tree(clone)
    sha = _commit(clone, commit)
    with tempfile.TemporaryDirectory(prefix=f"{APP_ID}-") as temp:
        archive, source = Path(temp) / "source.zip", Path(temp) / "source"
        _git(
            clone,
            "archive",
            "--format=zip",
            "-0",
            f"--output={archive}",
            sha,
            failure=f"Couldn't export {sha[:7]} from {clone}",
        )
        with zipfile.ZipFile(archive) as files:
            files.extractall(source)
        _pip_install(source, quiet=quiet)
    write_record(Path(sys.prefix), Installation(Method.USER_INSTALL, clone, sha))
    return sha


def download(repo: str, commit: str, *, quiet: bool = False) -> str:
    """Install ``commit`` of the GitHub repository ``repo`` into this venv, without git."""
    web, _, _ = _github(repo)
    with tempfile.TemporaryDirectory(prefix=f"{APP_ID}-") as temp:
        archive = Path(temp) / "source.zip"
        archive.write_bytes(_download(f"{web}/archive/{commit}.zip", "application/zip"))
        return install_archive(archive, repo, quiet=quiet)


def install_archive(archive: Path, repo: str, *, quiet: bool = False) -> str:
    """Install GitHub's archive of a commit of ``repo`` into this venv, and record it.

    GitHub makes archives with git, which names the commit in the zip's comment. The files
    then become the user install's own copy of main, which keeps the install script for
    --uninstall. Returns the commit.
    """
    _require_venv()
    with tempfile.TemporaryDirectory(prefix=f"{APP_ID}-") as temp:
        commit, files = _unpack(archive, Path(temp) / "unpacked")
        build = Path(temp) / "build"
        shutil.copytree(files, build)
        _pip_install(build, quiet=quiet)
        _replace(install_clone(), files)
    write_record(Path(sys.prefix), Installation(Method.USER_ARCHIVE, installed=commit, repo=repo))
    return commit


def main(argv: Sequence[str] | None = None) -> int:
    """The step scripts/install.sh hands over: ``install CLONE`` or ``install-archive``."""
    parser = argparse.ArgumentParser(
        prog="python -m media_tagger.update",
        description=f"Install {APP_NAME} into the venv running this, recorded so that the "
        "install can update itself.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    install_command = commands.add_parser("install", help="install CLONE's HEAD into this venv")
    install_command.add_argument("clone", type=Path)
    archive_command = commands.add_parser(
        "install-archive", help="install ARCHIVE, GitHub's archive of a commit of REPO"
    )
    archive_command.add_argument("archive", type=Path)
    archive_command.add_argument("repo")
    args = parser.parse_args(argv)
    try:
        if args.command == "install":
            commit, origin = install(args.clone), str(args.clone)
        else:
            commit, origin = install_archive(args.archive, args.repo), args.repo
    except UpdateError as error:
        print(f"{APP_ID}: {error}", file=sys.stderr)
        return 1
    print(f"Installed {APP_NAME} {commit[:7]} from {origin}")
    return 0


def _clone_of(installation: Installation) -> Path:
    if not installation.updates_itself:
        raise UpdateError(manual_steps(installation))
    clone = installation.clone
    if clone is None:
        raise UpdateError(_unrecorded())
    if not clone.is_dir():
        raise UpdateError(f"{clone}, which updates come through, is gone. {_REPAIR}")
    _require_work_tree(clone)
    return clone


def _owned(installation: Installation) -> bool:
    """Whether updates come through the user install's own clone, which nobody works in."""
    clone = installation.clone
    return (
        installation.method is Method.USER_INSTALL
        and clone is not None
        and clone.resolve() == install_clone().resolve()
    )


def _blocker(clone: Path, head: str, latest: str) -> str:
    """Why ``clone`` can't move from ``head`` to ``latest`` without losing work, if it can't."""
    if head == latest:
        return ""
    switch = f"git -C {shlex.quote(str(clone))} switch {BRANCH}"
    branch = _git(clone, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        return f"{clone} isn't on a branch. Switch it to {BRANCH} to update: {switch}"
    if branch != BRANCH:
        return f"{clone} is on {branch}, not {BRANCH}. Switch it to {BRANCH} to update: {switch}"
    if _git(clone, "status", "--porcelain", "--untracked-files=no"):
        return f"{clone} has changes that aren't committed. Commit or undo them to update."
    ahead = int(_git(clone, "rev-list", "--count", f"{latest}..HEAD"))
    if ahead:
        commits = "a commit" if ahead == 1 else f"{ahead} commits"
        return (
            f"{clone} has {commits} on {BRANCH} that {REMOTE} doesn't have, so it can't "
            f"simply move to {REMOTE}'s {BRANCH}."
        )
    return ""


def _require_work_tree(path: Path) -> None:
    """Refuse a folder that isn't the top of a git work tree, such as one inside another."""
    top = _git(path, "rev-parse", "--show-toplevel", failure=f"{path} isn't a git clone")
    if Path(top).resolve() != path.resolve():
        raise UpdateError(f"{path} isn't a git clone: it is inside {top}")


def _unrecorded() -> str:
    return f"{Path(sys.prefix) / RECORD_NAME} doesn't say where this was installed from. {_REPAIR}"


def _archive_of(installation: Installation) -> tuple[str, str]:
    """The repository an install without git downloads from, and the commit it has."""
    repo, installed = installation.repo, installation.installed
    if repo is None or installed is None:
        raise UpdateError(_unrecorded())
    return repo, installed


def _check_archive(installation: Installation) -> Status:
    """Ask GitHub for the newest main, and the commits on it that the install lacks."""
    repo, current = _archive_of(installation)
    web, api, slug = _github(repo)
    latest = _latest(api, slug)
    commits = () if latest == current else _new_commits(api, slug, current, latest)
    return Status(installation, web, current, latest, commits)


def _github(repo: str) -> tuple[str, str, str]:
    """The web address of the GitHub repository ``repo``, its API's address and owner/name.

    github.com's API has a host of its own; GitHub Enterprise serves it under /api/v3.
    """
    url = urllib.parse.urlsplit(repo.removesuffix("/").removesuffix(".git"))
    parts = url.path.strip("/").split("/")
    if url.scheme not in ("http", "https") or not url.netloc or len(parts) < 2:
        raise UpdateError(f"{repo} isn't the web address of a GitHub repository.")
    web = f"{url.scheme}://{url.netloc}/{'/'.join(parts)}"
    if url.netloc == "github.com":
        api = "https://api.github.com"
    else:
        api = f"{url.scheme}://{url.netloc}/api/v3"
    return web, api, "/".join(parts[-2:])


def _latest(api: str, slug: str) -> str:
    answer = _download(f"{api}/repos/{slug}/commits/{BRANCH}", "application/vnd.github.sha")
    commit = answer.decode("ascii", "replace").strip()
    if not _SHA.fullmatch(commit):
        raise UpdateError(f"GitHub didn't say which commit is the newest on {slug}'s {BRANCH}.")
    return commit


def _new_commits(api: str, slug: str, current: str, latest: str) -> tuple[Commit, ...]:
    """The commits ``latest`` has and ``current`` doesn't, newest first.

    GitHub can't compare with a commit it doesn't know, such as one a force-push dropped:
    then the list holds ``latest`` alone.
    """
    json_type = "application/vnd.github+json"
    answer = _download(f"{api}/repos/{slug}/compare/{current}...{latest}", json_type, missing=b"")
    try:
        if answer:
            listed = json.loads(answer)["commits"]
        else:
            listed = [json.loads(_download(f"{api}/repos/{slug}/commits/{latest}", json_type))]
        return tuple(
            Commit(entry["sha"][:7], entry["commit"]["message"].partition("\n")[0])
            for entry in reversed(listed)
        )
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise UpdateError(f"Couldn't read GitHub's list of commits on {slug}: {error}") from error


def _download(url: str, accept: str, *, missing: bytes | None = None) -> bytes:
    """What ``url`` holds, or ``missing`` if given and the answer is 404 Not Found."""
    request = urllib.request.Request(
        url, headers={"Accept": accept, "User-Agent": f"{APP_ID}/{__version__}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=_HTTP_TIMEOUT_S) as answer:
            return answer.read()
    except urllib.error.HTTPError as error:
        if error.code == 404 and missing is not None:
            return missing
        raise UpdateError(f"{url} answered {error.code}: {_refusal(error)}") from error
    except (OSError, http.client.HTTPException) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        raise UpdateError(
            f"Couldn't reach {urllib.parse.urlsplit(url).netloc}: {reason}"
        ) from error


def _refusal(error: urllib.error.HTTPError) -> str:
    """GitHub's own words for refusing, such as a rate limit, else the HTTP reason."""
    try:
        message = json.loads(error.read())["message"]
    except (OSError, ValueError, KeyError, TypeError):
        return str(error.reason)
    return message.split(". ")[0] if isinstance(message, str) and message else str(error.reason)


def _unpack(archive: Path, target: Path) -> tuple[str, Path]:
    """Unpack ``archive`` into ``target``: the commit it names, and its one folder."""
    try:
        with zipfile.ZipFile(archive) as files:
            commit = files.comment.decode("ascii", "replace").strip()
            if not _SHA.fullmatch(commit):
                raise UpdateError(f"{archive.name} doesn't say which commit it holds.")
            files.extractall(target)
            for info in files.infolist():
                path = (target / info.filename).resolve()
                # zip keeps git's executable bit, which extracting drops.
                executable = (info.external_attr >> 16) & 0o111
                if executable and path.is_file() and path.is_relative_to(target.resolve()):
                    mode = path.stat().st_mode
                    path.chmod(mode | (mode & 0o444) >> 2)
    except (OSError, zipfile.BadZipFile) as error:
        raise UpdateError(f"Couldn't unpack {archive.name}: {error}") from error
    folders = list(target.iterdir())
    if len(folders) != 1 or not folders[0].is_dir():
        raise UpdateError(f"{archive.name} should hold one folder, the commit's files.")
    return commit, folders[0]


def _replace(folder: Path, new: Path) -> None:
    """Put ``new`` in place of ``folder``, which stays until ``new`` is beside it."""
    staged = folder.with_name(f"{folder.name}.new")
    retired = folder.with_name(f"{folder.name}.old")
    try:
        for leftover in (staged, retired):
            shutil.rmtree(leftover, ignore_errors=True)
        folder.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(new, staged)
        if folder.exists():
            folder.rename(retired)
        staged.rename(folder)
        shutil.rmtree(retired, ignore_errors=True)
    except OSError as error:
        raise UpdateError(f"Couldn't put the new files in {folder}: {error}") from error


def _require_venv() -> None:
    if sys.prefix == sys.base_prefix:
        raise UpdateError(
            f"{sys.executable} isn't in a venv: scripts/install.sh makes the one to install into."
        )


def _commit(repo: Path, revision: str) -> str:
    return _git(
        repo,
        "rev-parse",
        "--verify",
        f"{revision}^{{commit}}",
        failure=f"{repo} has no commit {revision}",
    )


def _has_commit(repo: Path, revision: str) -> bool:
    return _run_git(repo, "cat-file", "-e", f"{revision}^{{commit}}").returncode == 0


def _log(repo: Path, revisions: str) -> tuple[Commit, ...]:
    output = _git(repo, "log", "--format=%h%x1f%s", revisions)
    return tuple(Commit(*line.split("\x1f", 1)) for line in output.splitlines())


def _git(repo: Path, *args: str, failure: str = "", timeout: float = _GIT_TIMEOUT_S) -> str:
    """git's output for ``args`` in ``repo``; on failure, ``failure`` and git's reason."""
    result = _run_git(repo, *args, timeout=timeout)
    if result.returncode != 0:
        reason = _last_line(result.stderr) or f"git {args[0]} exited with {result.returncode}"
        raise UpdateError(f"{failure or f'git {args[0]} failed in {repo}'}: {reason}")
    return result.stdout.strip()


def _run_git(
    repo: Path, *args: str, timeout: float = _GIT_TIMEOUT_S
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise UpdateError("git isn't installed, and updates come through git.") from error
    except subprocess.TimeoutExpired as error:
        raise UpdateError(f"git {args[0]} gave no answer in {timeout:.0f} seconds.") from error


def _pip_install(source: Path, *, quiet: bool) -> None:
    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        str(source),
    ]
    env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    if not quiet:
        # pip writes past Python's buffers, so what was printed before must go out first.
        sys.stdout.flush()
        sys.stderr.flush()
    try:
        result = subprocess.run(
            command,
            env=env,
            stdout=subprocess.PIPE if quiet else None,
            stderr=subprocess.STDOUT if quiet else None,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as error:
        raise UpdateError(f"Couldn't run pip: {error}") from error
    if result.returncode != 0:
        reason = _tail(result.stdout) if quiet else "its output above says why."
        raise UpdateError(f"pip couldn't install {APP_NAME}: {reason}")


def _last_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1].removeprefix("fatal: ").removeprefix("error: ") if lines else ""


def _tail(output: str) -> str:
    lines = [line.rstrip() for line in output.splitlines() if line.strip()]
    return "\n".join(lines[-_TAIL_LINES:])


if __name__ == "__main__":
    raise SystemExit(main())
