"""Keeping keys inside a text field.

A window shortcut wins over a focused QLineEdit for any key the line edit does not claim,
and QLineEdit does not claim Return or Escape. With Return bound to "mark reviewed and go to
next", pressing Enter in the add-tag field would review a file instead of adding the tag.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit

_CLAIMED = frozenset({Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape})


class _TextFieldKeys(QObject):
    def __init__(self, field: QLineEdit, on_escape: Callable[[], None] | None) -> None:
        super().__init__(field)
        self._on_escape = on_escape

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not isinstance(event, QKeyEvent) or event.key() not in _CLAIMED:
            return False
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return False
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            if self._on_escape is not None:
                self._on_escape()
            return True
        return False


def keep_keys(field: QLineEdit, *, on_escape: Callable[[], None] | None = None) -> None:
    """Let ``field`` have Return, Enter and Escape even where a window shortcut uses them."""
    field.installEventFilter(_TextFieldKeys(field, on_escape))
