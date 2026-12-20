"""Applies an Appearance to the running application and tells widgets when it changes.

Three things carry the look: the Fusion style drawn from a QPalette, the application font,
and the style sheet. They are always set together, so a widget never sees a new palette
with old metrics. Widgets that paint themselves (canvas, list rows, transport) read
``palette`` and ``metrics`` here and repaint on ``changed``.
"""

from __future__ import annotations

import logging
from dataclasses import replace

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QStyleFactory

from media_tagger.core import paths
from media_tagger.theme import icons
from media_tagger.theme.appearance import Appearance, Metrics
from media_tagger.theme.palettes import FAMILIES, Palette, family
from media_tagger.theme.qss import stylesheet

log = logging.getLogger(__name__)

#: Zooming with a held Ctrl+= restyles the whole window per step; coalesce them.
APPLY_DELAY_MS = 40

_Role = QPalette.ColorRole


def qpalette(colors: Palette) -> QPalette:
    palette = QPalette()
    roles = {
        _Role.Window: colors.window,
        _Role.WindowText: colors.text,
        _Role.Base: colors.raised,
        _Role.AlternateBase: colors.panel,
        _Role.ToolTipBase: colors.raised,
        _Role.ToolTipText: colors.text,
        _Role.PlaceholderText: colors.text_dim,
        _Role.Text: colors.text,
        _Role.Button: colors.raised,
        _Role.ButtonText: colors.text,
        _Role.BrightText: colors.danger,
        _Role.Highlight: colors.accent,
        _Role.HighlightedText: colors.on_accent,
        _Role.Link: colors.accent,
        _Role.LinkVisited: colors.accent,
        _Role.Accent: colors.accent,
        _Role.Light: colors.raised,
        _Role.Midlight: colors.raised,
        _Role.Mid: colors.border,
        _Role.Dark: colors.border,
        _Role.Shadow: colors.canvas,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (_Role.WindowText, _Role.Text, _Role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(colors.text_dim))
    return palette


class ThemeManager(QObject):
    changed = Signal()

    def __init__(self, app: QApplication, appearance: Appearance) -> None:
        super().__init__(app)
        self._app = app
        self._system_font = QFont(app.font())
        self._appearance = appearance.normalized()
        self._pending: Appearance | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(APPLY_DELAY_MS)
        self._timer.timeout.connect(self._apply_pending)
        app.setStyle(QStyleFactory.create("Fusion"))
        self._apply(self._appearance)

    @property
    def appearance(self) -> Appearance:
        """The latest choice, including one still waiting to be applied."""
        return self._pending or self._appearance

    @property
    def palette(self) -> Palette:
        return family(self._appearance.family).variant(self._appearance.dark)

    @property
    def metrics(self) -> Metrics:
        return Metrics.of(self._appearance)

    def set_appearance(self, appearance: Appearance, *, immediate: bool = False) -> None:
        """Change the look after a short pause that absorbs bursts, or now if ``immediate``."""
        appearance = appearance.normalized()
        if appearance == self._appearance:
            self._pending = None
            self._timer.stop()
            return
        self._pending = appearance
        if immediate:
            self._apply_pending()
        else:
            self._timer.start()

    def zoom(self, steps: int) -> None:
        self.set_appearance(self.appearance.zoomed(steps))

    def reset_zoom(self) -> None:
        self.set_appearance(replace(self.appearance, scale=1.0))

    def toggle_dark(self) -> None:
        self.set_appearance(replace(self.appearance, dark=not self.appearance.dark), immediate=True)

    def cycle_family(self, steps: int) -> None:
        """Move ``steps`` along the theme families in menu order, wrapping around."""
        keys = list(FAMILIES)
        index = (keys.index(self.appearance.family) + steps) % len(keys)
        self.set_appearance(replace(self.appearance, family=keys[index]), immediate=True)

    def _arrows(self, colors: Palette, metrics: Metrics) -> dict[str, str]:
        folder, size = paths.cache_dir() / "theme", metrics.px(10)
        try:
            down = icons.glyph_file("chevron-down", colors.text_dim, size, folder)
            up = icons.glyph_file("chevron-up", colors.text_dim, size, folder)
        except OSError as error:
            log.warning("drop-down arrows left out: %s", error)
            return {"arrow_down": "", "arrow_up": ""}
        return {"arrow_down": down.as_posix(), "arrow_up": up.as_posix()}

    def _apply_pending(self) -> None:
        self._timer.stop()
        if self._pending is not None:
            appearance, self._pending = self._pending, None
            self._apply(appearance)

    def _apply(self, appearance: Appearance) -> None:
        self._appearance = appearance
        colors, metrics = self.palette, self.metrics
        font = QFont(self._system_font)
        if appearance.font_family:
            font.setFamily(appearance.font_family)
        font.setPointSizeF(metrics.pt())
        self._app.setPalette(qpalette(colors))
        self._app.setFont(font)
        self._app.setStyleSheet(stylesheet(colors, metrics, **self._arrows(colors, metrics)))
        icons.clear_cache()
        self.changed.emit()
