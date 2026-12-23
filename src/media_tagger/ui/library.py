"""The file list on the left: model, filter, row painter and the panel around them.

**What you are working on stays put.** Filtering on "Untagged" and then tagging the file
on screen (or a selection of files) would make it vanish mid-look and shift the list under
the keyboard. The filter pins the current file and the selection; they drop out once you
move on.

**Refiltering is per row.** The filter role is the annotation role, so a tag change
re-checks only the rows whose annotation changed, not a 100 000-row list.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from enum import Enum
from html import escape

from PySide6.QtCore import (
    QAbstractListModel,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from media_tagger.core.media import MediaItem, MediaKind
from media_tagger.core.query import Query, parse
from media_tagger.core.taglog import EMPTY, Annotation, Comment
from media_tagger.core.tagset import TagSet
from media_tagger.core.workspace import Workspace
from media_tagger.media.thumbnails import ThumbnailCache
from media_tagger.theme import icons
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.keys import keep_keys
from media_tagger.ui.text import byline, plural

ItemRole = Qt.ItemDataRole.UserRole + 1
AnnotationRole = Qt.ItemDataRole.UserRole + 2
ThumbnailFailedRole = Qt.ItemDataRole.UserRole + 3
_Index = QModelIndex | QPersistentModelIndex

ROW_THUMB = 48
#: Past this many rows entering or leaving the pinned set, one full refilter is cheaper.
BULK_REFILTER = 500
#: A row's tooltip shows this many of the file's comments, the newest, each cut to
#: TOOLTIP_CHARS.
TOOLTIP_COMMENTS = 3
TOOLTIP_CHARS = 280


class QuickFilter(Enum):
    ALL = ("All files", None)
    UNTAGGED = ("Untagged", "untagged")
    TAGGED = ("Tagged", "tagged")
    UNREVIEWED = ("Not reviewed", "unreviewed")
    REVIEWED = ("Reviewed", "reviewed")
    COMMENTED = ("Commented", "commented")
    UNCOMMENTED = ("Not commented", "uncommented")
    IMAGES = ("Images", "image")
    VIDEOS = ("Videos", "video")

    @property
    def label(self) -> str:
        return self.value[0]

    @property
    def flag(self) -> str | None:
        return self.value[1]


class LibraryModel(QAbstractListModel):
    def __init__(self, thumbnails: ThumbnailCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._workspace: Workspace | None = None
        self._items: tuple[MediaItem, ...] = ()
        self._rows: dict[str, int] = {}
        self._rows_by_path: dict[str, int] = {}
        self._thumbnails = thumbnails
        thumbnails.changed.connect(self._thumbnail_changed)

    @property
    def workspace(self) -> Workspace | None:
        return self._workspace

    @property
    def tagset(self) -> TagSet:
        return self._workspace.tagset if self._workspace is not None else TagSet()

    def set_workspace(self, workspace: Workspace | None) -> None:
        self.beginResetModel()
        self._workspace = workspace
        self._items = workspace.items if workspace is not None else ()
        self._rows = {item.rel: row for row, item in enumerate(self._items)}
        self._rows_by_path = {str(item.path): row for row, item in enumerate(self._items)}
        self.endResetModel()

    def rowCount(self, parent: _Index = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        item = self._items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return item.name
        if role == Qt.ItemDataRole.ToolTipRole:
            return _tooltip(item.rel, self.annotation_at(index.row()).comments)
        if role == ItemRole:
            return item
        if role == AnnotationRole:
            return self.annotation_at(index.row())
        if role == Qt.ItemDataRole.DecorationRole:
            return self._thumbnails.get(item)
        if role == ThumbnailFailedRole:
            return self._thumbnails.failure(item) is not None
        return None

    def item_at(self, row: int) -> MediaItem:
        return self._items[row]

    def annotation_at(self, row: int) -> Annotation:
        if self._workspace is None:
            return EMPTY
        return self._workspace.annotation(self._items[row].rel)

    def row_of(self, rel: str) -> int:
        return self._rows.get(rel, -1)

    def touch(self, rels: Iterable[str]) -> None:
        """Tell views and the filter that these files' tags or review state changed.

        One signal per run of adjacent rows: tagging a 50 000-file selection is one signal,
        not 50 000.
        """
        rows = sorted({row for rel in rels if (row := self._rows.get(rel)) is not None})
        for first, last in _runs(rows):
            self.dataChanged.emit(self.index(first), self.index(last), [AnnotationRole])

    def _thumbnail_changed(self, path: str) -> None:
        row = self._rows_by_path.get(path)
        if row is not None:
            index = self.index(row)
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])


class LibraryFilter(QSortFilterProxyModel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFilterRole(AnnotationRole)
        self.setDynamicSortFilter(True)
        self._query = Query()
        self._quick = QuickFilter.ALL
        self._pinned: frozenset[str] = frozenset()

    @property
    def is_filtering(self) -> bool:
        return self._quick is not QuickFilter.ALL or self._query != Query()

    def set_query(self, query: Query) -> None:
        with self._rows_filter_change():
            self._query = query

    def set_quick(self, quick: QuickFilter) -> None:
        with self._rows_filter_change():
            self._quick = quick

    @property
    def pinned(self) -> frozenset[str]:
        return self._pinned

    def pin(self, rels: Iterable[str]) -> None:
        pinned = frozenset(rels)
        changed = pinned ^ self._pinned
        if len(changed) > BULK_REFILTER:
            with self._rows_filter_change():
                self._pinned = pinned
            return
        self._pinned = pinned
        source = self.sourceModel()
        if changed and isinstance(source, LibraryModel):
            source.touch(sorted(changed))

    @contextmanager
    def _rows_filter_change(self) -> Iterator[None]:
        """Brackets a change to what the filter accepts, as Qt asks, so views update in place."""
        self.beginFilterChange()
        try:
            yield
        finally:
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, source_row: int, source_parent: _Index) -> bool:
        source = self.sourceModel()
        assert isinstance(source, LibraryModel)
        item = source.item_at(source_row)
        if item.rel in self._pinned:
            return True
        query = self._query.with_flag(self._quick.flag)
        return query.matches(item, source.annotation_at(source_row))


class LibraryDelegate(QStyledItemDelegate):
    def __init__(self, theme: ThemeManager, model: LibraryModel, parent: QWidget) -> None:
        super().__init__(parent)
        self._theme = theme
        self._model = model

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        metrics = self._theme.metrics
        return QSize(option.rect.width(), metrics.px(ROW_THUMB) + 2 * metrics.pad(6))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        colors, metrics = self._theme.palette, self._theme.metrics
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect: QRect = option.rect
        pad = metrics.pad(6)
        state = option.state
        if state & QStyle.StateFlag.State_Selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.selection))
            painter.drawRoundedRect(
                QRectF(rect.adjusted(2, 1, -2, -1)), metrics.px(5), metrics.px(5)
            )
        elif state & QStyle.StateFlag.State_MouseOver:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.raised))
            painter.drawRoundedRect(
                QRectF(rect.adjusted(2, 1, -2, -1)), metrics.px(5), metrics.px(5)
            )
        thumb_h = metrics.px(ROW_THUMB)
        thumb = QRect(rect.left() + pad + 2, rect.top() + pad, round(thumb_h * 4 / 3), thumb_h)
        item: MediaItem = index.data(ItemRole)
        self._paint_thumbnail(painter, thumb, item, index)
        selected = bool(state & QStyle.StateFlag.State_Selected)
        text_color = QColor(colors.on_selection if selected else colors.text)
        dim_color = QColor(colors.on_selection if selected else colors.text_dim)
        if selected:
            dim_color.setAlphaF(0.75)
        annotation: Annotation = index.data(AnnotationRole)
        left = thumb.right() + pad + metrics.px(2)
        right = rect.right() - pad - 2
        check_size = metrics.px(16)
        if annotation.reviewed:
            check = icons.pixmap(
                "reviewed", colors.success, check_size, painter.device().devicePixelRatioF()
            )
            painter.drawPixmap(right - check_size, rect.center().y() - check_size // 2, check)
            right -= check_size + pad
        if annotation.comments:
            bubble = icons.pixmap(
                "comment", dim_color, check_size, painter.device().devicePixelRatioF()
            )
            painter.drawPixmap(right - check_size, rect.center().y() - check_size // 2, bubble)
            right -= check_size + pad
        name_font = QFont(option.font)
        name_font.setBold(True)
        line = QFontMetrics(name_font).height()
        top = rect.center().y() - line
        painter.setFont(name_font)
        painter.setPen(text_color)
        elided = QFontMetrics(name_font).elidedText(
            item.name, Qt.TextElideMode.ElideMiddle, right - left
        )
        painter.drawText(
            QRect(left, top, right - left, line), Qt.AlignmentFlag.AlignVCenter, elided
        )
        self._paint_tags(
            painter,
            QRect(left, top + line + metrics.px(2), right - left, line),
            annotation,
            dim_color,
            option.font,
        )
        painter.restore()

    def _paint_thumbnail(
        self, painter: QPainter, box: QRect, item: MediaItem, index: _Index
    ) -> None:
        colors, metrics = self._theme.palette, self._theme.metrics
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(box), metrics.px(4), metrics.px(4))
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(box, QColor(colors.canvas))
        image: QImage | None = index.data(Qt.ItemDataRole.DecorationRole)
        if image is not None and not image.isNull():
            scaled = image.size().scaled(box.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRect(0, 0, scaled.width(), scaled.height())
            target.moveCenter(box.center())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawImage(target, image)
        else:
            failed = bool(index.data(ThumbnailFailedRole))
            name = "broken" if failed else ("video" if item.kind is MediaKind.VIDEO else "image")
            size = round(box.height() * 0.5)
            glyph = icons.pixmap(name, colors.text_dim, size, painter.device().devicePixelRatioF())
            painter.drawPixmap(box.center().x() - size // 2, box.center().y() - size // 2, glyph)
        if item.kind is MediaKind.VIDEO and image is not None:
            size = metrics.px(14)
            badge = QRect(
                box.left() + metrics.px(3), box.bottom() - size - metrics.px(3), size, size
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 160))
            painter.drawRoundedRect(QRectF(badge), metrics.px(3), metrics.px(3))
            play = icons.pixmap("play", "#ffffff", size - 2, painter.device().devicePixelRatioF())
            painter.drawPixmap(badge.left() + 1, badge.top() + 1, play)
        painter.restore()

    def _paint_tags(
        self, painter: QPainter, rect: QRect, annotation: Annotation, dim: QColor, base: QFont
    ) -> None:
        metrics = self._theme.metrics
        font = QFont(base)
        font.setPointSizeF(max(1.0, base.pointSizeF() * 0.9))
        painter.setFont(font)
        fm = QFontMetrics(font)
        if not annotation.tags:
            painter.setPen(dim)
            painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter, "untagged")
            return
        tagset = self._model.tagset
        order = {tag.id: i for i, tag in enumerate(tagset.tags)}
        x = rect.left()
        dot = metrics.px(8)
        for tag_id in sorted(annotation.tags, key=lambda t: (order.get(t, len(order)), t)):
            tag = tagset.get(tag_id)
            label = tag.name if tag else tag_id
            width = dot + metrics.px(4) + fm.horizontalAdvance(label)
            if x + width > rect.right():
                painter.setPen(dim)
                painter.drawText(
                    QRect(x, rect.top(), rect.right() - x, rect.height()),
                    Qt.AlignmentFlag.AlignVCenter,
                    "…",
                )
                return
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tag.color if tag else "#888888"))
            painter.drawEllipse(QRectF(x, rect.center().y() - dot / 2, dot, dot))
            painter.setPen(dim)
            painter.drawText(
                QRect(x + dot + metrics.px(4), rect.top(), width, rect.height()),
                Qt.AlignmentFlag.AlignVCenter,
                label,
            )
            x += width + metrics.px(10)


class LibraryPanel(QWidget):
    """``current_changed(rel)`` fires with "" when the list empties."""

    current_changed = Signal(str)
    selection_changed = Signal()

    def __init__(
        self, theme: ThemeManager, thumbnails: ThumbnailCache, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        self._theme = theme
        self.model = LibraryModel(thumbnails, self)
        self.proxy = LibraryFilter(self)
        self.proxy.setSourceModel(self.model)

        title = QLabel("LIBRARY")
        title.setObjectName("PanelTitle")
        self._count = QLabel()
        self._count.setObjectName("Dim")
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._count)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter…")
        # Only a click or Ctrl+F: a text field that took focus by itself would swallow tag keys.
        self.filter_edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.filter_edit.setToolTip(
            "Words match file paths; -word excludes.\n"
            "#tag or -#tag: has or lacks a tag.\n"
            "comment:word or -comment:word: a comment has the word, or none does.\n"
            "is:tagged, is:untagged, is:reviewed, is:unreviewed,\n"
            "is:commented, is:uncommented, is:image, is:video"
        )
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.textChanged.connect(self._query_changed)
        self.filter_edit.returnPressed.connect(self.view_focus)
        keep_keys(self.filter_edit, on_escape=self.view_focus)
        self.quick = QComboBox()
        self.quick.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        for quick in QuickFilter:
            self.quick.addItem(quick.label, quick)
        self.quick.currentIndexChanged.connect(self._quick_changed)
        filters = QHBoxLayout()
        filters.setContentsMargins(0, 0, 0, 0)
        filters.addWidget(self.filter_edit, 1)
        filters.addWidget(self.quick)

        self.view = QListView()
        self.view.setModel(self.proxy)
        self.view.setItemDelegate(LibraryDelegate(theme, self.model, self.view))
        self.view.setUniformItemSizes(True)
        self.view.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        self.view.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.view.setMouseTracking(True)
        self.view.selectionModel().currentChanged.connect(self._current_changed)
        self.view.selectionModel().selectionChanged.connect(self._selection_changed)

        self._empty = QLabel()
        self._empty.setObjectName("Dim")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        self._top = QVBoxLayout()
        self._top.addLayout(header)
        self._top.addLayout(filters)
        layout.addLayout(self._top)
        layout.addWidget(self.view, 1)
        layout.addWidget(self._empty, 1)
        self.proxy.rowsInserted.connect(self._update_counts)
        self.proxy.rowsRemoved.connect(self._update_counts)
        self.proxy.modelReset.connect(self._update_counts)
        theme.changed.connect(self._apply_theme)
        self._apply_theme()
        self._update_counts()

    def set_workspace(self, workspace: Workspace | None) -> None:
        self.proxy.pin(())
        self.model.set_workspace(workspace)
        self._query_changed(self.filter_edit.text())
        self._update_counts()

    def current_rel(self) -> str:
        index = self.view.currentIndex()
        return self._rel(index) if index.isValid() else ""

    def selected_rows(self) -> list[int]:
        return sorted(index.row() for index in self.view.selectionModel().selectedRows())

    def selected_rels(self) -> list[str]:
        return [self._rel(self.proxy.index(row, 0)) for row in self.selected_rows()]

    def rels_from(self, start: int, step: int = 1) -> Iterator[str]:
        """Files in list order from row ``start``, going down (``step`` 1) or up (-1)."""
        row = start
        while 0 <= row < self.proxy.rowCount():
            yield self._rel(self.proxy.index(row, 0))
            row += step

    def current_row(self) -> int:
        return self.view.currentIndex().row()

    def row_count(self) -> int:
        return self.proxy.rowCount()

    def set_current(self, rel: str) -> bool:
        """Make ``rel`` the current, only selected file, showing it even if filtered out."""
        source_row = self.model.row_of(rel)
        if source_row < 0:
            return False
        self.proxy.pin(self.proxy.pinned | {rel})
        index = self.proxy.mapFromSource(self.model.index(source_row))
        if not index.isValid():
            return False
        self.view.selectionModel().setCurrentIndex(
            index, QItemSelectionModel.SelectionFlag.ClearAndSelect
        )
        self.view.scrollTo(index)
        return True

    def set_current_row(self, row: int, *, extend: bool = False) -> None:
        count = self.proxy.rowCount()
        if count == 0:
            return
        target = self.proxy.index(max(0, min(row, count - 1)), 0)
        if not extend:
            self.set_current(self._rel(target))
            return
        model = self.view.selectionModel()
        anchor = model.currentIndex()
        span = QItemSelection(anchor if anchor.isValid() else target, target)
        model.select(span, QItemSelectionModel.SelectionFlag.Select)
        model.setCurrentIndex(target, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.view.scrollTo(target)

    def select_all(self) -> None:
        current = self.view.currentIndex()
        self.view.selectAll()
        if current.isValid():
            self.view.selectionModel().setCurrentIndex(
                current, QItemSelectionModel.SelectionFlag.NoUpdate
            )

    def refresh(self, rels: list[str]) -> None:
        self.model.touch(rels)
        self._update_counts()

    def tagset_changed(self) -> None:
        """Re-read ``#tag`` words in the filter and repaint rows with the new names."""
        self._query_changed(self.filter_edit.text())
        self.view.viewport().update()

    def view_focus(self) -> None:
        self.view.setFocus()

    def focus_filter(self) -> None:
        self.filter_edit.setFocus()
        self.filter_edit.selectAll()

    def _rel(self, index: _Index) -> str:
        item: MediaItem = index.data(ItemRole)
        return item.rel

    def _current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self._sync_pins()
        self.current_changed.emit(self._rel(current) if current.isValid() else "")

    def _selection_changed(self) -> None:
        self._sync_pins()
        self.selection_changed.emit()

    def _sync_pins(self) -> None:
        current = self.current_rel()
        self.proxy.pin([*self.selected_rels(), current] if current else self.selected_rels())

    def _query_changed(self, text: str) -> None:
        current = self.current_rel()
        self.proxy.set_query(parse(text, self.model.tagset))
        self._restore_current(current)

    def _quick_changed(self, _index: int) -> None:
        current = self.current_rel()
        self.proxy.set_quick(self.quick.currentData())
        self._restore_current(current)

    def _restore_current(self, rel: str) -> None:
        if rel and not self.set_current(rel) and self.proxy.rowCount():
            self.set_current_row(0)
        self._update_counts()

    def _update_counts(self) -> None:
        total, shown = self.model.rowCount(), self.proxy.rowCount()
        self._count.setText(
            f"{shown} of {total}"
            if self.proxy.is_filtering
            else plural(total, "file")
            if total
            else ""
        )
        has_rows = shown > 0
        self.view.setVisible(has_rows)
        self._empty.setVisible(not has_rows)
        if self.model.workspace is None:
            self._empty.setText("No folder open")
        elif total == 0:
            self._empty.setText("No images or videos here")
        else:
            self._empty.setText("Nothing matches the filter")

    def _apply_theme(self) -> None:
        metrics = self._theme.metrics
        self._top.setContentsMargins(metrics.pad(8), 0, metrics.pad(8), metrics.pad(8))
        self._top.setSpacing(metrics.pad(4))
        self.view.doItemsLayout()


def _tooltip(rel: str, comments: tuple[Comment, ...]) -> str:
    """The file's path and its newest comments, each over who wrote it and when: rich text,
    so a long comment wraps."""
    if not comments:
        return rel
    shown = comments[-TOOLTIP_COMMENTS:]
    parts = [_html(rel)]
    if len(comments) > len(shown):
        parts.append(f"<i>{plural(len(comments) - len(shown), 'earlier comment')}</i>")
    for comment in shown:
        text = comment.text
        if len(text) > TOOLTIP_CHARS:
            text = text[: TOOLTIP_CHARS - 1].rstrip() + "…"
        parts.append(f"{_html(text)}<br><i>{_html(byline(comment.by, comment.at))}</i>")
    return "<qt>" + "<br><br>".join(parts) + "</qt>"


def _html(text: str) -> str:
    return escape(text).replace("\n", "<br>")


def _runs(rows: list[int]) -> Iterator[tuple[int, int]]:
    """(first, last) of each run of consecutive numbers in sorted, distinct ``rows``."""
    for _, group in itertools.groupby(enumerate(rows), key=lambda pair: pair[1] - pair[0]):
        run = [row for _, row in group]
        yield run[0], run[-1]
