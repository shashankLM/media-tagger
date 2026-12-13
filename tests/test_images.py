from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage
from pytestqt.qtbot import QtBot

from media_tagger.media.images import ImageLoader

pytestmark = pytest.mark.gui


def _png(path: Path, width: int = 40, height: int = 30) -> str:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    assert image.save(str(path))
    return str(path)


def test_an_image_loads_in_the_background_then_comes_from_memory(
    qtbot: QtBot, tmp_path: Path
) -> None:
    path = _png(tmp_path / "a.png")
    loader = ImageLoader()
    with qtbot.waitSignal(loader.loaded) as blocker:
        assert loader.request(path) is None
    loaded_path, image = blocker.args
    assert loaded_path == path
    assert (image.width(), image.height()) == (40, 30)
    cached = loader.request(path)
    assert cached is not None
    assert cached.size() == image.size()
    loader.shutdown()


def test_an_unreadable_file_reports_why(qtbot: QtBot, tmp_path: Path) -> None:
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"not a png")
    loader = ImageLoader()
    with qtbot.waitSignal(loader.failed) as blocker:
        loader.request(str(broken))
    failed_path, message = blocker.args
    assert failed_path == str(broken)
    assert message
    loader.shutdown()


def test_prefetched_images_are_then_served_from_memory(qtbot: QtBot, tmp_path: Path) -> None:
    paths = [_png(tmp_path / f"{n}.png") for n in range(3)]
    loader = ImageLoader()
    loaded: list[str] = []
    loader.loaded.connect(lambda path, image: loaded.append(path))
    loader.prefetch(paths)
    qtbot.waitUntil(lambda: len(loaded) == 3)
    assert all(loader.request(path) is not None for path in paths)
    loader.shutdown()
