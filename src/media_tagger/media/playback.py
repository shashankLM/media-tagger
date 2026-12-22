"""The window's video player, or a stand-in for it where Qt Multimedia can't load.

Qt Multimedia links system libraries that a desktop may lack: Qt 6.12's links libva, which
default Ubuntu desktops don't ship. Without them it can't be imported, yet the app must still
open and show pictures, and a video then says which library to install.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from media_tagger.core.system_libs import install_command, missing_library

if TYPE_CHECKING:
    from media_tagger.media.video import VideoPlayer

log = logging.getLogger(__name__)


def make_player(parent: QObject | None = None) -> VideoPlayer | NoVideoPlayer:
    """A VideoPlayer, or a NoVideoPlayer where Qt Multimedia can't be imported."""
    try:
        from media_tagger.media.video import VideoPlayer
    except ImportError as error:
        log.warning("Videos can't play, as Qt Multimedia didn't load: %s", error)
        return NoVideoPlayer(_why_videos_cant_play(str(error)), parent)
    return VideoPlayer(parent)


def _why_videos_cant_play(error: str) -> str:
    library = missing_library(error)
    if library is None:
        return f"Videos can't play: Qt Multimedia didn't load ({error})."
    command = install_command([library])
    how = f"Install it with {command}" if command else "Install the package that has it"
    return f"Videos need {library}, which isn't installed. {how}, then start Media Tagger again."


class NoVideoPlayer(QObject):
    """Answers as a VideoPlayer with nothing loaded does; every file it loads fails, saying why."""

    frame_ready = Signal(QImage)
    position_changed = Signal("qlonglong")
    duration_changed = Signal("qlonglong")
    playing_changed = Signal(bool)
    rate_changed = Signal(float)
    media_ready = Signal()
    failed = Signal(str)

    is_playing = False
    duration = position = frame_count = 0
    fps = 0.0
    frame_index = -1

    def __init__(self, reason: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._reason = reason
        self._source: Path | None = None
        self._rate = 1.0
        self._muted = self._looping = False

    @property
    def source(self) -> Path | None:
        return self._source

    @property
    def rate(self) -> float:
        return self._rate

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def looping(self) -> bool:
        return self._looping

    def load(self, path: Path, *, autoplay: bool = False) -> None:
        self._source = path
        self.failed.emit(self._reason)

    def unload(self) -> None:
        self._source = None

    def set_rate(self, rate: float) -> None:
        if rate != self._rate:
            self._rate = rate
            self.rate_changed.emit(rate)

    def set_looping(self, looping: bool) -> None:
        self._looping = looping

    def set_muted(self, muted: bool) -> None:
        self._muted = muted

    def set_volume(self, volume: float) -> None:
        pass

    def play(self) -> None:
        pass

    def pause(self) -> None:
        pass

    def toggle_playing(self) -> None:
        pass

    def seek(self, ms: int) -> None:
        pass

    def seek_by(self, delta_ms: int) -> None:
        pass

    def step(self, frames: int) -> None:
        pass
