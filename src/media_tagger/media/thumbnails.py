"""Thumbnails for the library list, cached in memory and on disk.

A disk entry is named after the file's path, size and modification time, so an edited file
gets a fresh thumbnail and nothing ever needs invalidating. Entries are written as JPEG, or
PNG when the picture has transparency, and read back by content.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QImageReader

from media_tagger.core import paths
from media_tagger.core.media import MediaItem, MediaKind
from media_tagger.media import ffmpeg
from media_tagger.media.jobs import JobFailed, JobQueue
from media_tagger.media.lru import LruCache

log = logging.getLogger(__name__)

THUMB_SIZE = 256
FORMAT_VERSION = 1
MEMORY_BUDGET = 96 * 1024 * 1024
#: Where in a video its thumbnail is taken: past the black frame many clips open on.
VIDEO_THUMB_AT = 1.0


def disk_path(item: MediaItem) -> Path:
    key = f"{FORMAT_VERSION}\0{THUMB_SIZE}\0{item.path}\0{item.size}\0{item.mtime!r}"
    digest = hashlib.sha1(key.encode("utf-8", "surrogateescape"), usedforsecurity=False).hexdigest()
    return paths.cache_dir() / "thumbs" / digest[:2] / f"{digest}.thumb"


def make_thumbnail(item: MediaItem) -> QImage | JobFailed:
    cached = disk_path(item)
    if cached.is_file():
        image = QImage(str(cached))
        if not image.isNull():
            return image
    rendered = _render_video(item) if item.kind is MediaKind.VIDEO else _render_image(item)
    if isinstance(rendered, QImage):
        _store(rendered, cached)
    return rendered


def _render_image(item: MediaItem) -> QImage | JobFailed:
    reader = QImageReader(str(item.path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > THUMB_SIZE:
        reader.setScaledSize(
            size.scaled(THUMB_SIZE, THUMB_SIZE, Qt.AspectRatioMode.KeepAspectRatio)
        )
    image = reader.read()
    if image.isNull():
        return JobFailed(reader.errorString())
    if max(image.width(), image.height()) > THUMB_SIZE:
        image = image.scaled(
            THUMB_SIZE,
            THUMB_SIZE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    return image


def _render_video(item: MediaItem) -> QImage | JobFailed:
    if ffmpeg.find_tool("ffmpeg") is None:
        return JobFailed("Video thumbnails need ffmpeg, which isn't installed.")
    data = ffmpeg.grab_frame(item.path, VIDEO_THUMB_AT, THUMB_SIZE)
    if data is None:
        return JobFailed("ffmpeg couldn't read a frame from this video.")
    image = QImage.fromData(data, "JPG")
    return JobFailed("ffmpeg returned an unreadable frame.") if image.isNull() else image


def _store(image: QImage, target: Path) -> None:
    file_format = "PNG" if image.hasAlphaChannel() else "JPG"
    temp = target.with_name(f".{target.name}.{os.getpid()}.{threading.get_ident()}")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if image.save(str(temp), file_format, 85):
            temp.replace(target)
    except OSError as error:
        log.debug("couldn't cache a thumbnail at %s: %s", target, error)
    finally:
        temp.unlink(missing_ok=True)


class ThumbnailCache(QObject):
    """Thumbnails by media item; ``changed(path)`` fires when one is ready or has failed."""

    changed = Signal(str)

    def __init__(self, parent: QObject | None = None, *, threads: int | None = None) -> None:
        super().__init__(parent)
        self._memory: LruCache[MediaItem, QImage] = LruCache(MEMORY_BUDGET, QImage.sizeInBytes)
        self._failed: dict[MediaItem, str] = {}
        workers = threads or max(2, min(4, (os.cpu_count() or 2) // 2))
        self._jobs = JobQueue(
            make_thumbnail, self._finished, threads=workers, background_limit=256, parent=self
        )

    def get(self, item: MediaItem) -> QImage | None:
        """The thumbnail if it is ready; otherwise None, and ``changed`` follows."""
        image = self._memory.get(item)
        if image is None and item not in self._failed:
            self._jobs.submit(item)
        return image

    def failure(self, item: MediaItem) -> str | None:
        return self._failed.get(item)

    def retry_failed(self) -> None:
        self._failed.clear()

    def shutdown(self) -> None:
        self._jobs.shutdown()

    def _finished(self, item: MediaItem, result: QImage | JobFailed) -> None:
        if isinstance(result, JobFailed):
            self._failed[item] = result.message
        else:
            self._memory.put(item, result)
        self.changed.emit(str(item.path))
