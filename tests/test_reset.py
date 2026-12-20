"""A reset removes the settings and the cache, and never tags or the folder locks."""

from __future__ import annotations

from pathlib import Path

import pytest

from media_tagger.core import paths, reset
from media_tagger.core.defaults import DEFAULT_TAGSET_FILE
from media_tagger.core.workspace import fallback_root


def _write(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def test_the_settings_go_with_the_default_tag_set() -> None:
    _write(paths.config_dir() / "settings.ini", 10)
    _write(paths.config_dir() / DEFAULT_TAGSET_FILE, 20)
    part = reset.settings()
    assert part.size() == 30
    part.remove()
    assert not paths.config_dir().exists()


def test_the_cache_goes_but_the_locks_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    thumb = _write(paths.cache_dir() / "thumbs" / "ab" / "abcd.thumb", 100)
    arrow = _write(paths.cache_dir() / "theme" / "chevron-down.png", 28)
    lock = _write(paths.runtime_dir() / "0123456789abcdef.lock", 5)
    part = reset.cache()
    assert part.size() == 128
    part.remove()
    assert not thumb.exists() and not arrow.exists()
    assert lock.is_file()


def test_tags_kept_for_read_only_folders_stay() -> None:
    tags = _write(fallback_root() / "0123456789abcdef" / "tags.jsonl", 40)
    _write(paths.config_dir() / "settings.ini", 10)
    _write(paths.cache_dir() / "thumbs" / "ab" / "abcd.thumb", 100)
    for part in (reset.settings(), reset.cache()):
        part.remove()
    assert tags.is_file()


def test_nothing_to_remove_is_fine() -> None:
    for part in (reset.settings(), reset.cache()):
        assert part.size() == 0
        part.remove()
