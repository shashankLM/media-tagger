"""Frame stepping checked against a clip whose frames show their own numbers."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import clips
import pytest
from PySide6.QtGui import QImage
from pytestqt.qtbot import QtBot

from media_tagger.media.video import VideoPlayer

pytestmark = [pytest.mark.gui, pytest.mark.video]


@dataclass
class Rig:
    qtbot: QtBot
    player: VideoPlayer
    shown: list[int] = field(default_factory=list)

    def on_screen(self, number: int) -> None:
        """Wait until frame ``number`` is both displayed and reported."""
        self.qtbot.waitUntil(
            lambda: (
                bool(self.shown) and self.shown[-1] == number and self.player.frame_index == number
            ),
            timeout=5000,
        )


def _rig(qtbot: QtBot, clip: Path) -> Iterator[Rig]:
    player = VideoPlayer()
    rig = Rig(qtbot, player)

    def record(image: QImage) -> None:
        rig.shown.append(clips.frame_number(image))

    player.frame_ready.connect(record)
    with qtbot.waitSignal(player.media_ready, timeout=5000):
        player.load(clip)
    rig.on_screen(0)
    yield rig
    player.unload()


@pytest.fixture
def rig(qtbot: QtBot, numbered_clip: Path) -> Iterator[Rig]:
    yield from _rig(qtbot, numbered_clip)


@pytest.fixture
def open_gop_rig(qtbot: QtBot, open_gop_clip: Path) -> Iterator[Rig]:
    yield from _rig(qtbot, open_gop_clip)


def test_a_loaded_clip_shows_its_first_frame_paused(rig: Rig) -> None:
    assert not rig.player.is_playing
    assert rig.player.fps == pytest.approx(clips.FPS)
    assert rig.player.frame_count == clips.FRAMES


def test_single_steps_land_on_exact_frames(rig: Rig) -> None:
    # Frame 3 starts at exactly 100 ms: aiming at frame starts would land on frame 2 again.
    for number in (1, 2, 3, 4, 5, 6):
        rig.player.step(1)
        rig.on_screen(number)
    for number in (5, 4, 3):
        rig.player.step(-1)
        rig.on_screen(number)


def test_steps_asked_for_quickly_are_combined(rig: Rig) -> None:
    before = len(rig.shown)
    for _ in range(6):
        rig.player.step(1)
    rig.on_screen(6)
    assert len(rig.shown) - before < 6


def test_stepping_across_a_keyframe(rig: Rig) -> None:
    # The closed-GOP clip's second keyframe is shown as frame 28.
    rig.player.seek(round(30.5 * 1000 / clips.FPS))
    rig.on_screen(30)
    for number in (29, 28, 27, 26):
        rig.player.step(-1)
        rig.on_screen(number)
    rig.player.step(3)
    rig.on_screen(29)


def test_open_gop_frames_no_seek_can_show_are_skipped_not_stuck_on(open_gop_rig: Rig) -> None:
    rig, keyframe = open_gop_rig, clips.OPEN_GOP_KEYFRAME
    rig.player.seek(round((keyframe + 0.5) * 1000 / clips.FPS))
    rig.on_screen(keyframe)

    rig.player.step(-1)
    rig.qtbot.waitUntil(lambda: 0 <= rig.player.frame_index < keyframe - 3, timeout=5000)
    before = rig.player.frame_index
    assert rig.shown[-1] == before
    assert before >= keyframe - 8

    rig.player.step(1)
    rig.qtbot.waitUntil(lambda: rig.player.frame_index > before, timeout=5000)
    assert rig.shown[-1] == rig.player.frame_index


def test_stepping_past_either_end_stays_on_the_last_frame(rig: Rig) -> None:
    rig.player.step(-1)
    rig.on_screen(0)
    rig.player.seek(rig.player.duration)
    rig.on_screen(clips.FRAMES - 1)
    rig.player.step(1)
    rig.on_screen(clips.FRAMES - 1)


def test_a_step_pauses_playback_on_an_exact_frame(rig: Rig) -> None:
    rig.player.play()
    rig.qtbot.waitUntil(lambda: rig.player.is_playing and rig.player.frame_index >= 5)
    rig.player.step(1)
    rig.qtbot.waitUntil(lambda: not rig.player.is_playing)
    rig.qtbot.wait(200)
    assert rig.shown[-1] == rig.player.frame_index
