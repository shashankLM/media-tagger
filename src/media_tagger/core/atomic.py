"""Durable writes.

A tag set half-written by a crash or a full disk is unreadable, and that is exactly the
moment losing it hurts most, so whole-file writes go through a temp file, fsync and rename.
Log lines are appended and fsynced; a torn final line is the reader's job to tolerate.
"""

from __future__ import annotations

import contextlib
import os
import stat
import uuid
from collections.abc import Iterable
from pathlib import Path


def write_text_atomic(path: Path, text: str) -> None:
    """Replace ``path`` with ``text``, keeping the permissions a plain write would give.

    An existing file keeps its mode and a new one gets 0o666 less the umask, as for any
    other file. mkstemp's 0o600 would lock others out of a folder that people share.
    """
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            with contextlib.suppress(FileNotFoundError):
                os.fchmod(handle.fileno(), stat.S_IMODE(path.stat().st_mode))
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    _fsync_directory(path.parent)


def append_lines(path: Path, lines: Iterable[str]) -> None:
    """Append ``lines`` (each without a newline) with a single fsync."""
    payload = "".join(f"{line}\n" for line in lines)
    if not payload:
        return
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())


def _fsync_directory(directory: Path) -> None:
    # Makes the rename itself durable. Some filesystems refuse to open a directory; the
    # file's own fsync has already happened, so that is no reason to fail the write.
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    with contextlib.suppress(OSError):
        os.fsync(fd)
    os.close(fd)
