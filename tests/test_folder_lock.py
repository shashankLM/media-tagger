"""The folder lock: one editing window per folder, across windows and processes."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from media_tagger.core import paths
from media_tagger.ui.folder_lock import FolderLock

SRC = Path(__file__).resolve().parents[1] / "src"

HOLDER = """
import sys, time
from pathlib import Path
from media_tagger.ui.folder_lock import FolderLock
lock = FolderLock.acquire(Path(sys.argv[1]))
print("locked" if lock else "busy", flush=True)
time.sleep(60)
"""


def test_a_folder_locks_once_until_released(tmp_path: Path) -> None:
    first = FolderLock.acquire(tmp_path)
    assert first is not None
    assert FolderLock.acquire(tmp_path) is None
    first.release()
    first.release()
    again = FolderLock.acquire(tmp_path)
    assert again is not None
    again.release()


def test_folders_lock_separately(tmp_path: Path) -> None:
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    a, b = FolderLock.acquire(tmp_path / "a"), FolderLock.acquire(tmp_path / "b")
    assert a is not None and b is not None
    a.release()
    b.release()


def test_the_lock_file_stays_out_of_the_media_folder(tmp_path: Path) -> None:
    lock = FolderLock.acquire(tmp_path)
    assert lock is not None
    assert list(tmp_path.iterdir()) == []
    assert [path.name for path in paths.runtime_dir().iterdir()] == [
        f"{paths.folder_key(tmp_path)}.lock"
    ]
    lock.release()


def test_another_process_holds_the_lock_until_it_dies(tmp_path: Path) -> None:
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(tmp_path)],
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, "PYTHONPATH": str(SRC)},
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline().strip() == "locked"
        assert FolderLock.acquire(tmp_path) is None
    finally:
        holder.kill()
        holder.wait(timeout=10)
    lock = FolderLock.acquire(tmp_path)
    assert lock is not None
    lock.release()
