from __future__ import annotations

from pathlib import Path

import clips
import pytest
from PySide6.QtGui import QImage

from media_tagger.media import ffmpeg

pytestmark = pytest.mark.video


def test_probe_reads_size_rate_and_length(numbered_clip: Path) -> None:
    info = ffmpeg.probe(numbered_clip)
    assert info is not None
    assert (info.width, info.height) == (clips.WIDTH, clips.HEIGHT)
    assert info.fps == pytest.approx(clips.FPS)
    assert info.frames == clips.FRAMES
    assert info.duration == pytest.approx(clips.FRAMES / clips.FPS, abs=0.05)
    assert info.codec == "mpeg4"


def test_probe_of_a_file_that_is_not_a_video_is_none(tmp_path: Path) -> None:
    fake = tmp_path / "fake.mp4"
    fake.write_bytes(b"not a video")
    assert ffmpeg.probe(fake) is None


def test_grab_frame_returns_a_jpeg_within_the_size(numbered_clip: Path) -> None:
    data = ffmpeg.grab_frame(numbered_clip, 1.0, 100)
    assert data is not None
    assert data[:2] == b"\xff\xd8"
    image = QImage.fromData(data, "JPG")
    assert max(image.width(), image.height()) <= 100


def test_grab_frame_past_the_end_falls_back_to_the_first_frame(numbered_clip: Path) -> None:
    assert ffmpeg.grab_frame(numbered_clip, 60.0, 64) is not None


def test_without_the_tools_both_give_none(
    numbered_clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ffmpeg, "find_tool", lambda name: None)
    assert ffmpeg.probe(numbered_clip) is None
    assert ffmpeg.grab_frame(numbered_clip, 0.0, 64) is None
