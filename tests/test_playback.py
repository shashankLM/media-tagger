"""The window's player: a VideoPlayer, or a stand-in that says why videos can't play."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication

from media_tagger.media.playback import NoVideoPlayer, make_player
from media_tagger.media.video import VideoPlayer

pytestmark = pytest.mark.gui

_PROPERTIES = [name for name, value in vars(VideoPlayer).items() if isinstance(value, property)]
_SIGNALS = [name for name, value in vars(VideoPlayer).items() if isinstance(value, Signal)]


def _answers_with_nothing_loaded(
    player: VideoPlayer | NoVideoPlayer,
) -> tuple[dict[str, object], list[tuple[object, ...]]]:
    """The player's properties and the signals it sent after the calls a window can make."""
    sent: list[tuple[object, ...]] = []
    for name in _SIGNALS:
        getattr(player, name).connect(lambda *args, name=name: sent.append((name, *args)))
    player.set_rate(2.0)
    player.set_rate(2.0)
    player.set_muted(True)
    player.set_looping(True)
    player.set_volume(0.5)
    player.play()
    player.toggle_playing()
    player.seek(500)
    player.seek_by(10)
    player.step(1)
    player.unload()
    return {name: getattr(player, name) for name in _PROPERTIES}, sent


def _reasons_given(player: VideoPlayer | NoVideoPlayer) -> list[str]:
    reasons: list[str] = []
    player.failed.connect(reasons.append)
    player.load(Path("clip.mp4"))
    return reasons


def test_where_qt_multimedia_loads_the_player_plays_videos(qapp: QApplication) -> None:
    assert isinstance(make_player(), VideoPlayer)


def test_the_stand_in_has_all_a_player_has() -> None:
    public = {name for name in vars(VideoPlayer) if not name.startswith("_")}
    assert public - set(dir(NoVideoPlayer)) == set()


def test_the_stand_in_answers_as_a_player_with_nothing_loaded(qapp: QApplication) -> None:
    real = _answers_with_nothing_loaded(VideoPlayer())
    assert real[1] == [("rate_changed", 2.0)]
    assert _answers_with_nothing_loaded(NoVideoPlayer("")) == real


def test_without_libva_a_video_says_which_library_to_install(
    qapp: QApplication, without_libva: None, apt: bool
) -> None:
    player = make_player()
    how = (
        "Install it with sudo apt install libva-drm2" if apt else "Install the package that has it"
    )
    assert _reasons_given(player) == [
        f"Videos need libva-drm.so.2, which isn't installed. {how}, then start Media Tagger again."
    ]
    assert player.source == Path("clip.mp4")
    player.unload()
    assert player.source is None


def test_where_qt_multimedia_fails_otherwise_a_video_says_so(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delitem(sys.modules, "media_tagger.media.video", raising=False)
    monkeypatch.setitem(sys.modules, "PySide6.QtMultimedia", None)
    assert _reasons_given(make_player()) == [
        "Videos can't play: Qt Multimedia didn't load "
        "(import of PySide6.QtMultimedia halted; None in sys.modules)."
    ]
