"""Atomic writes: the old file or the new, never half, with a plain write's permissions."""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest

from media_tagger.core.atomic import write_text_atomic


@pytest.fixture
def umask_027() -> Iterator[None]:
    old = os.umask(0o027)
    try:
        yield
    finally:
        os.umask(old)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.mark.usefixtures("umask_027")
def test_a_new_file_gets_the_umask_like_any_other_file(tmp_path: Path) -> None:
    path = tmp_path / "tagset.json"
    write_text_atomic(path, "{}")
    assert path.read_text(encoding="utf-8") == "{}"
    assert _mode(path) == 0o640


@pytest.mark.usefixtures("umask_027")
def test_an_existing_file_keeps_its_mode(tmp_path: Path) -> None:
    path = tmp_path / "tagset.json"
    path.write_text("old", encoding="utf-8")
    path.chmod(0o664)
    write_text_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "new"
    assert _mode(path) == 0o664


def test_a_failed_write_leaves_the_old_file_and_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "tagset.json"
    path.write_text("old", encoding="utf-8")

    def broken_disk(fd: int) -> None:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(os, "fsync", broken_disk)
    with pytest.raises(OSError):
        write_text_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "old"
    assert [child.name for child in tmp_path.iterdir()] == ["tagset.json"]
