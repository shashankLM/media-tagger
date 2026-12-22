"""Shared fixtures.

Qt runs offscreen, and every test gets its own ``HOME`` and XDG directories, so nothing
touches the developer's real settings, thumbnail cache or tag logs.

A fixture is early enough here, unlike in label-kit, because ``core.paths`` resolves the
directories on every call instead of once at import. ``test_isolation.py`` checks that.
"""

from __future__ import annotations

import importlib.abc
import os
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import ModuleType

import pytest
from clips import make_numbered_clip
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QColor, QFont, QImage, QPalette
from PySide6.QtWidgets import QApplication

from media_tagger import update
from media_tagger.core.defaults import save_default_tagset
from media_tagger.core.tagset import TagSet
from media_tagger.media import ffmpeg
from media_tagger.theme.appearance import Appearance
from media_tagger.theme.manager import ThemeManager

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_XDG = {
    "XDG_CONFIG_HOME": ".config",
    "XDG_DATA_HOME": ".local/share",
    "XDG_CACHE_HOME": ".cache",
    "XDG_STATE_HOME": ".local/state",
    "XDG_RUNTIME_DIR": "run",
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


@pytest.fixture(autouse=True)
def without_make_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep out what an outer make hands on, such as make release's VERSION: the Makefile's
    targets read those names."""
    for variable in ("MAKEFLAGS", "MFLAGS", "VERSION", "REV", "NOTES"):
        monkeypatch.delenv(variable, raising=False)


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


@pytest.fixture(params=["apt", "no apt"])
def apt(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> bool:
    """PATH with apt-get, then without it, for a test that runs both ways: True with it."""
    tools = tmp_path / "tools"
    tools.mkdir()
    if request.param == "apt":
        (tools / "apt-get").write_text("#!/bin/sh\n")
        (tools / "apt-get").chmod(0o755)
    monkeypatch.setenv("PATH", str(tools))
    return request.param == "apt"


class _WithoutLibva(importlib.abc.MetaPathFinder):
    def find_spec(
        self, name: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> None:
        if name == "PySide6.QtMultimedia":
            raise ImportError(
                "libva-drm.so.2: cannot open shared object file: No such file or directory"
            )


@pytest.fixture
def without_libva(monkeypatch: pytest.MonkeyPatch) -> None:
    """Qt Multimedia fails to import as Qt 6.12's does where libva isn't installed."""
    for name in ("PySide6.QtMultimedia", "media_tagger.media.video"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "meta_path", [_WithoutLibva(), *sys.meta_path])


@pytest.fixture
def theme(qapp: QApplication) -> Iterator[ThemeManager]:
    """A theme manager, with the application's palette, font and style sheet put back after."""
    font = QFont(qapp.font())
    manager = ThemeManager(qapp, Appearance())
    yield manager
    # pytest-qt has only scheduled the test's widgets for deletion. Clearing the style sheet
    # drops Qt's style cache, and a widget that outlives it is cached again under the next
    # sheet without the hook that removes it when it is deleted: a later repolish then
    # touches freed memory. So the widgets go first.
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    manager.setParent(None)
    qapp.setStyleSheet("")
    qapp.setPalette(QPalette())
    qapp.setFont(font)


@pytest.fixture
def photos(tmp_path: Path, qapp: QApplication) -> Path:
    """A folder of six small pictures, p0.png to p5.png."""
    root = tmp_path / "photos"
    root.mkdir()
    for index in range(6):
        image = QImage(64, 48, QImage.Format.Format_RGB32)
        image.fill(QColor.fromHsv(index * 50, 180, 220))
        assert image.save(str(root / f"p{index}.png"))
    return root


@pytest.fixture
def weather() -> TagSet:
    """Rain, Night and Fog, saved as the default set that a new window starts from."""
    tagset = TagSet("Weather")
    for name in ("Rain", "Night", "Fog"):
        tagset.add(name)
    save_default_tagset(tagset)
    return tagset


@pytest.fixture
def venv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """This Python, made to look as if it ran in a venv in a temp folder."""
    prefix = tmp_path / "venv"
    prefix.mkdir()
    monkeypatch.setattr(sys, "prefix", str(prefix))
    return prefix


@pytest.fixture
def pip(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Stands in for pip, keeping the files of every folder it was given to install."""
    installs: list[dict[str, str]] = []

    def install(source: Path, *, quiet: bool, log: Path | None = None) -> None:
        files = (path for path in source.rglob("*") if path.is_file())
        installs.append({path.relative_to(source).as_posix(): path.read_text() for path in files})

    monkeypatch.setattr(update, "_pip_install", install)
    return installs
