"""Preferences: live preview with cancel, behaviour switches, and rebinding keys."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMainWindow, QPushButton
from pytestqt.qtbot import QtBot

from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.actions import Actions
from media_tagger.ui.preferences import PreferencesDialog
from media_tagger.ui.settings import Behavior

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qtbot: QtBot) -> QMainWindow:
    window = QMainWindow()
    qtbot.addWidget(window)
    return window


def _dialog(
    theme: ThemeManager, window: QMainWindow, overrides: dict[str, list[str]] | None = None
) -> PreferencesDialog:
    return PreferencesDialog(theme, Behavior(), Actions(window, {}), overrides or {}, window)


def test_cancel_puts_the_previous_look_back(
    qtbot: QtBot, theme: ThemeManager, window: QMainWindow
) -> None:
    dialog = _dialog(theme, window)
    dialog._scale.setValue(150)
    assert theme.appearance.scale == 1.5
    dialog.reject()
    assert theme.appearance.scale == 1.0
    assert theme.metrics.scale == 1.0


def test_ok_applies_the_look_at_once(
    qtbot: QtBot, theme: ThemeManager, window: QMainWindow
) -> None:
    dialog = _dialog(theme, window)
    dialog._scale.setValue(120)
    dialog.accept()
    assert theme.metrics.scale == 1.2


def test_behaviour_follows_the_switches(
    qtbot: QtBot, theme: ThemeManager, window: QMainWindow
) -> None:
    dialog = _dialog(theme, window)
    dialog._checks["autoplay"].setChecked(False)
    dialog._checks["loop"].setChecked(True)
    assert dialog.behavior() == Behavior(autoplay=False, loop=True)


def test_taking_a_key_from_another_command_says_so(
    qtbot: QtBot, theme: ThemeManager, window: QMainWindow
) -> None:
    dialog = _dialog(theme, window)
    assert dialog.assign("next", "J") == ""
    assert dialog.assign("previous", "J") == "J was taken from “Next file”."
    assert dialog.keys_of("next") == []
    assert dialog.overrides() == {"next": [], "previous": ["J"]}


def test_only_changed_commands_are_overrides(
    qtbot: QtBot, theme: ThemeManager, window: QMainWindow
) -> None:
    dialog = _dialog(theme, window, {"undo": ["Ctrl+Z"], "lock": ["Ctrl+Shift+L"]})
    assert dialog.overrides() == {"lock": ["Ctrl+Shift+L"]}


def test_reset_all_returns_every_default(
    qtbot: QtBot, theme: ThemeManager, window: QMainWindow
) -> None:
    dialog = _dialog(theme, window, {"lock": ["Ctrl+Shift+L"]})
    dialog.assign("undo", "")
    reset_all = next(b for b in dialog.findChildren(QPushButton) if b.text() == "Reset all")
    qtbot.mouseClick(reset_all, Qt.MouseButton.LeftButton)
    assert dialog.overrides() == {}
    assert dialog.keys_of("undo") == ["Ctrl+Z"]
