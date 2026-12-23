"""The tag panel's comments: the on-screen file's list, and the box a new one is written in.

**Keys.** The box takes clicks only, so digit keys keep tagging; an action (Ctrl+M) puts
the keys in it. Enter adds the comment, Ctrl+Enter adds it to every selected file and
Escape drops it: the window binds all three, so the box claims Enter and Return with any
modifiers, and Escape. Shift+Enter starts a new line, and Tab moves on instead of typing.

**Leaving saves.** When the keys go to another part of the window with text in the box, it
says so (``left``) and the window adds the text to the files it was typed for. Switching
to another app, a menu or the box's own context menu is only a look away: the text waits.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QFocusEvent, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QLabel, QPlainTextEdit, QScrollArea, QVBoxLayout, QWidget

from media_tagger.core.taglog import Comment
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.text import byline

MIN_LINES = 2
MAX_LINES = 6
#: The tallest the list grows before it scrolls, before interface zoom.
MAX_LIST_HEIGHT = 240

_ENTER = frozenset({Qt.Key.Key_Return, Qt.Key.Key_Enter})
_LOOK_AWAY = frozenset(
    {
        Qt.FocusReason.ActiveWindowFocusReason,
        Qt.FocusReason.PopupFocusReason,
        Qt.FocusReason.MenuBarFocusReason,
    }
)
_CTRL, _SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier


class CommentBox(QPlainTextEdit):
    #: Enter, or Ctrl+Enter (True): add the text, the latter to every selected file.
    submitted = Signal(bool)
    #: Escape: drop the text.
    cancelled = Signal()
    #: The keys went to another part of the window, with text in the box.
    left = Signal()
    #: The box took the keys, to start a comment.
    entered = Signal()

    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._theme = theme
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().documentLayout().documentSizeChanged.connect(self._fit)
        theme.changed.connect(self._fit)
        self._fit()

    def text(self) -> str:
        return self.toPlainText()

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and (event.key() in _ENTER or event.key() == Qt.Key.Key_Escape)
        ):
            event.accept()
            return True
        return handled

    def keyPressEvent(self, event: QKeyEvent) -> None:
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if event.key() in _ENTER:
            if modifiers == _SHIFT:
                self.insertPlainText("\n")
            elif modifiers in (Qt.KeyboardModifier.NoModifier, _CTRL):
                self.submitted.emit(modifiers == _CTRL)
        elif event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        if event.reason() not in _LOOK_AWAY:
            self.entered.emit()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if event.reason() not in _LOOK_AWAY and self.text().strip():
            self.left.emit()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit()

    def _fit(self) -> None:
        """As tall as its lines, from MIN_LINES to MAX_LINES; it scrolls past that.

        The size counts wrapped lines. A style sheet's border and padding are contents
        margins, which only polishing sets.
        """
        self.ensurePolished()
        lines = min(max(round(self.document().size().height()), MIN_LINES), MAX_LINES)
        margins = self.contentsMargins()
        chrome = 2 * self.document().documentMargin() + margins.top() + margins.bottom()
        self.setFixedHeight(round(lines * self.fontMetrics().lineSpacing() + chrome))


class CommentList(QWidget):
    """A file's comments, oldest first, each over a dim line naming who wrote it and when."""

    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # The panel's color, from the style sheet, which paints a subclass only when asked.
        self.setObjectName("Panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._theme = theme
        self._comments: tuple[Comment, ...] = ()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        theme.changed.connect(self._build)

    @property
    def comments(self) -> tuple[Comment, ...]:
        return self._comments

    def set_comments(self, comments: Sequence[Comment]) -> None:
        if tuple(comments) != self._comments:
            self._comments = tuple(comments)
            self._build()

    def text(self) -> str:
        """The list as it reads on screen, a line per label."""
        labels = (item.widget() for item in map(self._layout.itemAt, range(self._layout.count())))
        return "\n".join(label.text() for label in labels if isinstance(label, QLabel))

    def _build(self) -> None:
        while (item := self._layout.takeAt(0)) is not None:
            if (widget := item.widget()) is not None:
                widget.deleteLater()
        gap = self._theme.metrics.pad(8)
        for index, comment in enumerate(self._comments):
            text = QLabel(comment.text)
            text.setTextFormat(Qt.TextFormat.PlainText)
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            who = QLabel(byline(comment.by, comment.at))
            who.setTextFormat(Qt.TextFormat.PlainText)
            who.setObjectName("Dim")
            who.setContentsMargins(0, 0, 0, gap if index < len(self._comments) - 1 else 0)
            self._layout.addWidget(text)
            self._layout.addWidget(who)


class CommentScroll(QScrollArea):
    """Holds the list: as tall as its comments, up to MAX_LIST_HEIGHT, then scrolling."""

    def __init__(self, comments: CommentList, theme: ThemeManager) -> None:
        super().__init__()
        self._theme = theme
        self.setWidget(comments)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), self._fitting_height())

    def fit(self) -> None:
        self.setMaximumHeight(self._fitting_height())
        self.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.fit()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # New labels join the list's layout only once shown, a turn of the event loop
        # later, which asks the layout for another pass.
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.fit()
        return super().eventFilter(watched, event)

    def _fitting_height(self) -> int:
        widget = self.widget()
        width = self.viewport().width()
        content = (
            widget.heightForWidth(width)
            if widget.hasHeightForWidth()
            else widget.sizeHint().height()
        )
        tallest = self._theme.metrics.px(MAX_LIST_HEIGHT)
        return min(max(content, 0), tallest) + 2 * self.frameWidth()
