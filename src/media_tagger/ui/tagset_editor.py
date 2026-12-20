"""Editing a tag set: names, colours, descriptions and order. Order sets each tag's key."""

from __future__ import annotations

from collections.abc import Mapping

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QKeyEvent
from PySide6.QtWidgets import (
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from media_tagger.core.tagset import Tag, TagSet, TagSetError, hotkey_for
from media_tagger.theme.icons import swatch
from media_tagger.ui.text import plural

NEW_TAG_NAME = "New tag"
SWATCH_SIZE = 16


class TagSetEditor(QDialog):
    """Edits a copy of ``tagset``; ``tagset()`` returns the result once accepted.

    ``counts`` (files per tag id) lets the editor warn before removing a tag that is in use,
    since that takes it off every file and cannot be undone.
    """

    def __init__(
        self, tagset: TagSet, counts: Mapping[str, int], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit tag set")
        self._original = tagset.copy()
        self._tagset = tagset.copy()
        self._counts = counts

        self._set_name = QLineEdit(tagset.name)
        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._load_selected)
        self._add = QPushButton("Add")
        self._add.clicked.connect(self._add_tag)
        self._remove = QPushButton("Remove")
        self._remove.clicked.connect(self._remove_tag)
        self._up = QPushButton("Move up")
        self._up.clicked.connect(lambda: self._move(-1))
        self._down = QPushButton("Move down")
        self._down.clicked.connect(lambda: self._move(1))
        list_buttons = QHBoxLayout()
        for button in (self._add, self._remove, self._up, self._down):
            list_buttons.addWidget(button)

        self._name = QLineEdit()
        self._name.editingFinished.connect(self._rename)
        self._color = QPushButton()
        self._color.clicked.connect(self._choose_color)
        self._description = QLineEdit()
        self._description.setPlaceholderText("Shown as the tag's tooltip")
        self._description.editingFinished.connect(self._describe)
        self._usage = QLabel()
        self._usage.setObjectName("Dim")
        self._error = QLabel()
        self._error.setWordWrap(True)
        form = QFormLayout()
        form.addRow("Name", self._name)
        form.addRow("Colour", self._color)
        form.addRow("Description", self._description)
        form.addRow("", self._usage)
        self._details = QWidget()
        self._details.setLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        top = QFormLayout()
        top.addRow("Tag set name", self._set_name)
        columns = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self._list, 1)
        left.addLayout(list_buttons)
        columns.addLayout(left, 3)
        columns.addWidget(self._details, 2)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(columns, 1)
        layout.addWidget(self._error)
        layout.addWidget(buttons)
        self.resize(720, 460)
        self._fill(self._tagset.tags[0].id if self._tagset.tags else None)

    def tagset(self) -> TagSet:
        return self._tagset.copy()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Enter in a field applies that field; it must not close the dialog mid-edit."""
        enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if enter and isinstance(self.focusWidget(), QLineEdit):
            event.accept()
            return
        super().keyPressEvent(event)

    def _selected(self) -> Tag | None:
        item = self._list.currentItem()
        return self._tagset.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _fill(self, select: str | None) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        for index, tag in enumerate(self._tagset):
            key = hotkey_for(index)
            count = self._counts.get(tag.id, 0)
            text = f"{key}   {tag.name}" if key else tag.name
            if count:
                text += f"   ·  {plural(count, 'file')}"
            item = QListWidgetItem(swatch(tag.color, SWATCH_SIZE), text)
            item.setData(Qt.ItemDataRole.UserRole, tag.id)
            item.setToolTip(tag.description)
            self._list.addItem(item)
        self._list.blockSignals(False)
        index = self._tagset.index_of(select) if select else -1
        self._list.setCurrentRow(index)
        self._load_selected()

    def _load_selected(self) -> None:
        tag = self._selected()
        self._details.setEnabled(tag is not None)
        self._remove.setEnabled(tag is not None)
        index = self._tagset.index_of(tag.id) if tag else -1
        self._up.setEnabled(index > 0)
        self._down.setEnabled(0 <= index < len(self._tagset.tags) - 1)
        self._name.setText(tag.name if tag else "")
        self._description.setText(tag.description if tag else "")
        self._color.setText(tag.color if tag else "")
        self._color.setIcon(swatch(tag.color, SWATCH_SIZE) if tag else QIcon())
        count = self._counts.get(tag.id, 0) if tag else 0
        self._usage.setText(f"On {plural(count, 'file')}" if count else "Not on any file yet")

    def _show_error(self, message: str) -> None:
        self._error.setText(message)

    def _rename(self) -> bool:
        """Give the selected tag the typed name; False, with the reason shown, if refused.

        A refused name stays in the field to be corrected, so Save can refuse it again
        rather than closing over an error the user had no time to read.
        """
        tag = self._selected()
        if tag is None or self._name.text().strip() == tag.name:
            return True
        try:
            self._tagset.update(tag.id, name=self._name.text())
        except TagSetError as error:
            self._show_error(str(error))
            return False
        self._show_error("")
        self._fill(tag.id)
        return True

    def _describe(self) -> None:
        tag = self._selected()
        if tag is not None and self._description.text().strip() != tag.description:
            self._tagset.update(tag.id, description=self._description.text())
            self._fill(tag.id)

    def _choose_color(self) -> None:
        tag = self._selected()
        if tag is None:
            return
        color = QColorDialog.getColor(QColor(tag.color), self, f"Colour for {tag.name}")
        if color.isValid():
            self._tagset.update(tag.id, color=color.name())
            self._fill(tag.id)

    def _add_tag(self) -> None:
        taken = {tag.name.casefold() for tag in self._tagset}
        name, n = NEW_TAG_NAME, 2
        while name.casefold() in taken:
            name, n = f"{NEW_TAG_NAME} {n}", n + 1
        tag = self._tagset.add(name)
        self._fill(tag.id)
        self._name.setFocus()
        self._name.selectAll()

    def _remove_tag(self) -> None:
        tag = self._selected()
        if tag is None:
            return
        index = self._tagset.index_of(tag.id)
        self._tagset.remove(tag.id)
        tags = self._tagset.tags
        self._fill(tags[min(index, len(tags) - 1)].id if tags else None)

    def _move(self, delta: int) -> None:
        tag = self._selected()
        if tag is not None:
            self._tagset.move(tag.id, self._tagset.index_of(tag.id) + delta)
            self._fill(tag.id)

    def _save(self) -> None:
        if not self._rename():
            return
        self._describe()
        self._tagset.name = self._set_name.text().strip() or self._original.name
        kept = set(self._tagset.ids())
        lost = [
            (tag.name, self._counts[tag.id])
            for tag in self._original
            if tag.id not in kept and self._counts.get(tag.id, 0)
        ]
        if lost:
            names = ", ".join(f"“{name}” ({plural(count, 'file')})" for name, count in lost)
            answer = QMessageBox.question(
                self,
                "Remove tags in use?",
                f"Removing {names} also takes them off those files. This can't be undone.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.accept()
