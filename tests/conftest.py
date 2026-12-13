"""Shared fixtures.

Qt runs offscreen, and every test gets its own ``HOME`` and XDG directories, so nothing
touches the developer's real settings, thumbnail cache or tag logs.

A fixture is early enough here, unlike in label-kit, because ``core.paths`` resolves the
directories on every call instead of once at import. ``test_isolation.py`` checks that.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from clips import make_numbered_clip

from media_tagger.media import ffmpeg

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_XDG = {
    "XDG_CONFIG_HOME": ".config",
    "XDG_DATA_HOME": ".local/share",
    "XDG_CACHE_HOME": ".cache",
    "XDG_STATE_HOME": ".local/state",
}


@pytest.fixture(autouse=True)
def isolated_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    for variable, relative in _XDG.items():
        monkeypatch.setenv(variable, str(home / relative))
    return home


def _ffmpeg() -> str:
    tool = ffmpeg.find_tool("ffmpeg")
    if tool is None:
        pytest.skip("ffmpeg isn't installed")
    return tool


@pytest.fixture(scope="session")
def numbered_clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_numbered_clip(_ffmpeg(), tmp_path_factory.mktemp("clips") / "numbered.mp4")


@pytest.fixture(scope="session")
def open_gop_clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("clips") / "open-gop.mp4"
    return make_numbered_clip(_ffmpeg(), out, closed_gop=False)
