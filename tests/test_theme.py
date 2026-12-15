from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest
from PySide6.QtGui import QFont, QImage, QPalette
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
        sheet = stylesheet(family(key).variant(dark), Metrics.of(Appearance()))
        assert "$" not in sheet


@pytest.fixture
def manager(qapp: QApplication) -> Iterator[ThemeManager]:
    font = QFont(qapp.font())
    manager = ThemeManager(qapp, Appearance())
    yield manager
    manager.setParent(None)
    qapp.setStyleSheet("")
    qapp.setPalette(QPalette())
    qapp.setFont(font)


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
    qtbot: QtBot, qtlog: QtLoggingPlugin, manager: ThemeManager
) -> None:
    window = _sample_window()
    qtbot.addWidget(window)
    window.show()
    for key in FAMILIES:
        for dark in (True, False):
            for scale in (0.5, 2.5):
                appearance = Appearance(family=key, dark=dark, scale=scale)
                manager.set_appearance(appearance, immediate=True)
                window.grab()
    assert [r.message for r in qtlog.records if "style" in r.message.lower()] == []


@pytest.mark.gui
def test_zoom_scales_the_application_font_after_a_short_delay(
    qtbot: QtBot, qapp: QApplication, manager: ThemeManager
) -> None:
    base = qapp.font().pointSizeF()
    with qtbot.waitSignal(manager.changed):
        manager.zoom(5)
        manager.zoom(5)
    assert manager.appearance.scale == 2.0
    assert qapp.font().pointSizeF() == pytest.approx(base * 2.0)
    manager.reset_zoom()
    assert manager.appearance.scale == 1.0


@pytest.mark.gui
def test_toggle_dark_switches_variant_at_once(manager: ThemeManager) -> None:
    before = manager.palette
    manager.toggle_dark()
    assert not manager.appearance.dark
    assert manager.palette == family(manager.appearance.family).light != before
    manager.set_appearance(replace(manager.appearance, family="nord"), immediate=True)
    assert manager.palette == FAMILIES["nord"].light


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
