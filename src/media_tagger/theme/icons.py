"""Icons drawn in code and recoloured on demand, as in label-kit.

A style sheet cannot reach inside an icon file, so shipped icons would need one copy per
theme. These are painted in whatever colour is asked for, at the exact pixel size and
screen density they are shown at, which keeps them sharp at any UI zoom. Drawing them also
avoids an icon set's attribution obligations in a redistributed app.

Every glyph is drawn on a 64 by 64 grid. ``clear_cache`` runs whenever the theme changes.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)

GRID = 64
Draw = Callable[[QPainter, QColor], None]

_cache: dict[tuple[str, str, str, int, float], QIcon] = {}


def _pen(painter: QPainter, color: QColor, width: float = 5.0) -> None:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _fill(painter: QPainter, color: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)


def _triangle(painter: QPainter, *points: tuple[float, float]) -> None:
    painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))


def _play(p: QPainter, c: QColor) -> None:
    _fill(p, c)
    _triangle(p, (20, 12), (20, 52), (52, 32))


def _pause(p: QPainter, c: QColor) -> None:
    _fill(p, c)
    p.drawRoundedRect(QRectF(16, 12, 11, 40), 2, 2)
    p.drawRoundedRect(QRectF(37, 12, 11, 40), 2, 2)


def _step_forward(p: QPainter, c: QColor) -> None:
    _fill(p, c)
    _triangle(p, (14, 14), (14, 50), (40, 32))
    p.drawRoundedRect(QRectF(44, 14, 7, 36), 2, 2)


def _step_back(p: QPainter, c: QColor) -> None:
    _fill(p, c)
    _triangle(p, (50, 14), (50, 50), (24, 32))
    p.drawRoundedRect(QRectF(13, 14, 7, 36), 2, 2)


def _next(p: QPainter, c: QColor) -> None:
    _fill(p, c)
    _triangle(p, (8, 16), (8, 48), (29, 32))
    _triangle(p, (28, 16), (28, 48), (49, 32))
    p.drawRoundedRect(QRectF(50, 16, 6, 32), 2, 2)


def _previous(p: QPainter, c: QColor) -> None:
    _fill(p, c)
    _triangle(p, (56, 16), (56, 48), (35, 32))
    _triangle(p, (36, 16), (36, 48), (15, 32))
    p.drawRoundedRect(QRectF(8, 16, 6, 32), 2, 2)


def _arrowhead(p: QPainter, tip: QPointF, angle: float, size: float = 11) -> None:
    left = QPointF(tip.x() - size * math.cos(angle - 0.5), tip.y() - size * math.sin(angle - 0.5))
    right = QPointF(tip.x() - size * math.cos(angle + 0.5), tip.y() - size * math.sin(angle + 0.5))
    p.drawPolyline(QPolygonF([left, tip, right]))


def _loop(p: QPainter, c: QColor) -> None:
    _pen(p, c)
    p.drawArc(QRectF(12, 14, 40, 36), 40 * 16, 280 * 16)
    tip = QPointF(32 + 20 * math.cos(math.radians(40)), 32 - 18 * math.sin(math.radians(40)))
    _arrowhead(p, tip, math.radians(-30))


def _speaker(p: QPainter, c: QColor) -> None:
    _fill(p, c)
    p.drawPolygon(
        QPolygonF(
            [QPointF(8, 24), QPointF(18, 24), QPointF(32, 12), QPointF(32, 52), QPointF(18, 40),
             QPointF(8, 40)]
        )
    )  # fmt: skip


def _volume(p: QPainter, c: QColor) -> None:
    _speaker(p, c)
    _pen(p, c, 4.5)
    p.drawArc(QRectF(28, 22, 16, 20), -50 * 16, 100 * 16)
    p.drawArc(QRectF(28, 13, 26, 38), -50 * 16, 100 * 16)


def _mute(p: QPainter, c: QColor) -> None:
    _speaker(p, c)
    _pen(p, c, 4.5)
    p.drawLine(QPointF(40, 24), QPointF(56, 40))
    p.drawLine(QPointF(56, 24), QPointF(40, 40))


def _folder(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    path = QPainterPath(QPointF(8, 18))
    path.lineTo(24, 18)
    path.lineTo(30, 24)
    path.lineTo(56, 24)
    path.lineTo(56, 50)
    path.lineTo(8, 50)
    path.closeSubpath()
    p.drawPath(path)


def _plus(p: QPainter, c: QColor) -> None:
    _pen(p, c, 6)
    p.drawLine(QPointF(32, 12), QPointF(32, 52))
    p.drawLine(QPointF(12, 32), QPointF(52, 32))


def _minus(p: QPainter, c: QColor) -> None:
    _pen(p, c, 6)
    p.drawLine(QPointF(12, 32), QPointF(52, 32))


def _close(p: QPainter, c: QColor) -> None:
    _pen(p, c, 6)
    p.drawLine(QPointF(16, 16), QPointF(48, 48))
    p.drawLine(QPointF(48, 16), QPointF(16, 48))


def _edit(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    path = QPainterPath(QPointF(14, 50))
    path.lineTo(16, 40)
    path.lineTo(42, 14)
    path.lineTo(50, 22)
    path.lineTo(24, 48)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(36, 20), QPointF(44, 28))


def _lock(p: QPainter, c: QColor) -> None:
    _pen(p, c, 5)
    p.drawArc(QRectF(20, 10, 24, 26), 0, 180 * 16)
    p.drawLine(QPointF(20, 23), QPointF(20, 30))
    p.drawLine(QPointF(44, 23), QPointF(44, 30))
    _fill(p, c)
    p.drawRoundedRect(QRectF(14, 29, 36, 25), 4, 4)


def _check(p: QPainter, c: QColor) -> None:
    _pen(p, c, 6.5)
    p.drawPolyline(QPolygonF([QPointF(13, 34), QPointF(27, 47), QPointF(51, 19)]))


def _chevron(p: QPainter, c: QColor, up: bool) -> None:
    _pen(p, c, 7)
    outer, tip = (42, 22) if up else (22, 42)
    p.drawPolyline(QPolygonF([QPointF(14, outer), QPointF(32, tip), QPointF(50, outer)]))


def _reviewed(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    p.drawEllipse(QRectF(8, 8, 48, 48))
    _pen(p, c, 5.5)
    p.drawPolyline(QPolygonF([QPointF(21, 33), QPointF(29, 41), QPointF(44, 24)]))


def _image(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    p.drawRoundedRect(QRectF(8, 12, 48, 40), 5, 5)
    _fill(p, c)
    p.drawEllipse(QRectF(36, 19, 9, 9))
    _triangle(p, (12, 48), (26, 28), (38, 48))
    _triangle(p, (30, 48), (40, 36), (52, 48))


def _broken(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    p.drawRoundedRect(QRectF(8, 12, 48, 40), 5, 5)
    p.drawLine(QPointF(14, 52), QPointF(50, 12))


def _video(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    p.drawRoundedRect(QRectF(6, 18, 36, 28), 5, 5)
    _fill(p, c)
    _triangle(p, (44, 30), (58, 20), (58, 44))


def _fit(p: QPainter, c: QColor) -> None:
    _pen(p, c, 5)
    for x, y, dx, dy in ((10, 10, 1, 1), (54, 10, -1, 1), (10, 54, 1, -1), (54, 54, -1, -1)):
        p.drawPolyline(QPolygonF([QPointF(x, y + 14 * dy), QPointF(x, y), QPointF(x + 14 * dx, y)]))


def _magnifier(p: QPainter, c: QColor) -> None:
    _pen(p, c, 5)
    p.drawEllipse(QRectF(10, 10, 32, 32))
    p.drawLine(QPointF(38, 38), QPointF(54, 54))


def _zoom_in(p: QPainter, c: QColor) -> None:
    _magnifier(p, c)
    p.drawLine(QPointF(26, 19), QPointF(26, 33))
    p.drawLine(QPointF(19, 26), QPointF(33, 26))


def _zoom_out(p: QPainter, c: QColor) -> None:
    _magnifier(p, c)
    p.drawLine(QPointF(19, 26), QPointF(33, 26))


def _tag(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    path = QPainterPath(QPointF(10, 10))
    path.lineTo(32, 10)
    path.lineTo(56, 34)
    path.lineTo(34, 56)
    path.lineTo(10, 32)
    path.closeSubpath()
    p.drawPath(path)
    _fill(p, c)
    p.drawEllipse(QRectF(19, 19, 8, 8))


def _filter(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    path = QPainterPath(QPointF(8, 12))
    path.lineTo(56, 12)
    path.lineTo(37, 34)
    path.lineTo(37, 52)
    path.lineTo(27, 46)
    path.lineTo(27, 34)
    path.closeSubpath()
    p.drawPath(path)


def _panel(p: QPainter, c: QColor, left: bool) -> None:
    _pen(p, c, 4.5)
    p.drawRoundedRect(QRectF(8, 12, 48, 40), 5, 5)
    _fill(p, c)
    p.drawRect(QRectF(10, 14, 14, 36) if left else QRectF(40, 14, 14, 36))


def _turn(p: QPainter, c: QColor, mirrored: bool) -> None:
    if mirrored:
        p.translate(GRID, 0)
        p.scale(-1, 1)
    _pen(p, c, 5)
    path = QPainterPath(QPointF(16, 26))
    path.lineTo(38, 26)
    path.cubicTo(58, 26, 58, 52, 38, 52)
    path.lineTo(24, 52)
    p.drawPath(path)
    _arrowhead(p, QPointF(14, 26), math.pi, 12)


def _sliders(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    for y, knob in ((16, 40), (32, 22), (48, 34)):
        p.drawLine(QPointF(8, y), QPointF(56, y))
        _fill(p, c)
        p.drawEllipse(QPointF(knob, y), 6, 6)
        _pen(p, c, 4.5)


def _keyboard(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    p.drawRoundedRect(QRectF(6, 16, 52, 32), 5, 5)
    _fill(p, c)
    for x in (14, 23, 32, 41):
        p.drawRect(QRectF(x, 23, 5, 5))
    p.drawRect(QRectF(18, 36, 28, 5))


def _comment(p: QPainter, c: QColor) -> None:
    _pen(p, c, 4.5)
    bubble = QPainterPath()
    bubble.addRoundedRect(QRectF(8, 10, 48, 34), 8, 8)
    tail = QPainterPath(QPointF(18, 40))
    tail.lineTo(16, 55)
    tail.lineTo(32, 42)
    p.drawPath(bubble.united(tail))
    p.drawLine(QPointF(19, 22), QPointF(45, 22))
    p.drawLine(QPointF(19, 32), QPointF(37, 32))


_DRAW: dict[str, Draw] = {
    "play": _play,
    "pause": _pause,
    "step-forward": _step_forward,
    "step-back": _step_back,
    "next": _next,
    "previous": _previous,
    "loop": _loop,
    "volume": _volume,
    "mute": _mute,
    "folder": _folder,
    "plus": _plus,
    "minus": _minus,
    "close": _close,
    "edit": _edit,
    "lock": _lock,
    "check": _check,
    "chevron-down": lambda p, c: _chevron(p, c, up=False),
    "chevron-up": lambda p, c: _chevron(p, c, up=True),
    "reviewed": _reviewed,
    "image": _image,
    "broken": _broken,
    "video": _video,
    "fit": _fit,
    "zoom-in": _zoom_in,
    "zoom-out": _zoom_out,
    "search": _magnifier,
    "tag": _tag,
    "filter": _filter,
    "panel-left": lambda p, c: _panel(p, c, left=True),
    "panel-right": lambda p, c: _panel(p, c, left=False),
    "undo": lambda p, c: _turn(p, c, mirrored=False),
    "redo": lambda p, c: _turn(p, c, mirrored=True),
    "settings": _sliders,
    "keyboard": _keyboard,
    "comment": _comment,
}

NAMES = frozenset(_DRAW)


def pixmap(name: str, color: QColor | str, size: int, dpr: float | None = None) -> QPixmap:
    """``name`` drawn ``size`` logical pixels square at screen density ``dpr``."""
    ratio = dpr or _screen_ratio()
    side = max(1, round(size * ratio))
    image = QPixmap(side, side)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(side / GRID, side / GRID)
    _DRAW[name](painter, QColor(color))
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def icon(name: str, color: QColor | str, size: int, disabled: QColor | str | None = None) -> QIcon:
    normal, dim = QColor(color), QColor(disabled or color)
    if disabled is None:
        dim.setAlphaF(0.4)
    ratio = _screen_ratio()
    key = (
        name,
        normal.name(QColor.NameFormat.HexArgb),
        dim.name(QColor.NameFormat.HexArgb),
        size,
        ratio,
    )
    cached = _cache.get(key)
    if cached is None:
        cached = QIcon()
        cached.addPixmap(pixmap(name, normal, size, ratio), QIcon.Mode.Normal)
        cached.addPixmap(pixmap(name, dim, size, ratio), QIcon.Mode.Disabled)
        _cache[key] = cached
    return cached


def glyph_file(name: str, color: QColor | str, size: int, folder: Path) -> Path:
    """``name`` saved as ``.png`` and ``@2x.png`` in ``folder``, for style sheet rules.

    Style sheets take arrows only as image files. Files are named by glyph, colour and size,
    so one written for an earlier run or theme is simply reused.
    """
    hex_color = QColor(color).name(QColor.NameFormat.HexRgb).lstrip("#")
    path = folder / f"{name}-{hex_color}-{size}.png"
    if not path.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        for scale, target in ((2.0, path.with_name(f"{path.stem}@2x.png")), (1.0, path)):
            if not pixmap(name, color, size, scale).save(str(target), "PNG"):
                raise OSError(f"couldn't write {target}")
    return path


def swatch(color: QColor | str, size: int) -> QIcon:
    """A rounded square of ``color``: a tag's mark in menus and lists."""
    ratio = _screen_ratio()
    side = max(1, round(size * ratio))
    image = QPixmap(side, side)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    inset = side * 0.1
    box = QRectF(inset, inset, side - 2 * inset, side - 2 * inset)
    painter.drawRoundedRect(box, side * 0.2, side * 0.2)
    painter.end()
    image.setDevicePixelRatio(ratio)
    return QIcon(image)


def clear_cache() -> None:
    _cache.clear()


def _screen_ratio() -> float:
    screen = QGuiApplication.primaryScreen()
    return screen.devicePixelRatio() if screen is not None else 1.0
