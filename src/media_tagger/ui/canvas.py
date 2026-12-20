"""The media view: an image or video frame with zoom, pan and the tag overlay.

Painted by hand rather than with QLabel or QVideoWidget, so stills and video frames share
one path for zoom, pan, backdrop and overlay. A crop rule (``core.crop``) picks the part
of each picture to show, and zoom, pan and the overlay all work on that part.

The overlay answers "what does this file have?" at a glance, over any picture: a chip per
tag in the tag's colour with its key, a strip of tag colours along the top edge of the
media, a "Reviewed" badge, and the file's place in the list. Each change flashes a short
toast in the middle, so a key press is confirmed without looking away from the media.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from media_tagger.core.crop import CropRule, CropRuleError
from media_tagger.theme import icons
from media_tagger.theme.appearance import Backdrop
from media_tagger.theme.manager import ThemeManager

ZOOM_STEP = 1.25
#: Device pixels per image pixel at the closest zoom.
MAX_ZOOM = 32.0
#: Zooming out stops at this fraction of the size that fits.
MIN_ZOOM_OF_FIT = 0.25
LOADING_DELAY_MS = 250
TOAST_MS = 1300


@dataclass(frozen=True, slots=True)
class OverlayTag:
    name: str
    color: str
    key: str | None


@dataclass(frozen=True, slots=True)
class Overlay:
    tags: tuple[OverlayTag, ...]
    reviewed: bool
    position: str
    name: str


class _Mode(Enum):
    MESSAGE = auto()
    LOADING = auto()
    MEDIA = auto()


class MediaCanvas(QWidget):
    zoom_changed = Signal(str)
    #: The crop on show changed, or the rule failed on a new frame size: see crop, crop_error.
    crop_changed = Signal()

    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumSize(160, 120)
        self._theme = theme
        self._mode = _Mode.MESSAGE
        self._image: QImage | None = None
        self._message: tuple[str | None, str, str] = (None, "", "")
        self._fit = True
        self._scale = 1.0
        self._pan = QPointF()
        self._drag_from: QPointF | None = None
        self._overlay: Overlay | None = None
        self._overlay_visible = True
        self._crop_rule: CropRule | None = None
        self._crop: QRect | None = None
        self._crop_error = ""
        self._crop_size: tuple[int, int] | None = None
        self._checker: QPixmap | None = None
        self._toast_text = ""
        self._toast_color = ""
        self._toast_opacity = 0.0
        self._toast = QVariantAnimation(self)
        self._toast.setStartValue(1.0)
        self._toast.setEndValue(0.0)
        self._toast.setDuration(TOAST_MS)
        self._toast.setEasingCurve(QEasingCurve.Type.InQuart)
        self._toast.valueChanged.connect(self._set_toast_opacity)
        self._loading_timer = QTimer(self)
        self._loading_timer.setSingleShot(True)
        self._loading_timer.setInterval(LOADING_DELAY_MS)
        self._loading_timer.timeout.connect(self.update)
        theme.changed.connect(self._on_theme)

    @property
    def image(self) -> QImage | None:
        return self._image

    @property
    def crop_rule(self) -> CropRule | None:
        return self._crop_rule

    @property
    def crop(self) -> QRect | None:
        """The part of the picture on show, or None for all of it."""
        return self._crop

    @property
    def crop_error(self) -> str:
        """Why the crop rule failed on this frame size, or ""."""
        return self._crop_error

    def set_crop_rule(self, rule: CropRule | None) -> None:
        if rule == self._crop_rule:
            return
        self._crop_rule = rule
        self._crop_size = None
        self._update_crop()
        self.zoom_fit()

    @property
    def message(self) -> str:
        """The title of the message on show, or "" while media or loading is shown."""
        return self._message[1] if self._mode is _Mode.MESSAGE else ""

    def show_message(self, title: str, detail: str = "", *, icon: str | None = None) -> None:
        self._message = (icon, title, detail)
        self._set_mode(_Mode.MESSAGE)

    def show_error(self, detail: str) -> None:
        self.show_message("Can't show this file", detail, icon="broken")

    def show_loading(self) -> None:
        """Show "Loading…", unless the media arrives within ``LOADING_DELAY_MS``."""
        self._set_mode(_Mode.LOADING)
        self._loading_timer.start()

    def show_image(self, image: QImage, *, new_media: bool) -> None:
        """Show ``image``; ``new_media`` resets zoom and pan, a next video frame keeps them."""
        self._image = image
        self._mode = _Mode.MEDIA
        self._loading_timer.stop()
        self._update_crop()
        if new_media:
            self._fit = True
            self._pan = QPointF()
        self._clamp_pan()
        self._emit_zoom()
        self.update()

    def set_overlay(self, overlay: Overlay | None) -> None:
        self._overlay = overlay
        self.update()

    def set_overlay_visible(self, visible: bool) -> None:
        self._overlay_visible = visible
        self.update()

    def toast(self, text: str, color: str = "") -> None:
        self._toast_text, self._toast_color = text, color
        self._toast.stop()
        self._toast.start()

    def zoom_fit(self) -> None:
        self._fit = True
        self._pan = QPointF()
        self._emit_zoom()
        self.update()

    def zoom_actual(self) -> None:
        if self._image is None:
            return
        self._fit = False
        self._scale = 1.0 / self.devicePixelRatioF()
        self._pan = QPointF()
        self._clamp_pan()
        self._emit_zoom()
        self.update()

    def zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        if self._image is None or self._image.isNull():
            return
        anchor = anchor if anchor is not None else QPointF(self.width() / 2, self.height() / 2)
        old_scale, old_rect = self._effective_scale(), self._image_rect()
        lowest = min(self._fit_scale(), 1.0 / self.devicePixelRatioF()) * MIN_ZOOM_OF_FIT
        scale = min(max(old_scale * factor, lowest), MAX_ZOOM / self.devicePixelRatioF())
        u = (anchor.x() - old_rect.x()) / old_scale
        v = (anchor.y() - old_rect.y()) / old_scale
        source = self._source()
        width, height = source.width() * scale, source.height() * scale
        self._fit = False
        self._scale = scale
        self._pan = QPointF(
            anchor.x() - u * scale - (self.width() - width) / 2,
            anchor.y() - v * scale - (self.height() - height) / 2,
        )
        self._clamp_pan()
        self._emit_zoom()
        self.update()

    def zoom_label(self) -> str:
        if self._image is None:
            return ""
        percent = round(self._effective_scale() * self.devicePixelRatioF() * 100)
        return f"Fit {percent}%" if self._fit else f"{percent}%"

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self._paint_backdrop(painter)
        if self._mode is _Mode.MEDIA and self._image is not None:
            target = self._image_rect()
            if self._image.hasAlphaChannel() and self._backdrop() is not Backdrop.CHECKER:
                painter.fillRect(target, QBrush(self._checker_tile()))
            smooth = self._effective_scale() * self.devicePixelRatioF() < 2.0
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth)
            painter.drawImage(target, self._image, self._source())
            if self._overlay_visible and self._overlay is not None:
                self._paint_tag_strip(painter, target)
        elif self._mode is _Mode.MESSAGE and self._message[1]:
            self._paint_message(painter, *self._message)
        elif self._mode is _Mode.LOADING and not self._loading_timer.isActive():
            self._paint_message(painter, None, "Loading…", "")
        if self._overlay_visible and self._overlay is not None:
            self._paint_overlay(painter, self._overlay)
        if self._toast_opacity > 0 and self._toast_text:
            self._paint_toast(painter)

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        if steps:
            self.zoom_by(ZOOM_STEP**steps, event.position())
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._image is not None:
            self._drag_from = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            delta = event.position() - self._drag_from
            self._drag_from = event.position()
            self._pan += delta
            self._clamp_pan()
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_from = None
            self.unsetCursor()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self._fit:
            self.zoom_actual()
        else:
            self.zoom_fit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        self._clamp_pan()
        self._emit_zoom()
        super().resizeEvent(event)

    def _set_mode(self, mode: _Mode) -> None:
        self._mode = mode
        self._image = None
        self._loading_timer.stop()
        self._emit_zoom()
        self.update()

    def _set_toast_opacity(self, value: float) -> None:
        self._toast_opacity = float(value)
        self.update()

    def _on_theme(self) -> None:
        self._checker = None
        self.update()

    def _emit_zoom(self) -> None:
        self.zoom_changed.emit(self.zoom_label())

    def _fit_scale(self) -> float:
        if self._image is None or self._image.isNull():
            return 1.0
        source = self._source()
        return min(self.width() / source.width(), self.height() / source.height())

    def _effective_scale(self) -> float:
        return self._fit_scale() if self._fit else self._scale

    def _image_rect(self) -> QRectF:
        scale = self._effective_scale()
        source = self._source()
        width, height = source.width() * scale, source.height() * scale
        return QRectF(
            (self.width() - width) / 2 + self._pan.x(),
            (self.height() - height) / 2 + self._pan.y(),
            width,
            height,
        )

    def _source(self) -> QRectF:
        """The part of the image on show: the crop, else the whole image."""
        assert self._image is not None
        return QRectF(self._crop if self._crop is not None else self._image.rect())

    def _update_crop(self) -> None:
        """Work out the crop for this picture's size; the rule runs once per size.

        Only a new picture or a new rule comes here, never loading, so stepping through
        files of one size doesn't flash the crop off and on.
        """
        image = self._image
        size = None if image is None or image.isNull() else (image.width(), image.height())
        if size is not None and size == self._crop_size:
            return
        self._crop_size = size
        crop, error = None, ""
        if self._crop_rule is not None and size is not None:
            try:
                box = self._crop_rule.box(*size)
            except CropRuleError as failure:
                error = str(failure)
            else:
                if (box.width, box.height) != size:
                    crop = QRect(box.left, box.top, box.width, box.height)
        if crop != self._crop or error != self._crop_error:
            self._crop, self._crop_error = crop, error
            self.crop_changed.emit()

    def _clamp_pan(self) -> None:
        if self._image is None or self._fit:
            self._pan = QPointF()
            return
        scale, source = self._scale, self._source()
        reach_x = max(0.0, (source.width() * scale - self.width()) / 2)
        reach_y = max(0.0, (source.height() * scale - self.height()) / 2)
        self._pan = QPointF(
            min(max(self._pan.x(), -reach_x), reach_x), min(max(self._pan.y(), -reach_y), reach_y)
        )

    def _backdrop(self) -> Backdrop:
        return self._theme.appearance.backdrop

    def _paint_backdrop(self, painter: QPainter) -> None:
        backdrop = self._backdrop()
        if backdrop is Backdrop.CHECKER:
            painter.fillRect(self.rect(), QBrush(self._checker_tile()))
            return
        color = {Backdrop.BLACK: "#000000", Backdrop.GRAY: "#6e6e6e"}.get(
            backdrop, self._theme.palette.canvas
        )
        painter.fillRect(self.rect(), QColor(color))

    def _checker_tile(self) -> QPixmap:
        if self._checker is None:
            cell = self._theme.metrics.px(8)
            base = QColor(self._theme.palette.canvas)
            other = base.lighter(135) if base.lightness() < 128 else base.darker(115)
            tile = QPixmap(cell * 2, cell * 2)
            tile.fill(base)
            painter = QPainter(tile)
            painter.fillRect(0, 0, cell, cell, other)
            painter.fillRect(cell, cell, cell, cell, other)
            painter.end()
            self._checker = tile
        return self._checker

    def _font(self, factor: float = 1.0, *, bold: bool = False) -> QFont:
        font = QFont(self.font())
        font.setPointSizeF(self._theme.metrics.pt(factor))
        font.setBold(bold)
        return font

    def _chip_colors(self) -> tuple[QColor, QColor, QColor]:
        colors = self._theme.palette
        background = QColor(colors.raised)
        background.setAlpha(232)
        return background, QColor(colors.text), QColor(colors.text_dim)

    def _paint_tag_strip(self, painter: QPainter, target: QRectF) -> None:
        assert self._overlay is not None
        tags = self._overlay.tags
        if not tags:
            return
        height = self._theme.metrics.px(4)
        visible = target.intersected(QRectF(self.rect()))
        width = visible.width() / len(tags)
        for index, tag in enumerate(tags):
            painter.fillRect(
                QRectF(visible.left() + index * width, visible.top(), width, height),
                QColor(tag.color),
            )

    def _paint_overlay(self, painter: QPainter, overlay: Overlay) -> None:
        metrics = self._theme.metrics
        margin, gap = metrics.px(12), metrics.px(6)
        background, text, dim = self._chip_colors()
        name_font, key_font = self._font(1.0, bold=True), self._font(0.85)
        right_edge = self.width() - margin
        if overlay.reviewed:
            badge = self._chip_width("Reviewed", name_font, dot=True)
            right_edge -= badge + gap
            self._paint_chip(
                painter, QPointF(self.width() - margin - badge, margin), "Reviewed", name_font,
                background, text, dot=self._theme.palette.success,
            )  # fmt: skip
        x, y = float(margin), float(margin)
        row_height = self._chip_height(name_font)
        if not overlay.tags:
            self._paint_chip(painter, QPointF(x, y), "No tags", key_font, background, dim)
        for tag in overlay.tags:
            width = self._chip_width(tag.name, name_font, dot=True, key=tag.key, key_font=key_font)
            if x > margin and x + width > right_edge:
                x, y = float(margin), y + row_height + gap
            self._paint_chip(
                painter, QPointF(x, y), tag.name, name_font, background, text,
                dot=tag.color, key=tag.key, key_font=key_font, key_color=dim,
            )  # fmt: skip
            x += width + gap
        footer = f"{overlay.position}   {overlay.name}" if overlay.position else overlay.name
        footer_height = self._chip_height(key_font)
        self._paint_chip(
            painter, QPointF(margin, self.height() - margin - footer_height), footer, key_font,
            background, dim, max_width=self.width() - 2 * margin,
        )  # fmt: skip

    def _chip_height(self, font: QFont) -> float:
        return QFontMetricsF(font).height() + 2 * self._theme.metrics.px(4)

    def _chip_width(
        self,
        label: str,
        font: QFont,
        *,
        dot: bool = False,
        key: str | None = None,
        key_font: QFont | None = None,
    ) -> float:
        metrics = self._theme.metrics
        width = 2 * metrics.px(8) + QFontMetricsF(font).horizontalAdvance(label)
        if dot:
            width += metrics.px(10) + metrics.px(6)
        if key and key_font is not None:
            width += QFontMetricsF(key_font).horizontalAdvance(key) + metrics.px(6)
        return width

    def _paint_chip(
        self,
        painter: QPainter,
        origin: QPointF,
        label: str,
        font: QFont,
        background: QColor,
        color: QColor,
        *,
        dot: str | None = None,
        key: str | None = None,
        key_font: QFont | None = None,
        key_color: QColor | None = None,
        max_width: float | None = None,
    ) -> None:
        metrics = self._theme.metrics
        pad = metrics.px(8)
        width = self._chip_width(label, font, dot=dot is not None, key=key, key_font=key_font)
        if max_width is not None and width > max_width:
            label = QFontMetricsF(font).elidedText(
                label, Qt.TextElideMode.ElideMiddle, max_width - 2 * pad
            )
            width = max_width
        height = self._chip_height(font)
        rect = QRectF(origin.x(), origin.y(), width, height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect, metrics.px(6), metrics.px(6))
        x = rect.left() + pad
        if dot is not None:
            size = metrics.px(10)
            painter.setBrush(QColor(dot))
            painter.drawEllipse(QRectF(x, rect.center().y() - size / 2, size, size))
            x += size + metrics.px(6)
        if key and key_font is not None:
            painter.setFont(key_font)
            painter.setPen(key_color or color)
            key_width = QFontMetricsF(key_font).horizontalAdvance(key)
            painter.drawText(
                QRectF(x, rect.top(), key_width, height), Qt.AlignmentFlag.AlignVCenter, key
            )
            x += key_width + metrics.px(6)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(
            QRectF(x, rect.top(), rect.right() - x - pad + 1, height),
            Qt.AlignmentFlag.AlignVCenter,
            label,
        )

    def _paint_toast(self, painter: QPainter) -> None:
        font = self._font(1.5, bold=True)
        background, text, _ = self._chip_colors()
        width = self._chip_width(self._toast_text, font, dot=bool(self._toast_color))
        origin = QPointF((self.width() - width) / 2, self.height() * 0.42)
        painter.save()
        painter.setOpacity(self._toast_opacity)
        self._paint_chip(
            painter, origin, self._toast_text, font, background, text,
            dot=self._toast_color or None,
        )  # fmt: skip
        painter.restore()

    def _paint_message(self, painter: QPainter, icon: str | None, title: str, detail: str) -> None:
        colors, metrics = self._theme.palette, self._theme.metrics
        center = QRectF(self.rect()).center()
        top = center.y() - metrics.px(48)
        if icon is not None:
            size = metrics.px(56)
            pixmap = icons.pixmap(icon, colors.text_dim, size, self.devicePixelRatioF())
            painter.drawPixmap(QPointF(center.x() - size / 2, top - size), pixmap)
        title_font, detail_font = self._font(1.3, bold=True), self._font(1.0)
        painter.setFont(title_font)
        painter.setPen(QColor(colors.text))
        line = QFontMetricsF(title_font).height()
        width = self.width() - 2 * metrics.px(24)
        painter.drawText(
            QRectF(metrics.px(24), top + metrics.px(12), width, line),
            Qt.AlignmentFlag.AlignCenter,
            title,
        )
        if detail:
            painter.setFont(detail_font)
            painter.setPen(QColor(colors.text_dim))
            painter.drawText(
                QRectF(metrics.px(24), top + metrics.px(16) + line, width, line * 3),
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignTop
                | Qt.TextFlag.TextWordWrap,
                detail,
            )
