"""The panel on the right: the tag set as clickable rows, quick add, review, comments and
file details.

A row shows a tag's state for the files the next key press would change: checked when
they all have it, half-filled when only some do. The comments are the on-screen file's,
even with several selected.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QHelpEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from media_tagger.core.taglog import Comment
from media_tagger.core.tagset import DEFAULT_SET_NAME, Tag
from media_tagger.theme import icons
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.comments import CommentBox, CommentList, CommentScroll
from media_tagger.ui.keys import keep_keys

REVIEWED_MEANS = (
    "Reviewed means you're done with this file.\n"
    "A reviewed file with no tags was checked and nothing applies."
)


@dataclass(frozen=True, slots=True)
class TagRow:
    tag: Tag
    key: str | None
    state: Qt.CheckState
    count: int


def _readable_on(color: str) -> str:
    background = QColor(color)
    luminance = 0.299 * background.red() + 0.587 * background.green() + 0.114 * background.blue()
    return "#111111" if luminance > 150 else "#ffffff"


class TagList(QWidget):
    toggled = Signal(str)

    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._theme = theme
        self._rows: list[TagRow] = []
        self._hover = -1
        self._editable = True
        theme.changed.connect(self._relayout)

    def set_rows(self, rows: list[TagRow]) -> None:
        self._rows = rows
        self._relayout()

    def set_editable(self, editable: bool) -> None:
        self._editable = editable
        self.update()

    def row_height(self) -> int:
        return QFontMetrics(self.font()).height() + 2 * self._theme.metrics.pad(7)

    def sizeHint(self) -> QSize:
        return QSize(self._theme.metrics.px(200), len(self._rows) * self.row_height())

    def minimumSizeHint(self) -> QSize:
        return QSize(self._theme.metrics.px(80), self.sizeHint().height())

    def paintEvent(self, event: QPaintEvent) -> None:
        colors, metrics = self._theme.palette, self._theme.metrics
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        height, pad = self.row_height(), metrics.pad(10)
        bold = QFont(self.font())
        bold.setBold(True)
        small = QFont(self.font())
        small.setPointSizeF(max(1.0, self.font().pointSizeF() * 0.85))
        for index, row in enumerate(self._rows):
            rect = QRect(0, index * height, self.width(), height)
            if index == self._hover and self._editable:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(colors.raised))
                painter.drawRoundedRect(
                    QRectF(rect.adjusted(4, 1, -4, -1)), metrics.px(5), metrics.px(5)
                )
            box_size = metrics.px(18)
            box = QRectF(pad, rect.center().y() - box_size / 2 + 1, box_size, box_size)
            self._paint_box(painter, box, row)
            x = round(box.right()) + metrics.pad(8)
            if row.key:
                painter.setFont(small)
                key_width = QFontMetrics(small).horizontalAdvance(row.key) + 2 * metrics.px(5)
                badge = QRectF(x, rect.center().y() - metrics.px(9), key_width, metrics.px(18))
                painter.setPen(QColor(colors.border))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(badge, metrics.px(4), metrics.px(4))
                painter.setPen(QColor(colors.text_dim))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, row.key)
                x = round(badge.right()) + metrics.pad(8)
            count_text = str(row.count) if row.count else ""
            count_width = QFontMetrics(self.font()).horizontalAdvance(count_text)
            painter.setFont(bold if row.state != Qt.CheckState.Unchecked else self.font())
            painter.setPen(QColor(colors.text if self._editable else colors.text_dim))
            name_width = self.width() - x - count_width - 2 * pad
            name = QFontMetrics(painter.font()).elidedText(
                row.tag.name, Qt.TextElideMode.ElideRight, name_width
            )
            painter.drawText(
                QRect(x, rect.top(), name_width, height), Qt.AlignmentFlag.AlignVCenter, name
            )
            painter.setFont(self.font())
            painter.setPen(QColor(colors.text_dim))
            painter.drawText(
                QRect(self.width() - pad - count_width, rect.top(), count_width, height),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                count_text,
            )

    def _paint_box(self, painter: QPainter, box: QRectF, row: TagRow) -> None:
        metrics = self._theme.metrics
        color = QColor(row.tag.color)
        radius = metrics.px(4)
        if row.state == Qt.CheckState.Checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(box, radius, radius)
            check = icons.pixmap(
                "check", _readable_on(row.tag.color), round(box.width()), self.devicePixelRatioF()
            )
            painter.drawPixmap(box.topLeft(), check)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        if row.state == Qt.CheckState.PartiallyChecked:
            faded = QColor(color)
            faded.setAlpha(110)
            painter.setBrush(faded)
            painter.drawRoundedRect(box, radius, radius)
            painter.setBrush(color)
            bar = metrics.px(3)
            painter.drawRoundedRect(
                QRectF(box.left() + bar, box.center().y() - bar / 2, box.width() - 2 * bar, bar),
                1,
                1,
            )
            return
        outline = painter.pen()
        outline.setColor(color)
        outline.setWidthF(max(1.5, metrics.px(2)))
        outline.setStyle(Qt.PenStyle.SolidLine)
        painter.setPen(outline)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        inset = outline.widthF() / 2
        painter.drawRoundedRect(box.adjusted(inset, inset, -inset, -inset), radius, radius)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        row = self._row_at(event.position().y())
        if row != self._hover:
            self._hover = row
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if row >= 0 and self._editable
                else Qt.CursorShape.ArrowCursor
            )
            self.update()

    def leaveEvent(self, event: QEvent) -> None:
        self._hover = -1
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        row = self._row_at(event.position().y())
        if event.button() == Qt.MouseButton.LeftButton and row >= 0 and self._editable:
            self.toggled.emit(self._rows[row].tag.id)

    def event(self, event: QEvent) -> bool:
        if isinstance(event, QHelpEvent) and event.type() == QEvent.Type.ToolTip:
            row = self._row_at(event.pos().y())
            if row >= 0:
                tag = self._rows[row]
                hint = f"Press {tag.key} to toggle" if tag.key else "Click to toggle"
                text = f"{tag.tag.description}\n{hint}" if tag.tag.description else hint
                QToolTip.showText(event.globalPos(), text, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def _row_at(self, y: float) -> int:
        row = int(y // max(1, self.row_height()))
        return row if 0 <= row < len(self._rows) else -1

    def _relayout(self) -> None:
        self.updateGeometry()
        self.setFixedHeight(len(self._rows) * self.row_height())
        self.update()


class TagPanel(QWidget):
    toggled = Signal(str)
    add_requested = Signal(str)
    edit_requested = Signal()
    reviewed_clicked = Signal()

    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        self._theme = theme

        title = QLabel("TAGS")
        title.setObjectName("PanelTitle")
        self._set_name = QLabel()
        self._set_name.setObjectName("Dim")
        self._edit = QToolButton()
        self._edit.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._edit.clicked.connect(self.edit_requested)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addWidget(self._set_name, 1)
        header.addWidget(self._edit)

        self._targets = QLabel()
        self._targets.setObjectName("Dim")

        self.list = TagList(theme)
        self.list.toggled.connect(self.toggled)
        self._hint = QLabel()
        self._hint.setObjectName("Dim")
        self._hint.setWordWrap(True)
        holder = QWidget()
        holder.setObjectName("Panel")
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.addWidget(self.list)
        holder_layout.addWidget(self._hint)
        holder_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(holder)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.add_edit = QLineEdit()
        self.add_edit.setPlaceholderText("Add a tag…")
        self.add_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.add_edit.returnPressed.connect(self._add)
        keep_keys(self.add_edit, on_escape=self.add_edit.clearFocus)

        self.reviewed = QPushButton("Mark reviewed")
        self.reviewed.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.reviewed.setCheckable(True)
        self.reviewed.clicked.connect(self.reviewed_clicked)

        info_title = QLabel("FILE")
        info_title.setObjectName("PanelTitle")
        self._info = QFormLayout()
        self._info.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self._info.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        comments_title = QLabel("COMMENTS")
        comments_title.setObjectName("PanelTitle")
        self.comments = CommentList(theme)
        self._comment_scroll = CommentScroll(self.comments, theme)
        self.comment_box = CommentBox(theme)
        self.comment_box.setPlaceholderText("Add a comment…")
        self._selected = 0
        self.all_selected = QCheckBox()
        # Taking no keys, a click on it never counts as leaving the comment box.
        self.all_selected.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.all_selected.toggled.connect(self._show_comment_keys)
        self._comment_keys = QLabel()
        self._comment_keys.setObjectName("Dim")
        self._comment_keys.setWordWrap(True)
        self._comments_body = QVBoxLayout()
        self._comments_body.addWidget(self._comment_scroll)
        self._comments_body.addWidget(self.comment_box)
        self._comments_body.addWidget(self.all_selected)
        self._comments_body.addWidget(self._comment_keys)

        self._body = QVBoxLayout()
        self._body.addWidget(self._targets)
        self._body.addWidget(scroll, 1)
        self._body.addWidget(self.add_edit)
        self._body.addWidget(self.reviewed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._header = header
        layout.addLayout(header)
        layout.addLayout(self._body, 1)
        layout.addWidget(comments_title)
        layout.addLayout(self._comments_body)
        layout.addWidget(info_title)
        self._info_box = QWidget()
        self._info_box.setLayout(self._info)
        layout.addWidget(self._info_box)
        self.set_key_hints("", "", "")
        self.set_comments((), 0)
        theme.changed.connect(self._apply_theme)
        self._apply_theme()

    def set_tags(self, rows: list[TagRow], set_name: str) -> None:
        self.list.set_rows(rows)
        self._hint.setVisible(not rows)
        self._set_name.setText(set_name if rows and set_name != DEFAULT_SET_NAME else "")

    def set_targets(self, count: int, reviewed: Qt.CheckState) -> None:
        self._targets.setText(f"Applies to {count} selected files" if count > 1 else "")
        self._targets.setVisible(count > 1)
        self.reviewed.setEnabled(count > 0 and self.add_edit.isEnabled())
        self.comment_box.setEnabled(count > 0 and self.add_edit.isEnabled())
        self.reviewed.setChecked(reviewed == Qt.CheckState.Checked)
        self.reviewed.setText(
            {
                Qt.CheckState.Checked: "Reviewed",
                Qt.CheckState.PartiallyChecked: "Some reviewed",
            }.get(reviewed, "Mark reviewed")
        )
        self.add_edit.setPlaceholderText(
            "Add a tag to the selected files…"
            if count > 1
            else "Add a tag to this file…"
            if count
            else "Add a tag…"
        )

    def set_key_hints(self, edit_tagset: str, review_next: str, toggle_reviewed: str) -> None:
        """Name the keys bound to these commands in the hints; "" leaves a key out."""
        self._edit.setToolTip(f"Edit tag set ({edit_tagset})" if edit_tagset else "Edit tag set")
        or_press = f", or press {edit_tagset}" if edit_tagset else ""
        self._hint.setText(f"No tags yet. Type a name below and press Enter{or_press}.")
        reviewed = [f"{review_next} marks reviewed and moves on"] if review_next else []
        if toggle_reviewed:
            reviewed.append(f"{toggle_reviewed} toggles")
        keys = f"\n{'; '.join(reviewed)}" if reviewed else ""
        self.reviewed.setToolTip(REVIEWED_MEANS + keys)

    def set_editable(self, editable: bool) -> None:
        self.list.set_editable(editable)
        self.add_edit.setEnabled(editable)
        self.reviewed.setEnabled(editable)
        self._edit.setEnabled(editable)
        self.comment_box.setEnabled(editable)
        self.comment_box.setPlaceholderText("Add a comment…" if editable else "View only")
        self.all_selected.setEnabled(editable)

    def set_comments(self, comments: Sequence[Comment], selected: int) -> None:
        """Show the on-screen file's ``comments``. With more than one file ``selected``, the
        checkbox offers Enter to all of them."""
        self.comments.set_comments(comments)
        self._comment_scroll.setVisible(bool(comments))
        self._comment_scroll.fit()
        self._selected = selected
        self.all_selected.setText(f"All {selected} selected")
        self.all_selected.setVisible(selected > 1)
        self._comment_keys.setVisible(selected > 1)
        self._show_comment_keys()

    def comment_everywhere(self) -> bool:
        """Whether Enter adds the comment to every selected file."""
        return self._selected > 1 and self.all_selected.isChecked()

    def focus_comment(self) -> None:
        self.comment_box.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _show_comment_keys(self) -> None:
        self._comment_keys.setText(
            f"Enter adds to all {self._selected} selected"
            if self.all_selected.isChecked()
            else f"Enter adds to this file, Ctrl+Enter to all {self._selected} selected"
        )

    def set_info(self, rows: list[tuple[str, str]]) -> None:
        while self._info.rowCount():
            self._info.removeRow(0)
        for key, value in rows:
            label = QLabel(key)
            label.setObjectName("Dim")
            field = QLabel(value)
            field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            field.setWordWrap(True)
            self._info.addRow(label, field)

    def focus_add(self) -> None:
        self.add_edit.setFocus()

    def _add(self) -> None:
        name = self.add_edit.text().strip()
        if name:
            self.add_requested.emit(name)
        self.add_edit.clear()

    def _apply_theme(self) -> None:
        colors, metrics = self._theme.palette, self._theme.metrics
        self._edit.setIcon(icons.icon("edit", colors.text, metrics.px(16)))
        self._edit.setIconSize(QSize(metrics.px(16), metrics.px(16)))
        self.reviewed.setIcon(icons.icon("check", colors.text, metrics.px(16)))
        self._header.setContentsMargins(0, 0, metrics.pad(6), 0)
        self._body.setContentsMargins(metrics.pad(8), 0, metrics.pad(8), metrics.pad(8))
        self._body.setSpacing(metrics.pad(6))
        self._comments_body.setContentsMargins(metrics.pad(8), 0, metrics.pad(8), metrics.pad(8))
        self._comments_body.setSpacing(metrics.pad(6))
        self._comment_scroll.fit()
        self._info.setContentsMargins(metrics.pad(8), 0, metrics.pad(8), metrics.pad(10))
        self._info.setVerticalSpacing(metrics.pad(3))
        self._info.setHorizontalSpacing(metrics.pad(10))
