"""The comment box's keys, focus and height, and the list of a file's comments."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import QLabel, QLineEdit, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from media_tagger.core.taglog import Comment
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.comments import (
    MAX_LINES,
    MIN_LINES,
    CommentBox,
    CommentList,
    CommentScroll,
)
from media_tagger.ui.text import byline

pytestmark = pytest.mark.gui

_CTRL, _SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier


class _Window(QWidget):
    """A comment box and a line edit in a window that binds keys as the main window does."""

    def __init__(self, theme: ThemeManager) -> None:
        super().__init__()
        self.box = CommentBox(theme)
        self.other = QLineEdit()
        layout = QVBoxLayout(self)
        layout.addWidget(self.box)
        layout.addWidget(self.other)
        self.fired: list[str] = []
        for keys in ("Return", "Ctrl+Return", "Escape", "Space", "1"):
            action = QAction(keys, self)
            action.setShortcut(QKeySequence(keys))
            action.triggered.connect(lambda _checked=False, k=keys: self.fired.append(k))
            self.addAction(action)
        self.said: list[str] = []
        self.box.submitted.connect(lambda everywhere: self.said.append(f"submitted {everywhere}"))
        self.box.cancelled.connect(lambda: self.said.append("cancelled"))
        self.box.left.connect(lambda: self.said.append("left"))
        self.box.entered.connect(lambda: self.said.append("entered"))


@pytest.fixture
def window(qtbot: QtBot, theme: ThemeManager) -> _Window:
    window = _Window(theme)
    qtbot.addWidget(window)
    window.resize(400, 300)
    with qtbot.waitActive(window):
        window.show()
        window.activateWindow()
    return window


def test_enter_ctrl_enter_and_escape_go_to_the_box_and_shift_enter_breaks_the_line(
    qtbot: QtBot, window: _Window
) -> None:
    box = window.box
    box.setFocus()
    qtbot.keyClicks(box, "1 slow")
    qtbot.keyClick(box, Qt.Key.Key_Return, _SHIFT)
    qtbot.keyClicks(box, "brake")
    assert box.text() == "1 slow\nbrake"
    qtbot.keyClick(box, Qt.Key.Key_Return)
    qtbot.keyClick(box, Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier)
    qtbot.keyClick(box, Qt.Key.Key_Return, _CTRL)
    qtbot.keyClick(box, Qt.Key.Key_Escape)
    said = ["entered", "submitted False", "submitted False", "submitted True", "cancelled"]
    assert window.said == said
    assert window.fired == []
    assert box.text() == "1 slow\nbrake"


def test_the_box_takes_clicks_but_not_tab_and_tab_leaves_it(qtbot: QtBot, window: _Window) -> None:
    box = window.box
    assert box.focusPolicy() == Qt.FocusPolicy.ClickFocus
    qtbot.mouseClick(box.viewport(), Qt.MouseButton.LeftButton)
    assert box.hasFocus()
    qtbot.keyClicks(box, "note")
    qtbot.keyClick(box, Qt.Key.Key_Tab)
    assert window.other.hasFocus()
    assert box.text() == "note"
    assert window.said == ["entered", "left"]


def test_leaving_with_text_says_so_and_a_look_away_does_not(window: _Window) -> None:
    box, other = window.box, window.other
    box.setFocus(Qt.FocusReason.MouseFocusReason)
    other.setFocus(Qt.FocusReason.MouseFocusReason)
    assert window.said == ["entered"]
    box.setFocus(Qt.FocusReason.MouseFocusReason)
    box.setPlainText("  \n ")
    other.setFocus(Qt.FocusReason.MouseFocusReason)
    box.setPlainText("note")
    box.setFocus(Qt.FocusReason.MouseFocusReason)
    for away in (
        Qt.FocusReason.ActiveWindowFocusReason,
        Qt.FocusReason.PopupFocusReason,
        Qt.FocusReason.MenuBarFocusReason,
    ):
        other.setFocus(away)
        box.setFocus(away)
    assert window.said == ["entered"] * 3
    other.setFocus(Qt.FocusReason.OtherFocusReason)
    assert window.said[-1] == "left"


def test_the_box_grows_a_line_at_a_time_from_its_least_to_its_most(
    qtbot: QtBot, window: _Window
) -> None:
    box = window.box
    line = box.fontMetrics().lineSpacing()
    least = box.height()
    box.setPlainText("\n".join("x" * MIN_LINES))
    assert box.height() == least
    box.setPlainText("\n".join("x" * (MIN_LINES + 1)))
    assert box.height() == least + line
    box.setPlainText("\n".join("x" * (MAX_LINES + 4)))
    assert box.height() == least + (MAX_LINES - MIN_LINES) * line
    box.setPlainText("word " * 60)
    qtbot.waitUntil(lambda: box.height() > least)
    box.clear()
    assert box.height() == least


@pytest.fixture
def utc() -> Iterator[None]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TZ", "UTC")
        time.tzset()
        yield
    time.tzset()


def test_a_byline_names_who_and_when_and_the_year_only_when_it_is_another(utc: None) -> None:
    assert byline("alex", "2020-03-01T09:30:00+00:00") == "alex · 1 Mar 2020 09:30"
    this_year = datetime.now(UTC).replace(month=1, day=2, hour=3, minute=4)
    assert byline("alex", this_year.isoformat()) == "alex · 2 Jan 03:04"
    assert byline("", "2020-03-01T09:30:00Z") == "1 Mar 2020 09:30"
    assert byline("alex", "") == "alex"
    assert byline("alex", "last week") == "alex · last week"


def test_the_list_shows_each_comment_as_written_over_its_byline(
    qtbot: QtBot, theme: ThemeManager, utc: None
) -> None:
    comments = CommentList(theme)
    qtbot.addWidget(comments)
    comments.set_comments(
        [
            Comment("Harsh brake", "alex", "2020-03-01T09:30:00+00:00"),
            Comment("<b>not bold</b>\nsecond line", "<i>sam</i>", ""),
        ]
    )
    assert comments.text() == (
        "Harsh brake\nalex · 1 Mar 2020 09:30\n<b>not bold</b>\nsecond line\n<i>sam</i>"
    )
    labels = comments.findChildren(QLabel)
    assert all(label.textFormat() == Qt.TextFormat.PlainText for label in labels)
    comments.set_comments([])
    assert comments.text() == ""


def test_the_list_is_painted_in_the_panels_color(qtbot: QtBot, theme: ThemeManager) -> None:
    panel = QWidget()
    panel.setObjectName("Panel")
    qtbot.addWidget(panel)
    comments = CommentList(theme)
    QVBoxLayout(panel).addWidget(CommentScroll(comments, theme))
    comments.set_comments([Comment("short")])
    panel.resize(300, 200)
    panel.show()
    corner = comments.mapTo(panel, QPoint(comments.width() - 2, 2))
    assert panel.grab().toImage().pixelColor(corner) == QColor(theme.palette.panel)
