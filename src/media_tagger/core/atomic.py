"""Durable writes.

A tag set half-written by a crash or a full disk is unreadable, and that is exactly the
moment losing it hurts most, so whole-file writes go through a temp file, fsync and rename.
Log lines are appended and fsynced; a torn final line is the reader's job to tolerate.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Iterable
from pathlib import Path


def write_text_atomic(path: Path, text: str) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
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
