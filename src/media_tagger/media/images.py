"""Full-size images, decoded off the GUI thread and kept within a memory budget."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage, QImageReader

from media_tagger.media.jobs import JobFailed, JobQueue
from media_tagger.media.lru import LruCache

MEMORY_BUDGET = 512 * 1024 * 1024
#: Qt refuses to decode an image needing more memory than this. Its own default, 256 MB,
#: turns away an ordinary 64-megapixel photo.
ALLOCATION_LIMIT_MB = 1024


def decode(path: str) -> QImage | JobFailed:
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        return JobFailed(reader.errorString())
    return image


class ImageLoader(QObject):
    loaded = Signal(str, QImage)
    failed = Signal(str, str)

    def __init__(self, parent: QObject | None = None, *, budget: int = MEMORY_BUDGET) -> None:
        super().__init__(parent)
        if QImageReader.allocationLimit() < ALLOCATION_LIMIT_MB:
            QImageReader.setAllocationLimit(ALLOCATION_LIMIT_MB)
        self._cache: LruCache[str, QImage] = LruCache(budget, QImage.sizeInBytes)
        self._jobs = JobQueue(
            decode, self._finished, threads=2, urgent_limit=1, background_limit=4, parent=self
        )

    def request(self, path: str) -> QImage | None:
        """The image if it is in memory; otherwise None, and ``loaded`` or ``failed`` follows."""
        image = self._cache.get(path)
        if image is None:
            self._jobs.submit(path, urgent=True)
        return image

    def prefetch(self, paths: Sequence[str]) -> None:
        """Decode ``paths`` in the background, most wanted first."""
        for path in reversed(paths):
            if path not in self._cache:
                self._jobs.submit(path)

    def forget(self, path: str) -> None:
        self._cache.discard(path)

    def clear(self) -> None:
        """Drop every decoded image, as when files may have changed on disk."""
        self._cache.clear()

    def shutdown(self) -> None:
        self._jobs.shutdown()

    def _finished(self, path: str, result: QImage | JobFailed) -> None:
        if isinstance(result, JobFailed):
            self.failed.emit(path, result.message or "This image couldn't be read.")
            return
        self._cache.put(path, result)
        self.loaded.emit(path, result)
