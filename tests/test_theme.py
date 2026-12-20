from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from pytestqt.logging import QtLoggingPlugin
from pytestqt.qtbot import QtBot

from media_tagger.core import paths
from media_tagger.theme import icons
from media_tagger.theme.appearance import Appearance, Density, Metrics
from media_tagger.theme.manager import ThemeManager
from media_tagger.theme.palettes import FAMILIES, family
from media_tagger.theme.qss import stylesheet


def test_appearance_keeps_values_in_range() -> None:
    wild = Appearance(family="nope", scale=9.0, font_size=1.0).normalized()
    assert (wild.family, wild.scale, wild.font_size) == ("graphite", 3.0, 6.0)


def test_zoom_moves_in_tenths_within_bounds() -> None:
    assert Appearance().zoomed(3).scale == 1.3
    assert Appearance(scale=0.6).zoomed(-5).scale == 0.5


def test_metrics_follow_zoom_and_density() -> None:
    metrics = Metrics.of(Appearance(scale=2.0, density=Density.COMPACT, font_size=10))
    assert metrics.px(10) == 20
    assert metrics.pad(10) == 14
    assert metrics.pt(0.5) == 10.0
    assert Metrics.of(Appearance(scale=0.5)).px(1) == 1


@pytest.mark.parametrize("key", sorted(FAMILIES))
def test_every_style_sheet_is_fully_filled_in(key: str) -> None:
    for dark in (True, False):
        sheet = stylesheet(
            family(key).variant(dark), Metrics.of(Appearance()), arrow_down="d", arrow_up="u"
        )
        assert "$" not in sheet


def _sample_window() -> QMainWindow:
    window = QMainWindow()
    window.menuBar().addMenu("File").addAction("Open")
    window.statusBar().showMessage("Ready")
    body = QWidget()
    layout = QVBoxLayout(body)
    tabs = QTabWidget()
    tabs.addTab(QListWidget(), "One")
    group = QGroupBox("Group")
    QVBoxLayout(group).addWidget(QCheckBox("Check"))
    combo = QComboBox()
    combo.addItems(["a", "b"])
    for widget in (QPushButton("Push"), QLineEdit("text"), combo, QSlider(), tabs, group):
        layout.addWidget(widget)
    layout.addWidget(QProgressBar())
    window.setCentralWidget(body)
    return window


@pytest.mark.gui
def test_every_variant_applies_without_style_warnings(
    qtbot: QtBot, qtlog: QtLoggingPlugin, theme: ThemeManager
) -> None:
    window = _sample_window()
    qtbot.addWidget(window)
    window.show()
    for key in FAMILIES:
        for dark in (True, False):
            for scale in (0.5, 2.5):
                appearance = Appearance(family=key, dark=dark, scale=scale)
                theme.set_appearance(appearance, immediate=True)
                window.grab()
    assert [r.message for r in qtlog.records if "style" in r.message.lower()] == []


@pytest.mark.gui
def test_zoom_scales_the_application_font_after_a_short_delay(
    qtbot: QtBot, qapp: QApplication, theme: ThemeManager
) -> None:
    base = qapp.font().pointSizeF()
    with qtbot.waitSignal(theme.changed):
        theme.zoom(5)
        theme.zoom(5)
    assert theme.appearance.scale == 2.0
    assert qapp.font().pointSizeF() == pytest.approx(base * 2.0)
    theme.reset_zoom()
    assert theme.appearance.scale == 1.0


@pytest.mark.gui
def test_toggle_dark_switches_variant_at_once(theme: ThemeManager) -> None:
    before = theme.palette
    theme.toggle_dark()
    assert not theme.appearance.dark
    assert theme.palette == family(theme.appearance.family).light != before
    theme.set_appearance(replace(theme.appearance, family="nord"), immediate=True)
    assert theme.palette == FAMILIES["nord"].light


@pytest.mark.gui
@pytest.mark.parametrize("name", sorted(icons.NAMES))
def test_every_icon_draws_something(qapp: QApplication, name: str) -> None:
    image: QImage = icons.pixmap(name, "#ff0000", 32, dpr=1.0).toImage()
    painted = sum(
        image.pixelColor(x, y).alpha() > 0
        for x in range(image.width())
        for y in range(image.height())
    )
    assert painted > 20
    icon = icons.icon(name, "#ff0000", 24)
    assert not icon.isNull()
    assert icons.icon(name, "#ff0000", 24) is icon


@pytest.mark.gui
def test_glyph_files_are_written_once_at_both_densities(qapp: QApplication, tmp_path: Path) -> None:
    path = icons.glyph_file("chevron-down", "#336699", 10, tmp_path)
    assert QImage(str(path)).width() == 10
    assert QImage(str(path.with_name(f"{path.stem}@2x.png"))).width() == 20
    written = path.stat().st_mtime_ns
    assert icons.glyph_file("chevron-down", "#336699", 10, tmp_path) == path
    assert path.stat().st_mtime_ns == written


@pytest.mark.gui
def test_immediate_applies_a_change_that_is_waiting(theme: ThemeManager) -> None:
    theme.set_appearance(replace(theme.appearance, scale=1.2))
    assert theme.metrics.scale == 1.0
    theme.set_appearance(replace(theme.appearance, scale=1.2), immediate=True)
    assert theme.metrics.scale == 1.2


@pytest.mark.gui
def test_changing_back_within_the_pause_cancels_the_change(
    qtbot: QtBot, theme: ThemeManager
) -> None:
    theme.set_appearance(replace(theme.appearance, scale=1.2))
    theme.set_appearance(replace(theme.appearance, scale=1.0))
    assert theme.appearance.scale == 1.0
    with qtbot.assertNotEmitted(theme.changed, wait=150):
        pass


@pytest.mark.gui
def test_a_glyph_file_that_cannot_be_written_is_an_error(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QPixmap, "save", lambda *_args: False)
    with pytest.raises(OSError, match="couldn't write"):
        icons.glyph_file("chevron-down", "#336699", 10, tmp_path)


@pytest.mark.gui
def test_arrows_that_cannot_be_written_are_logged(
    theme: ThemeManager,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    not_a_folder = tmp_path / "cache"
    not_a_folder.write_text("", encoding="utf-8")
    monkeypatch.setattr(paths, "cache_dir", lambda: not_a_folder)
    with caplog.at_level(logging.WARNING):
        theme.set_appearance(
            replace(theme.appearance, dark=not theme.appearance.dark), immediate=True
        )
    assert "drop-down arrows left out" in caplog.text


@pytest.mark.gui
def test_cycling_steps_through_the_families_and_wraps(theme: ThemeManager) -> None:
    keys = list(FAMILIES)
    theme.set_appearance(replace(theme.appearance, family=keys[-1], dark=False), immediate=True)
    theme.cycle_family(1)
    assert (theme.appearance.family, theme.appearance.dark) == (keys[0], False)
    theme.cycle_family(-1)
    assert theme.appearance.family == keys[-1]
