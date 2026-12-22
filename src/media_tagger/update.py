"""Updating this installation: the user install to the newest release, a checkout to main.

How depends on how Media Tagger runs:

- **The user install** (``scripts/install.sh``) keeps the files of a release, as GitHub
  archives its tag, and a venv in ``~/.local/share/media-tagger``. GitHub's API says which
  release is the newest, and that release is installed into the venv; it never goes back
  to an older one by itself. A record beside the venv's ``pyvenv.cfg`` says which repository
  the releases come from and which version is installed, so an update that failed halfway
  shows up as not done. A local build of a clone (``make install``) is installed the same
  way, and the newest release can replace it.
- **A checkout** (``python main.py``, ``bin/media-tagger``, ``pip install -e``) moves to the
  remote's main only forward. A checkout on another branch, with uncommitted changes or with
  commits of its own holds someone's work, so it is left alone and the reason given.
- **Anything else** (the system package, a copy pip installed) can't update itself:
  ``manual_steps`` says how to.

pip builds in the folder it installs from, so it gets a copy of the release, and the files
kept stay as GitHub made them. Nothing here touches Qt or prompts: git runs with terminal
prompts off, so a remote that wants a password fails instead of waiting for one.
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
import sysconfig
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from importlib import metadata
from pathlib import Path

from media_tagger import APP_ID, APP_NAME, __version__
from media_tagger.core import paths, system_libs
from media_tagger.core.atomic import write_text_atomic

REMOTE = "origin"
BRANCH = "main"
TRACKING = f"refs/remotes/{REMOTE}/{BRANCH}"
#: Beside the user install's pyvenv.cfg: the repository it came from and the version installed.
RECORD_NAME = f"{APP_ID}-install.json"
#: Set by scripts/install.sh: the file that takes the install's full output, pip's included.
INSTALL_LOG = "MEDIA_TAGGER_INSTALL_LOG"

PACKAGE_DIR = Path(__file__).resolve().parent

_GIT_TIMEOUT_S = 60
_FETCH_TIMEOUT_S = 300
_HTTP_TIMEOUT_S = 60
_PIP_CHECK_TIMEOUT_S = 120
_SHA = re.compile(r"[0-9a-f]{40}")
#: A release's version; its tag is "v" and the version.
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
#: A version as someone types it: 0.2.0 or v0.2.0.
_TYPED = re.compile(r"[vV]?([0-9]+\.[0-9]+\.[0-9]+)")
_VERSION_LINE = re.compile(r'^__version__ = "([^"]*)"$', re.MULTILINE)
_JSON = "application/vnd.github+json"
_REPAIR = "Run scripts/install.sh again to repair the install."
_TAIL_LINES = 12
_DEB_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}
#: The user install stays below Qt 6.12, whose libQt6Multimedia links libva itself: Ubuntu
#: 22.04 and 24.04 desktops don't ship libva, and the app wouldn't start there. 6.11 reaches
#: libva through Qt's stubs, so it runs without it. 6.11 takes Python up to 3.14, which is
#: why scripts/install.sh makes the venv with a Python below 3.15.
_QT_BELOW = "6.12"
_QT_REQUIREMENT = f"PySide6<{_QT_BELOW}"
#: The numbers a version starts with, such as 6.12.0 of 6.12.0rc1.
_NUMBERS = re.compile(r"[0-9]+(?:\.[0-9]+)*")
_X11_PLUGIN = "plugins/platforms/libqxcb.so"
#: Qt's X11 plugin links libxcb-cursor, which Ubuntu desktops leave out. The user install puts
#: the library of the system's own package, which apt-get downloads without root, in Qt's lib
#: folder, where Qt looks before the system's. Each install fetches it again, to keep up with
#: the system's updates, until the system has the package: apt keeps that one up to date, and
#: the copy goes, or Qt would go on using it.
_XCB_CURSOR = "libxcb-cursor.so.0"
#: What needs the system libraries that each group of Qt files from pip links, the files given
#: under the venv's PySide6/Qt. A library missing for several is named for the first only.
_QT_NEEDS = (
    ("to start", ("lib/libQt6Widgets.so.6",)),
    ("in X11 sessions", (_X11_PLUGIN,)),
    ("in Wayland sessions", ("plugins/platforms/libqwayland*.so",)),
    ("for videos", ("lib/libQt6Multimedia.so.6", "plugins/multimedia/libffmpegmediaplugin.so")),
)


class UpdateError(Exception):
    """Why an update can't go ahead, worded for the user."""


class Method(Enum):
    USER_INSTALL = "user install"
    CHECKOUT = "checkout"
    PACKAGE = "system package"
    OTHER = "pip install"


@dataclass(frozen=True)
class Installation:
    method: Method
    #: The clone a checkout runs from, which updates move forward.
    clone: Path | None = None
    #: The commit the user install was installed from. A checkout runs its HEAD.
    installed: str | None = None
    #: The GitHub repository the user install downloads releases from.
    repo: str | None = None
    #: The release the user install runs.
    version: str | None = None
    #: The user install is a local build of a clone, not a release.
    local: bool = False

    @property
    def updates_itself(self) -> bool:
        return self.method in (Method.USER_INSTALL, Method.CHECKOUT)


@dataclass(frozen=True)
class Status:
    """What an update would install, against what runs now."""

    installation: Installation
    #: What runs now.
    current: str
    #: What an update installs.
    target: str
    #: Whether ``target`` is new to this installation.
    available: bool
    #: Why the clone can't move to ``target``; empty when it can.
    blocker: str = ""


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


def install_source() -> Path:
    """The user install's own copy of its release, the files as GitHub archives them."""
    return paths.data_dir() / "source"


def read_record(prefix: Path) -> Installation | None:
    """The user install recorded in ``prefix``, if its record is readable.

    An install from before releases recorded a commit of main and the repository, or the clone
    it came from, but no version. Its updater installs the newest main and then restarts, so
    the version that reads its record is the one installed.
    """
    try:
        record = json.loads((prefix / RECORD_NAME).read_text(encoding="utf-8"))
        commit, local = record["commit"], record.get("local", False)
        version, repo = record.get("version", __version__), record.get("repo")
        if "version" not in record and repo is None:
            repo = _origin_of(Path(record["clone"]))
    except (OSError, ValueError, KeyError, TypeError, UpdateError):
        return None
    if not (isinstance(repo, str) and repo and isinstance(commit, str) and commit):
        return None
    if not (isinstance(version, str) and _VERSION.fullmatch(version) and isinstance(local, bool)):
        return None
    return Installation(
        Method.USER_INSTALL, installed=commit, repo=repo, version=version, local=local
    )


def write_record(prefix: Path, installation: Installation) -> None:
    record: dict[str, object] = {
        "repo": installation.repo,
        "version": installation.version,
        "commit": installation.installed,
    }
    if installation.local:
        record["local"] = True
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
            f"    sudo apt install --reinstall ./dist/{APP_ID}_<version>_{arch}.deb\n\n"
            "with the version make deb names, the one pulled. The user install needs no sudo "
            "and updates itself: see scripts/install.sh."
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
    """Find what an update would install: the newest release, or the remote's main."""
    if installation.method is Method.USER_INSTALL:
        return _check_release(installation)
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
    target = _commit(clone, TRACKING)
    head = _commit(clone, "HEAD")
    available = int(_git(clone, "rev-list", "--count", f"{head}..{target}")) > 0
    blocker = _blocker(clone, head, target) if available else ""
    return Status(installation, head, target, available, blocker)


def summary(status: Status) -> str:
    """What ``status`` comes to, in a line for the user: never which versions there are."""
    if status.installation.local:
        return "This is a local build."
    return "An update is available." if status.available else f"{APP_NAME} is up to date."


def find_release(installation: Installation, typed: str) -> Status | None:
    """The update to the release ``typed`` names, such as 0.2.0 or v0.2.0, even an older one or
    the one installed; None when no release has exactly that version.

    GitHub is asked about that release alone, so nothing here learns which others there are.
    """
    repo, current = _release_of(installation)
    named = _TYPED.fullmatch(typed.strip())
    if named is None:
        return None
    version = named.group(1)
    _, api, slug = _github(repo)
    answer = _download(f"{api}/repos/{slug}/releases/tags/{_tag(version)}", _JSON, missing=b"")
    if not answer or _released_version(answer, slug) != version:
        return None
    return Status(installation, current, version, available=True)


def apply(status: Status, *, quiet: bool = True) -> str:
    """Bring the installation to ``status.target``, and return it: a version or a commit.

    ``quiet`` keeps pip's output for the error message rather than printing it.
    """
    installation = status.installation
    if installation.method is Method.USER_INSTALL:
        repo, _ = _release_of(installation)
        return download(repo, status.target, quiet=quiet)
    clone = _clone_of(installation)
    blocker = _blocker(clone, _commit(clone, "HEAD"), status.target)
    if blocker:
        raise UpdateError(blocker)
    moved = f"Couldn't move {clone} to the new {BRANCH}"
    _git(clone, "merge", "--ff-only", "--quiet", status.target, failure=moved)
    return status.target


def download(repo: str, version: str, *, quiet: bool = False) -> str:
    """Install release ``version`` of the GitHub repository ``repo`` into this venv."""
    web, _, _ = _github(repo)
    with tempfile.TemporaryDirectory(prefix=f"{APP_ID}-") as temp:
        archive = Path(temp) / "source.zip"
        url = f"{web}/archive/refs/tags/{_tag(version)}.zip"
        archive.write_bytes(_download(url, "application/zip"))
        return install_archive(archive, repo, version=version, quiet=quiet)


def install_clone(clone: Path, *, quiet: bool = False) -> str:
    """Install the commit ``clone`` has checked out, as an install script from before releases
    asks once it has moved its clone to the newest main; returns the version. The clone gives
    way to a copy of the files, as a release's do."""
    clone = clone.resolve()
    repo = _origin_of(clone)
    with tempfile.TemporaryDirectory(prefix=f"{APP_ID}-") as temp:
        archive = Path(temp) / "source.zip"
        failure = f"Couldn't pack the files of {clone}"
        pack = ["archive", "--format=zip", f"--prefix={APP_ID}/", f"--output={archive}", "HEAD"]
        _git(clone, *pack, failure=failure)
        return install_archive(archive, repo, quiet=quiet)


def install_archive(
    archive: Path,
    repo: str,
    *,
    version: str | None = None,
    local: str | None = None,
    quiet: bool = False,
    log: Path | None = None,
) -> str:
    """Install GitHub's archive of a release of ``repo`` into this venv, and record it.

    GitHub makes archives with git, which names the commit in the zip's comment; the version
    is the one the files say, which must be ``version`` when that is given. ``local`` makes it
    a local build instead, packed from that commit of a clone or from a working tree on it.
    The files then become the user install's own copy, in place of the one before, and keep
    the install script for --uninstall. pip's output goes to the terminal, or nowhere with
    ``quiet``, or to the end of ``log``. Returns the version.
    """
    _require_venv()
    if local is not None and not _SHA.fullmatch(local):
        raise UpdateError(f"{local} isn't the id of a commit.")
    with tempfile.TemporaryDirectory(prefix=f"{APP_ID}-") as temp:
        commit, files = _unpack(archive, Path(temp) / "unpacked", local)
        found = _version_of(files, archive)
        if version is not None and found != version:
            raise UpdateError(f"The archive of {APP_NAME} {version} holds {found} instead.")
        build = Path(temp) / "build"
        shutil.copytree(files, build)
        _pip_install(build, quiet=quiet, log=log)
        _replace(install_source(), files)
    installed = Installation(
        Method.USER_INSTALL, installed=commit, repo=repo, version=found, local=local is not None
    )
    write_record(Path(sys.prefix), installed)
    return found


def package_problem(version: str) -> str:
    """What keeps the packages in this venv from being release ``version``'s, in a few words
    for the user; "" when nothing does. pip check also finds what an earlier Qt left behind,
    which wants the Qt it came with."""
    try:
        installed = metadata.version(APP_ID)
    except metadata.PackageNotFoundError:
        return f"{APP_NAME}'s own package is missing"
    if installed != version:
        return f"the package installed is {APP_NAME} {installed}"
    try:
        qt = metadata.version("PySide6")
    except metadata.PackageNotFoundError:
        return "Qt (PySide6) is missing"
    if _numbers(qt) >= _numbers(_QT_BELOW):
        return f"its Qt is {qt}, and the user install keeps below {_QT_BELOW}"
    env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "check", "--disable-pip-version-check"],
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_PIP_CHECK_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"pip check couldn't run: {error}"
    if result.returncode != 0:
        said = (result.stdout.strip() or result.stderr.strip()).splitlines()
        return f"pip check says {said[0]}" if said else f"pip check exited {result.returncode}"
    return ""


class _CursorStep(Enum):
    """What libxcb-cursor wants in the Qt pip installed in this venv."""

    NOTHING = "nothing"
    #: Qt's X11 plugin can't find it, and apt can get it.
    ADD = "add"
    #: A copy is there, and the system still lacks the package.
    RENEW = "renew"
    #: A copy is there, and the system has the package now.
    REMOVE = "remove"


def xcb_cursor_change() -> str:
    """What ``add_xcb_cursor(renew=False)`` would change, in a line for the user; "" for
    nothing."""
    step = _xcb_cursor_step()
    package = system_libs.debian_package(_XCB_CURSOR)
    if step is _CursorStep.ADD:
        return f"its Qt lacks {package}, which X11 sessions need; apt has it, no sudo needed"
    if step is _CursorStep.REMOVE:
        return f"its copy of {package} is to go: the system has the package now"
    return ""


def add_xcb_cursor(*, renew: bool = True) -> str:
    """Put libxcb-cursor in the lib folder of the Qt pip installed in this venv, from the
    system's own package, where Qt's X11 plugin can't find the library, or with ``renew``
    where a copy is there to renew; take the copy away once the system has the package.
    Returns what to tell the user, "" for nothing."""
    step = _xcb_cursor_step()
    package = system_libs.debian_package(_XCB_CURSOR)
    copy = _qt_folder() / "lib" / _XCB_CURSOR
    if step is _CursorStep.REMOVE:
        try:
            copy.unlink()
        except OSError as error:
            return f"Couldn't remove {APP_NAME}'s copy of {package}: {error}"
        return f"Removed {APP_NAME}'s copy of {package}: the system has the package now."
    if step is _CursorStep.NOTHING or (step is _CursorStep.RENEW and not renew):
        return ""
    try:
        system_libs.fetch(_XCB_CURSOR, copy.parent)
    except system_libs.FetchError as error:
        if step is _CursorStep.RENEW:
            return f"Couldn't update {APP_NAME}'s copy of {package}, so it stays as it was: {error}"
        return f"Couldn't get {package} for {APP_NAME}'s Qt without sudo: {error}"
    if step is _CursorStep.RENEW:
        return ""
    return f"Added {package} to {APP_NAME}'s Qt, from apt without sudo: X11 sessions need it."


def _xcb_cursor_step() -> _CursorStep:
    qt = _qt_folder()
    plugin = qt / _X11_PLUGIN
    if not plugin.is_file():
        return _CursorStep.NOTHING
    copy = qt / "lib" / _XCB_CURSOR
    if system_libs.installed(system_libs.debian_package(_XCB_CURSOR)):
        return _CursorStep.REMOVE if copy.exists() or copy.is_symlink() else _CursorStep.NOTHING
    if copy.exists():
        return _CursorStep.RENEW
    if _XCB_CURSOR in system_libs.unresolved(plugin) and system_libs.can_fetch():
        return _CursorStep.ADD
    return _CursorStep.NOTHING


def missing_libraries() -> str:
    """Which system libraries the Qt pip installed in this venv can't find, by what needs
    them, and how to install them; "" when none are missing, or with no ldd or Qt to check."""
    qt = _qt_folder()
    missing: dict[str, None] = {}
    lines = []
    for needs, patterns in _QT_NEEDS:
        found = dict.fromkeys(
            library
            for pattern in patterns
            for path in sorted(qt.glob(pattern))
            for library in system_libs.unresolved(path)
            if library not in missing
        )
        if found:
            lines.append(f"  {needs}: {', '.join(found)}")
            missing.update(found)
    if not missing:
        return ""
    command = system_libs.install_command(missing)
    how = f"To install them: {command}" if command else "Install them with your package manager."
    return "\n".join([f"{APP_NAME} needs system libraries that aren't installed:", *lines, how])


def _qt_folder() -> Path:
    """The folder of the Qt pip installed in this venv."""
    return Path(sysconfig.get_path("platlib", vars={"platbase": sys.prefix})) / "PySide6" / "Qt"


def main(argv: Sequence[str] | None = None) -> int:
    """The steps scripts/install.sh hands over:
    ``install-archive ARCHIVE REPO [--version VERSION] [--local COMMIT]`` installs a release,
    and ``check-packages VERSION`` and ``libraries [--check]`` look over an install of the
    release asked for, which the script then changes only where they say.

    Every release must take install-archive as it is: the newest install script hands the
    archive of any release, even an older one, to that release's own updater. The script takes
    the other two missing, as in releases from before them, for nothing to report. With
    ``MEDIA_TAGGER_INSTALL_LOG`` set, as the script sets it, pip's full output and what
    install-archive says go to the end of that file, and the terminal gets only what the user
    must see: the libraries added or missing, and what went wrong.
    """
    parser = argparse.ArgumentParser(
        prog="python -m media_tagger.update",
        description=f"Install {APP_NAME} into the venv running this, recorded so that the "
        "install can update itself.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    archive_command = commands.add_parser(
        "install-archive", help="install ARCHIVE, GitHub's archive of a release of REPO"
    )
    archive_command.add_argument("archive", type=Path)
    archive_command.add_argument("repo")
    archive_command.add_argument(
        "--version", help="ARCHIVE is the release VERSION: files that say another are refused"
    )
    archive_command.add_argument(
        "--local",
        metavar="COMMIT",
        help="ARCHIVE is a local build of a clone at COMMIT, not a release; updates still "
        "come from REPO's releases",
    )
    check_command = commands.add_parser(
        "check-packages",
        help="say what keeps the packages of this venv from being release VERSION's, and exit "
        "1 if anything does",
    )
    check_command.add_argument("version")
    libraries_command = commands.add_parser(
        "libraries",
        help="add or remove libxcb-cursor in this venv's Qt as an install does, without "
        "renewing a copy, and name the system libraries still missing",
    )
    libraries_command.add_argument(
        "--check", action="store_true", help="say what that would change, and change nothing"
    )
    clone_command = commands.add_parser(
        "install", help="install CLONE's HEAD: the step install scripts from before releases take"
    )
    clone_command.add_argument("clone", type=Path)
    args = parser.parse_args(argv)
    if args.command == "install":
        try:
            version = install_clone(args.clone)
        except UpdateError as error:
            print(f"{APP_ID}: {error}", file=sys.stderr)
            return 1
        print(f"Installed {APP_NAME} {version}")
        return 0
    if args.command == "check-packages":
        if problem := package_problem(args.version):
            print(problem)
            return 1
        return 0
    if args.command == "libraries":
        if args.check:
            lines = [xcb_cursor_change()]
        else:
            lines = [add_xcb_cursor(renew=False), missing_libraries()]
        for line in lines:
            if line:
                print(line)
        return 0
    return _install_archive_step(args)


def _install_archive_step(args: argparse.Namespace) -> int:
    log = _install_log()
    try:
        version = install_archive(
            args.archive, args.repo, version=args.version, local=args.local, log=log
        )
    except UpdateError as error:
        _say(f"{APP_ID}: {error}", log, error=True)
        return 1
    if args.local is None:
        installed = f"Installed {APP_NAME} {version} from {args.repo}"
    else:
        installed = f"Installed a local build of {APP_NAME} {version}"
    if log is None:
        print(installed)
    else:
        _note(log, installed)
    for line in (add_xcb_cursor(), missing_libraries()):
        if line:
            _say(line, log)
    return 0


def _install_log() -> Path | None:
    named = os.environ.get(INSTALL_LOG, "")
    return Path(named) if named else None


def _say(text: str, log: Path | None, *, error: bool = False) -> None:
    """Print ``text``, on stderr for an ``error``, and add it to ``log`` if there is one."""
    print(text, file=sys.stderr if error else sys.stdout)
    if log is not None:
        _note(log, text)


def _note(log: Path, text: str) -> None:
    try:
        with log.open("a", encoding="utf-8") as output:
            output.write(text + "\n")
    except OSError as error:
        print(f"{APP_ID}: couldn't add to {log}: {error}", file=sys.stderr)


def _clone_of(installation: Installation) -> Path:
    if not installation.updates_itself:
        raise UpdateError(manual_steps(installation))
    clone = installation.clone
    if clone is None:
        raise UpdateError(f"Nothing says where this {installation.method.value} is.")
    _require_work_tree(clone)
    return clone


def _blocker(clone: Path, head: str, target: str) -> str:
    """Why ``clone`` can't move from ``head`` to ``target`` without losing work, if it can't."""
    if head == target:
        return ""
    switch = f"git -C {shlex.quote(str(clone))} switch {BRANCH}"
    branch = _git(clone, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        return f"{clone} isn't on a branch. Switch it to {BRANCH} to update: {switch}"
    if branch != BRANCH:
        return f"{clone} is on {branch}, not {BRANCH}. Switch it to {BRANCH} to update: {switch}"
    if _git(clone, "status", "--porcelain", "--untracked-files=no"):
        return f"{clone} has changes that aren't committed. Commit or undo them to update."
    ahead = int(_git(clone, "rev-list", "--count", f"{target}..HEAD"))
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


def _origin_of(clone: Path) -> str:
    """The web address of the repository ``clone`` came from."""
    remote = _git(clone, "remote", "get-url", REMOTE, failure=f"{clone} has no {REMOTE}")
    address = _web_address(remote)
    if address is None:
        raise UpdateError(f"{clone} came from {remote}, which isn't a web address.")
    return address


def _web_address(address: str) -> str | None:
    """The repository ``address`` names, as a web address without credentials, if it has one:
    a clone made over SSH names GitHub in a form downloads can't use."""
    for ssh in ("git@github.com:", "ssh://git@github.com/"):
        if address.startswith(ssh):
            address = "https://github.com/" + address.removeprefix(ssh)
    url = urllib.parse.urlsplit(address)
    if url.scheme not in ("http", "https") or not url.netloc:
        return None
    return urllib.parse.urlunsplit(url._replace(netloc=url.netloc.rpartition("@")[2]))


def _unrecorded() -> str:
    record = Path(sys.prefix) / RECORD_NAME
    return f"{record} doesn't say which release of which repository this is. {_REPAIR}"


def _release_of(installation: Installation) -> tuple[str, str]:
    """The repository the user install downloads releases from, and the version it has."""
    repo, version = installation.repo, installation.version
    if repo is None or version is None:
        raise UpdateError(_unrecorded())
    return repo, version


def _check_release(installation: Installation) -> Status:
    """Ask GitHub for the newest release, against the version installed."""
    repo, current = _release_of(installation)
    _, api, slug = _github(repo)
    answer = _download(f"{api}/repos/{slug}/releases/latest", _JSON, missing=b"")
    if not answer:
        raise UpdateError(f"GitHub has no release of {slug}.")
    latest = _released_version(answer, slug)
    newer = _order(latest) > _order(current)
    return Status(installation, current, latest, installation.local or newer)


def _released_version(answer: bytes, slug: str) -> str:
    """The version GitHub's description of a release of ``slug`` names in its tag."""
    try:
        tag = json.loads(answer)["tag_name"]
    except (ValueError, KeyError, TypeError) as error:
        raise UpdateError(f"Couldn't read GitHub's description of a release: {error}") from error
    version = tag.removeprefix("v") if isinstance(tag, str) else ""
    if not (isinstance(tag, str) and tag == _tag(version) and _VERSION.fullmatch(version)):
        raise UpdateError(f"{slug}'s release “{tag}” isn't a version of {APP_NAME}.")
    return version


def _tag(version: str) -> str:
    return f"v{version}"


def _order(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _numbers(version: str) -> tuple[int, ...]:
    found = _NUMBERS.match(version)
    return _order(found.group()) if found else ()


def _version_of(files: Path, archive: Path) -> str:
    """The version of the files of ``archive``, as their package says."""
    try:
        package = (files / "src" / "media_tagger" / "__init__.py").read_text(encoding="utf-8")
    except OSError:
        package = ""
    found = _VERSION_LINE.search(package)
    if found is None or not _VERSION.fullmatch(found.group(1)):
        raise UpdateError(f"{archive.name} doesn't say which version of {APP_NAME} it holds.")
    return found.group(1)


def _github(repo: str) -> tuple[str, str, str]:
    """The web address of the GitHub repository ``repo``, its API's address and owner/name.

    github.com's API has a host of its own; GitHub Enterprise serves it under /api/v3.
    """
    url = urllib.parse.urlsplit(repo.removesuffix("/").removesuffix(".git"))
    parts = url.path.strip("/").split("/")
    host = url.netloc.rpartition("@")[2]
    if url.scheme not in ("http", "https") or not host or len(parts) < 2:
        raise UpdateError(f"{repo} isn't the web address of a GitHub repository.")
    web = f"{url.scheme}://{host}/{'/'.join(parts)}"
    if url.hostname == "github.com":
        api = "https://api.github.com"
    else:
        api = f"{url.scheme}://{host}/api/v3"
    return web, api, "/".join(parts[-2:])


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


def _unpack(archive: Path, target: Path, commit: str | None = None) -> tuple[str, Path]:
    """Unpack ``archive`` into ``target``: the commit it holds, which its comment names unless
    ``commit`` says, and its one folder."""
    try:
        with zipfile.ZipFile(archive) as files:
            if commit is None:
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


def _pip_install(source: Path, *, quiet: bool, log: Path | None = None) -> None:
    """Install ``source`` into this venv with pip, below Qt 6.12.

    pip keeps no cache of what it downloads, Qt's few hundred MB among it, unless PIP_CACHE_DIR
    names one. Its output goes to the terminal; with ``quiet``, into the error message alone;
    with ``log``, verbose, to the end of that file, and the error message takes its last lines.
    """
    command = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input"]
    if not os.environ.get("PIP_CACHE_DIR"):
        command.append("--no-cache-dir")
    if log is not None:
        command.append("--verbose")
    command += [_QT_REQUIREMENT, str(source)]
    env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    if log is not None:
        _pip_into(log, command, env)
        return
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


def _pip_into(log: Path, command: list[str], env: dict[str, str]) -> None:
    """Run pip's ``command`` with its output at the end of ``log``, as it goes, so that a pip
    stopped halfway leaves what it said; if it fails, say why with its last lines there."""
    try:
        with log.open("ab") as output:
            start = output.tell()
            try:
                result = subprocess.run(
                    command, env=env, stdout=output, stderr=subprocess.STDOUT, check=False
                )
            except OSError as error:
                raise UpdateError(f"Couldn't run pip: {error}") from error
        if result.returncode == 0:
            return
        with log.open("rb") as written:
            written.seek(start)
            said = written.read().decode("utf-8", "replace")
    except OSError as error:
        raise UpdateError(f"Couldn't write pip's output to {log}: {error}") from error
    raise UpdateError(f"pip couldn't install {APP_NAME}: {_tail(said)}")


def _last_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1].removeprefix("fatal: ").removeprefix("error: ") if lines else ""


def _tail(output: str) -> str:
    lines = [line.rstrip() for line in output.splitlines() if line.strip()]
    return "\n".join(lines[-_TAIL_LINES:])


if __name__ == "__main__":
    raise SystemExit(main())
