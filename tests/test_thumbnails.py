from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage
from pytestqt.qtbot import QtBot

from media_tagger.core.media import MediaItem, scan
from media_tagger.media import thumbnails
from media_tagger.media.thumbnails import THUMB_SIZE, ThumbnailCache

pytestmark = pytest.mark.gui


def _thumbnail(qtbot: QtBot, cache: ThumbnailCache, item: MediaItem) -> QImage | None:
    with qtbot.waitSignal(cache.changed, timeout=10_000):
        assert cache.get(item) is None
    return cache.get(item)


def _picture(path: Path, width: int, height: int, *, transparent: bool = False) -> None:
    image_format = QImage.Format.Format_ARGB32 if transparent else QImage.Format.Format_RGB32
    image = QImage(width, height, image_format)
    image.fill(QColor(0, 128, 255, 100 if transparent else 255))
    assert image.save(str(path))


def test_an_image_thumbnail_fits_the_size_and_is_kept_on_disk(qtbot: QtBot, tmp_path: Path) -> None:
    _picture(tmp_path / "wide.png", 1000, 500)
    (item,) = scan(tmp_path)
    cache = ThumbnailCache()
    thumb = _thumbnail(qtbot, cache, item)
    assert thumb is not None
    assert (thumb.width(), thumb.height()) == (THUMB_SIZE, THUMB_SIZE // 2)
    assert thumbnails.disk_path(item).is_file()
    cache.shutdown()


@pytest.mark.parametrize("transparent", [False, True], ids=["opaque", "transparent"])
def test_a_fresh_cache_reads_thumbnails_back_from_disk(
    qtbot: QtBot, tmp_path: Path, transparent: bool
) -> None:
    _picture(tmp_path / "a.png", 600, 600, transparent=transparent)
    (item,) = scan(tmp_path)
    first = ThumbnailCache()
    _thumbnail(qtbot, first, item)
    first.shutdown()
    item.path.unlink()

    second = ThumbnailCache()
    thumb = _thumbnail(qtbot, second, item)
    assert thumb is not None
    assert thumb.hasAlphaChannel() == transparent
    assert second.failure(item) is None
    second.shutdown()


def test_small_images_are_not_enlarged(qtbot: QtBot, tmp_path: Path) -> None:
    _picture(tmp_path / "tiny.png", 20, 10)
    (item,) = scan(tmp_path)
    cache = ThumbnailCache()
    thumb = _thumbnail(qtbot, cache, item)
    assert thumb is not None
    assert (thumb.width(), thumb.height()) == (20, 10)
    cache.shutdown()


def test_a_broken_file_is_remembered_as_failed(qtbot: QtBot, tmp_path: Path) -> None:
    (tmp_path / "broken.jpg").write_bytes(b"nope")
    (item,) = scan(tmp_path)
    cache = ThumbnailCache()
    assert _thumbnail(qtbot, cache, item) is None
    assert cache.failure(item)
    cache.shutdown()


@pytest.mark.video
def test_a_video_thumbnail_comes_from_ffmpeg(
    qtbot: QtBot, tmp_path: Path, numbered_clip: Path
) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(numbered_clip.read_bytes())
    (item,) = scan(tmp_path)
    cache = ThumbnailCache()
    thumb = _thumbnail(qtbot, cache, item)
    assert thumb is not None
    assert thumb.width() == THUMB_SIZE
    cache.shutdown()
