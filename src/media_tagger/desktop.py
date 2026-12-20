"""Putting Media Tagger in the desktop's app menu, for the current user.

``media-tagger --install-desktop`` writes a menu entry and the icon under
``$XDG_DATA_HOME`` (usually ``~/.local/share``), pointing at the command that ran it;
``--uninstall-desktop`` takes them out again. The .deb renders its system-wide entry from
the same template through ``desktop_entry``.
"""

from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from media_tagger import APP_ID
from media_tagger.core import paths
from media_tagger.core.atomic import write_text_atomic

log = logging.getLogger(__name__)

RESOURCES = Path(__file__).with_name("resources")
ICON = RESOURCES / f"{APP_ID}.svg"
TEMPLATE = RESOURCES / f"{APP_ID}.desktop"

#: What file managers offer to open with Media Tagger: every type the scanner reads.
MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".mp4": "video/mp4",
    ".m4v": "video/x-m4v",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".avi": "video/x-msvideo",
    ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg",
    ".ts": "video/mp2t",
    ".mts": "video/mp2t",
    ".m2ts": "video/mp2t",
    ".wmv": "video/x-ms-wmv",
    ".flv": "video/x-flv",
    ".3gp": "video/3gpp",
}

# Characters that make an Exec argument need quotes, per the Desktop Entry spec.
_RESERVED = frozenset(" \t\n\"'\\><~|&;$*?#()`")
_ESCAPED_IN_QUOTES = frozenset('"`$\\')
_REFRESH_TIMEOUT_S = 30


def launch_command() -> list[str]:
    """How the menu entry starts this installation, as absolute paths.

    In order: ``$MEDIA_TAGGER_EXEC`` (the path of the checkout's bin/ launcher, or the
    command line main.py passes), the ``media-tagger`` script beside this Python (pip, venv
    or conda), one on ``PATH``, and last this Python running the package.
    """
    override = os.environ.get("MEDIA_TAGGER_EXEC", "")
    if override:
        return [override] if Path(override).is_file() else shlex.split(override)
    beside = Path(sys.executable).with_name(APP_ID)
    if beside.is_file() and os.access(beside, os.X_OK):
        return [str(beside)]
    found = shutil.which(APP_ID)
    if found:
        return [str(Path(found).absolute())]
    return [sys.executable, "-m", "media_tagger"]


def desktop_entry(command: Sequence[str]) -> str:
    """The menu entry's text, for an entry that opens files with ``command``."""
    exec_line = " ".join(_exec_argument(argument) for argument in command)
    mime_types = "".join(f"{mime};" for mime in dict.fromkeys(MIME_TYPES.values()))
    template = TEMPLATE.read_text(encoding="utf-8")
    return template.replace("@EXEC@", exec_line).replace("@MIME_TYPES@", mime_types)


def install() -> list[Path]:
    """Write this user's menu entry and icon; returns the files written."""
    entry, icon = installed_files()
    for path in (entry, icon):
        path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(entry, desktop_entry(launch_command()))
    write_text_atomic(icon, ICON.read_text(encoding="utf-8"))
    _refresh_mime_cache(entry.parent)
    return [entry, icon]


def uninstall() -> list[Path]:
    """Remove this user's menu entry and icon; returns the files that were there."""
    entry, icon = installed_files()
    removed = [path for path in (entry, icon) if path.is_file()]
    for path in removed:
        path.unlink()
    if entry in removed:
        _refresh_mime_cache(entry.parent)
    return removed


def installed_files() -> tuple[Path, Path]:
    """Where ``install`` puts the menu entry and the icon."""
    data = paths.data_home()
    return (
        data / "applications" / f"{APP_ID}.desktop",
        data / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg",
    )


def _exec_argument(argument: str) -> str:
    """``argument`` as one word of an Exec value, quoted and escaped as the spec asks."""
    word = argument.replace("%", "%%")
    if any(char in _RESERVED for char in word):
        word = '"' + "".join(f"\\{c}" if c in _ESCAPED_IN_QUOTES else c for c in word) + '"'
    # Exec is also a string value, whose own backslash escapes are undone before quoting.
    return word.replace("\\", "\\\\")


def _refresh_mime_cache(applications: Path) -> None:
    """Rebuild the folder's MIME cache so "Open with" lists the app straight away."""
    tool = shutil.which("update-desktop-database")
    if tool is None:
        return
    try:
        result = subprocess.run(
            [tool, "-q", str(applications)],
            capture_output=True,
            text=True,
            check=False,
            timeout=_REFRESH_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        log.warning("couldn't run update-desktop-database: %s", error)
        return
    if result.returncode != 0:
        log.warning("update-desktop-database failed: %s", result.stderr.strip())
