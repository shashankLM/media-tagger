"""Help > Reset Media Tagger…: both parts chosen to begin with, and at least one to go on."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from media_tagger.core import reset
from media_tagger.core.workspace import fallback_root
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.reset_dialog import ResetDialog
from media_tagger.ui.text import human_size

pytestmark = pytest.mark.gui


@pytest.fixture
def dialog(qtbot: QtBot, theme: ThemeManager) -> ResetDialog:
    dialog = ResetDialog(theme)
    qtbot.addWidget(dialog)
    return dialog


def test_both_parts_start_chosen_and_the_cache_shows_its_size(dialog: ResetDialog) -> None:
    assert dialog.settings_box.isChecked() and dialog.cache_box.isChecked()
    assert dialog.cache_box.text().endswith(f"({human_size(reset.cache().size())})")
    assert dialog.reset_button.isEnabled()
    assert str(fallback_root()) in " ".join(label.text() for label in dialog.findChildren(QLabel))


def test_with_nothing_chosen_there_is_nothing_to_reset(dialog: ResetDialog) -> None:
    dialog.settings_box.setChecked(False)
    dialog.cache_box.setChecked(False)
    assert not dialog.reset_button.isEnabled()
    dialog.cache_box.setChecked(True)
    assert dialog.reset_button.isEnabled()


def test_enter_cancels_rather_than_resets(qtbot: QtBot, dialog: ResetDialog) -> None:
    with qtbot.waitActive(dialog):
        dialog.show()
    with qtbot.waitSignal(dialog.rejected, timeout=1000):
        qtbot.keyClick(dialog, Qt.Key.Key_Return)
