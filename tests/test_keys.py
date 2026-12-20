"""Return, Enter and Escape stay in a text field even where a window shortcut uses them."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from media_tagger.ui.keys import keep_keys

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qtbot: QtBot) -> QWidget:
    window = QWidget()
    qtbot.addWidget(window)
    return window


def _field(
    qtbot: QtBot, window: QWidget, *, keep: bool, on_escape: Callable[[], None] | None = None
) -> tuple[QLineEdit, list[str]]:
    """A focused field in ``window``, whose Return and Escape shortcuts log to the list."""
    field = QLineEdit()
    QVBoxLayout(window).addWidget(field)
    fired: list[str] = []
    for key in ("Return", "Escape"):
        action = QAction(window)
        action.setShortcut(key)
        action.triggered.connect(lambda _checked=False, key=key: fired.append(key))
        window.addAction(action)
    if keep:
        keep_keys(field, on_escape=on_escape)
    with qtbot.waitActive(window):
        window.show()
        window.activateWindow()
    field.setFocus()
    return field, fired


def test_without_it_the_window_takes_return(qtbot: QtBot, window: QWidget) -> None:
    field, fired = _field(qtbot, window, keep=False)
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert fired == ["Return"]


def test_return_and_enter_stay_in_the_field(qtbot: QtBot, window: QWidget) -> None:
    field, fired = _field(qtbot, window, keep=True)
    with qtbot.waitSignal(field.returnPressed):
        qtbot.keyClick(field, Qt.Key.Key_Return)
    with qtbot.waitSignal(field.returnPressed):
        qtbot.keyClick(field, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
    assert fired == []


def test_escape_calls_back_instead_of_the_shortcut(qtbot: QtBot, window: QWidget) -> None:
    escaped: list[bool] = []
    field, fired = _field(qtbot, window, keep=True, on_escape=lambda: escaped.append(True))
    qtbot.keyClick(field, Qt.Key.Key_Escape)
    assert escaped == [True]
    assert fired == []
