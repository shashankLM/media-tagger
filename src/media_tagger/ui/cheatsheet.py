"""The keyboard cheat sheet (F1): every shortcut as currently bound, grouped by menu."""

from __future__ import annotations

import html
from collections.abc import Sequence

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QDialog, QTextBrowser, QVBoxLayout, QWidget

from media_tagger.ui.actions import MENUS, Actions, Entry, Spec

MOUSE = (
    ("Wheel", "Zoom about the pointer"),
    ("Drag", "Pan a zoomed picture"),
    ("Double-click", "Switch between fit and actual size"),
    ("Click a tag", "Toggle it on the files the keys would change"),
    ("Drop", "Open files and folders dropped on the window"),
)
_LEFT_MENUS = 4


class ShortcutSheet(QDialog):
    def __init__(self, commands: Actions, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keyboard shortcuts")
        self._commands = commands
        self._view = QTextBrowser()
        self._view.setOpenLinks(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)
        self.resize(820, 680)
        self.refresh()

    def text(self) -> str:
        return self._view.toPlainText()

    def refresh(self) -> None:
        sections = [self._section(title.replace("&", ""), entries) for title, entries in MENUS]
        sections.append(self._table("Mouse", MOUSE))
        key_color = self.palette().color(QPalette.ColorRole.Highlight).name()
        left, right = "".join(sections[:_LEFT_MENUS]), "".join(sections[_LEFT_MENUS:])
        self._view.setHtml(
            f"<style>td.k {{ color: {key_color}; font-weight: 600; padding-right: 18px; }}"
            "h3 { margin-top: 14px; }</style>"
            "<table width='100%' cellpadding='10'><tr>"
            f"<td valign='top' width='50%'>{left}</td><td valign='top'>{right}</td>"
            "</tr></table>"
        )

    def _section(self, title: str, entries: Sequence[Entry]) -> str:
        rows = []
        for entry in entries:
            if not isinstance(entry, Spec):
                continue
            action = self._commands[entry.id]
            keys = self._commands.shortcut_text(entry.id)
            if action.isVisible() and keys:
                rows.append((keys, action.text().replace("&&", "&")))
        return self._table(title, rows) if rows else ""

    @staticmethod
    def _table(title: str, rows: Sequence[tuple[str, str]]) -> str:
        body = "".join(
            f"<tr><td class='k'>{html.escape(keys)}</td><td>{html.escape(text)}</td></tr>"
            for keys, text in rows
        )
        return f"<h3>{html.escape(title)}</h3><table cellspacing='4'>{body}</table>"
