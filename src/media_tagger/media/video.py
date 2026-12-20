"""Video playback through QtMultimedia, with exact frame stepping.

Frames arrive from a QVideoSink as QImages and the canvas paints them itself, so zoom, pan
and the tag overlay behave exactly as they do for still images.

**Exact stepping.** A paused seek shows the frame on screen at the target time, and a frame
still counts as on screen at the instant it ends. Aiming a step at the next frame's start
therefore lands on the current frame again whenever that start is a whole millisecond
(every third frame at 30 fps). A step aims at the middle of the neighbouring frame instead.
tests/test_video.py checks this against a clip whose frames carry their own numbers.

**Open GOPs.** In some files (MPEG-4 Part 2 with B-frames, x264 ``--open-gop``, HEVC with CRA
frames) the few frames shown just before a keyframe are decoded after it and lean on the
previous group of pictures. A seek between them starts decoding at the keyframe and shows
the keyframe instead, so no seek can show those frames; only playback does. A step that
lands back where it started is retried further out, doubling the distance each time: the
unreachable frames are skipped, and stepping never gets stuck on them.

**Held keys.** A seek is answered by a frame some milliseconds later. Steps asked for in the
meantime are added up and sent as one seek when that frame arrives, so a held arrow key
moves as fast as frames decode without building a backlog.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import (
    QAudioOutput,
    QMediaMetaData,
    QMediaPlayer,
    QVideoFrame,
    QVideoSink,
)

#: A seek whose frame never comes (a damaged file) must not leave stepping stuck.
SEEK_TIMEOUT_MS = 2000
FALLBACK_FRAME_US = 1_000_000 / 30
#: A retry doubles the distance, so 8 reach 255 frames: past any sane keyframe interval.
MAX_STEP_RETRIES = 8

_State = QMediaPlayer.PlaybackState
_Status = QMediaPlayer.MediaStatus
_READY = frozenset({_Status.LoadedMedia, _Status.BufferingMedia, _Status.BufferedMedia})


@dataclass(slots=True)
class _Step:
    origin_us: int
    target_us: float
    length_us: float
    direction: int
    retries: int = 0


class VideoPlayer(QObject):
    frame_ready = Signal(QImage)
    #: Milliseconds, forwarded straight from QMediaPlayer, whose type they must match.
    position_changed = Signal("qlonglong")
    duration_changed = Signal("qlonglong")
    playing_changed = Signal(bool)
    rate_changed = Signal(float)
    #: Once per loaded file, when its duration and frame rate are known.
    media_ready = Signal()
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._sink = QVideoSink(self)
        self._player.setAudioOutput(self._audio)
        self._player.setVideoSink(self._sink)
        self._seek_timer = QTimer(self)
        self._seek_timer.setSingleShot(True)
        self._seek_timer.setInterval(SEEK_TIMEOUT_MS)
        self._seek_timer.timeout.connect(self._abandon_seek)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._player.positionChanged.connect(self.position_changed)
        self._player.durationChanged.connect(self.duration_changed)
        self._player.playbackRateChanged.connect(self.rate_changed)
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)
        self._source: Path | None = None
        self._ready_sent = False
        self._reset_frame_state()

    @property
    def source(self) -> Path | None:
        return self._source

    @property
    def is_playing(self) -> bool:
        return self._player.playbackState() == _State.PlayingState

    @property
    def duration(self) -> int:
        """Milliseconds."""
        return self._player.duration()

    @property
    def position(self) -> int:
        """Milliseconds."""
        return self._player.position()

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def frame_index(self) -> int:
        """Number of the frame on screen, from 0; -1 before the first frame arrives."""
        if self._frame_start < 0 or self._fps <= 0:
            return -1
        return round(self._frame_start * self._fps / 1_000_000)

    @property
    def frame_count(self) -> int:
        return round(self.duration * self._fps / 1000) if self._fps > 0 else 0

    @property
    def rate(self) -> float:
        return self._player.playbackRate()

    @property
    def muted(self) -> bool:
        return self._audio.isMuted()

    @property
    def looping(self) -> bool:
        return self._player.loops() == QMediaPlayer.Loops.Infinite

    def load(self, path: Path, *, autoplay: bool = False) -> None:
        self._reset_frame_state()
        self._source = path
        self._ready_sent = False
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        if autoplay:
            self._player.play()
        else:
            self._player.pause()

    def unload(self) -> None:
        self._reset_frame_state()
        self._source = None
        self._player.stop()
        self._player.setSource(QUrl())

    def play(self) -> None:
        if self._source is None:
            return
        self._pending_steps = 0
        self._step = None
        if self._player.mediaStatus() == _Status.EndOfMedia:
            self._player.setPosition(0)
        self._player.play()

    def pause(self) -> None:
        if self._source is not None:
            self._player.pause()

    def toggle_playing(self) -> None:
        if self.is_playing:
            self.pause()
        else:
            self.play()

    def seek(self, ms: int) -> None:
        if self._source is None:
            return
        self._pending_steps = 0
        self._step = None
        self._pause_if_stopped()
        self._player.setPosition(self._clamp(ms))

    def seek_by(self, delta_ms: int) -> None:
        self.seek(self.position + delta_ms)

    def step(self, frames: int) -> None:
        """Move ``frames`` frames forward (or back, when negative), pausing first."""
        if self._source is None or frames == 0:
            return
        if self.is_playing:
            self._player.pause()
        self._pause_if_stopped()
        self._pending_steps += frames
        if not self._seeking:
            self._send_step()

    def set_rate(self, rate: float) -> None:
        self._player.setPlaybackRate(rate)

    def set_looping(self, looping: bool) -> None:
        self._player.setLoops(QMediaPlayer.Loops.Infinite if looping else QMediaPlayer.Loops.Once)

    def set_muted(self, muted: bool) -> None:
        self._audio.setMuted(muted)

    def set_volume(self, volume: float) -> None:
        self._audio.setVolume(max(0.0, min(volume, 1.0)))

    def _reset_frame_state(self) -> None:
        self._frame_start = self._frame_end = -1
        self._fps = 0.0
        self._pending_steps = 0
        self._step: _Step | None = None
        self._seeking = False
        self._seek_timer.stop()

    def _pause_if_stopped(self) -> None:
        # A stopped player ignores seeks until it is paused or played.
        if self._player.playbackState() == _State.StoppedState:
            self._player.pause()

    def _clamp(self, ms: int) -> int:
        duration = self.duration
        return max(0, min(ms, duration - 1)) if duration > 0 else max(0, ms)

    def _send_step(self) -> None:
        if self._frame_start < 0:
            return  # kept pending: the first frame will send it
        frames, self._pending_steps = self._pending_steps, 0
        length = self._frame_end - self._frame_start
        if length <= 0:
            length = 1_000_000 / self._fps if self._fps > 0 else FALLBACK_FRAME_US
        if frames > 0:
            target_us = self._frame_end + (frames - 1) * length + length / 2
        else:
            target_us = self._frame_start + (frames + 1) * length - length / 2
        self._step = _Step(self._frame_start, target_us, length, 1 if frames > 0 else -1)
        self._seek_us(target_us)

    def _retry_step(self) -> bool:
        """Seek again, further out, if the step left the frame on screen where it was."""
        step = self._step
        if step is None or (self._frame_start - step.origin_us) * step.direction > 0:
            return False
        if step.retries >= MAX_STEP_RETRIES:
            return False
        step.retries += 1
        target_us = step.target_us + step.direction * (2**step.retries - 1) * step.length_us
        if not 0 <= target_us < self.duration * 1000:
            return False
        self._seek_us(target_us)
        return True

    def _seek_us(self, target_us: float) -> None:
        self._seeking = True
        self._seek_timer.start()
        self._player.setPosition(self._clamp(math.floor(target_us / 1000)))

    def _abandon_seek(self) -> None:
        self._seeking = False
        self._step = None
        self._pending_steps = 0

    def _on_frame(self, frame: QVideoFrame) -> None:
        if not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        self._frame_start, self._frame_end = frame.startTime(), frame.endTime()
        if self._fps <= 0 and self._frame_end > self._frame_start:
            self._fps = 1_000_000 / (self._frame_end - self._frame_start)
        self.frame_ready.emit(image)
        if self._seeking and self._retry_step():
            return
        self._step = None
        self._seeking = False
        self._seek_timer.stop()
        if self._pending_steps:
            self._send_step()

    def _on_state(self, state: QMediaPlayer.PlaybackState) -> None:
        self.playing_changed.emit(state == _State.PlayingState)

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status not in _READY or self._ready_sent:
            return
        self._ready_sent = True
        rate = self._player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
        if isinstance(rate, int | float) and rate > 0:
            self._fps = float(rate)
        self.media_ready.emit()

    def _on_error(self, error: QMediaPlayer.Error, message: str) -> None:
        if error != QMediaPlayer.Error.NoError:
            self.failed.emit(message or "This video can't be played.")
