"""One editing window per folder.

Each change appends a file's whole tag state as the editing window holds it in memory, and
a tag-set save rewrites the whole set, so two windows editing one folder silently undo each
other's work. The window that opens a folder first locks it; any other window, in this
process or another, gets the folder read-only until it reloads after the first lets go.

The lock file lives in the runtime folder, never beside the media, so viewing still leaves
nothing there. On Linux QLockFile also holds flock(2) on it: a live holder is never taken
for a dead one, while the lock of a crashed window is found stale and taken over.

The lock covers one machine; two computers editing over a network share aren't stopped.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLockFile

from media_tagger.core import paths


class FolderLock:
    """The editing lock on one folder, held until ``release``."""

    def __init__(self, root: Path, lock: QLockFile) -> None:
        self.root = root
        self._lock = lock

    @classmethod
    def acquire(cls, root: Path) -> FolderLock | None:
        """The lock on ``root``, or None while another window has it.

        Raises OSError when the lock file can't be made.
        """
        root = root.resolve()
        folder = paths.runtime_dir()
        folder.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(folder / f"{paths.folder_key(root)}.lock"))
        # Held for as long as the folder is open, so never stale by age: only a dead
        # holder makes it stale.
        lock.setStaleLockTime(0)
        if lock.tryLock(0):
            return cls(root, lock)
        if lock.error() == QLockFile.LockError.LockFailedError:
            return None
        raise OSError(f"couldn't make a lock file in {folder}")

    def release(self) -> None:
        """Let another window edit the folder. Safe to call more than once."""
        self._lock.unlock()
