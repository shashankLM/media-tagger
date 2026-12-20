"""The tag set editor: adding, renaming, ordering and removing, and asking before data goes."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QMessageBox, QPushButton
from pytestqt.qtbot import QtBot

from media_tagger.core.tagset import TagSet
from media_tagger.ui.tagset_editor import TagSetEditor

pytestmark = pytest.mark.gui


def _editor(qtbot: QtBot, tagset: TagSet, counts: dict[str, int] | None = None) -> TagSetEditor:
    editor = TagSetEditor(tagset, counts or {})
    qtbot.addWidget(editor)
    editor.show()
    qtbot.waitExposed(editor)
    return editor


def _click(qtbot: QtBot, editor: TagSetEditor, text: str) -> None:
    button = next(b for b in editor.findChildren(QPushButton) if b.text() == text)
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def _save(editor: TagSetEditor) -> None:
    buttons = editor.findChild(QDialogButtonBox)
    assert buttons is not None
    buttons.button(QDialogButtonBox.StandardButton.Save).click()


def _names(editor: TagSetEditor) -> list[str]:
    return [tag.name for tag in editor.tagset()]


def _rename(qtbot: QtBot, editor: TagSetEditor, row: int, name: str) -> None:
    editor._list.setCurrentRow(row)
    editor._name.setFocus()
    editor._name.selectAll()
    qtbot.keyClicks(editor._name, name)
    qtbot.keyClick(editor._name, Qt.Key.Key_Return)


def test_adding_picks_the_next_free_name(qtbot: QtBot, weather: TagSet) -> None:
    editor = _editor(qtbot, weather)
    _click(qtbot, editor, "Add")
    _click(qtbot, editor, "Add")
    assert _names(editor) == ["Rain", "Night", "Fog", "New tag", "New tag 2"]
    assert editor._name.text() == "New tag 2"


def test_return_renames_without_closing_the_dialog(qtbot: QtBot, weather: TagSet) -> None:
    editor = _editor(qtbot, weather)
    _rename(qtbot, editor, 1, "Dark")
    assert _names(editor) == ["Rain", "Dark", "Fog"]
    assert editor.isVisible()
    assert weather.tags[1].name == "Night"


def test_a_taken_name_is_refused_and_left_to_correct(qtbot: QtBot, weather: TagSet) -> None:
    editor = _editor(qtbot, weather)
    _rename(qtbot, editor, 1, "rain")
    assert _names(editor) == ["Rain", "Night", "Fog"]
    assert editor._name.text() == "rain"
    assert editor._error.text() == "There's already a tag called “Rain”."


def test_save_stays_open_while_the_typed_name_is_refused(qtbot: QtBot, weather: TagSet) -> None:
    editor = _editor(qtbot, weather)
    editor._list.setCurrentRow(1)
    editor._name.setFocus()
    editor._name.selectAll()
    qtbot.keyClicks(editor._name, "rain")
    buttons = editor.findChild(QDialogButtonBox)
    assert buttons is not None
    save = buttons.button(QDialogButtonBox.StandardButton.Save)
    qtbot.mouseClick(save, Qt.MouseButton.LeftButton)
    assert editor.isVisible()
    assert editor._error.text() == "There's already a tag called “Rain”."
    editor._name.selectAll()
    qtbot.keyClicks(editor._name, "Dark")
    qtbot.mouseClick(save, Qt.MouseButton.LeftButton)
    assert editor.result() == QDialog.DialogCode.Accepted
    assert _names(editor) == ["Rain", "Dark", "Fog"]


def test_moving_reorders_and_follows_the_tag(qtbot: QtBot, weather: TagSet) -> None:
    editor = _editor(qtbot, weather)
    editor._list.setCurrentRow(2)
    _click(qtbot, editor, "Move up")
    _click(qtbot, editor, "Move up")
    assert _names(editor) == ["Fog", "Rain", "Night"]
    assert editor._list.currentRow() == 0
    assert not editor._up.isEnabled()


def test_removing_selects_the_next_tag(qtbot: QtBot, weather: TagSet) -> None:
    editor = _editor(qtbot, weather)
    editor._list.setCurrentRow(1)
    _click(qtbot, editor, "Remove")
    assert _names(editor) == ["Rain", "Fog"]
    assert editor._name.text() == "Fog"


def test_counts_read_naturally(qtbot: QtBot, weather: TagSet) -> None:
    editor = _editor(qtbot, weather, {"rain": 1, "night": 3})
    assert editor._list.item(0).text().endswith("1 file")
    assert editor._list.item(1).text().endswith("3 files")
    assert editor._usage.text() == "On 1 file"


@pytest.mark.parametrize(
    ("answer", "result"),
    [
        (QMessageBox.StandardButton.Cancel, QDialog.DialogCode.Rejected),
        (QMessageBox.StandardButton.Yes, QDialog.DialogCode.Accepted),
    ],
)
def test_removing_a_tag_in_use_asks_first(
    qtbot: QtBot,
    weather: TagSet,
    monkeypatch: pytest.MonkeyPatch,
    answer: QMessageBox.StandardButton,
    result: QDialog.DialogCode,
) -> None:
    asked: list[str] = []

    def question(_parent: object, title: str, *_args: object) -> QMessageBox.StandardButton:
        asked.append(title)
        return answer

    monkeypatch.setattr(QMessageBox, "question", question)
    editor = _editor(qtbot, weather, {"night": 3})
    editor._list.setCurrentRow(1)
    _click(qtbot, editor, "Remove")
    _save(editor)
    assert asked == ["Remove tags in use?"]
    assert editor.result() == result
    assert editor.isVisible() is (result == QDialog.DialogCode.Rejected)


def test_removing_an_unused_tag_saves_without_asking(
    qtbot: QtBot, weather: TagSet, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QMessageBox, "question", pytest.fail)
    editor = _editor(qtbot, weather, {"rain": 2})
    editor._list.setCurrentRow(2)
    _click(qtbot, editor, "Remove")
    _save(editor)
    assert editor.result() == QDialog.DialogCode.Accepted
    assert _names(editor) == ["Rain", "Night"]
