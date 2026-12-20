"""The bar under the canvas: playback controls for videos, navigation and size for images.

Buttons are bound to the window's actions, so a click and its shortcut are the same command.
None of them takes keyboard focus: Space must keep meaning play/pause, not "press the
button that was clicked last".
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction, QMouseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSlider,
    QStyle,
    QStyleOptionSlider,
    QToolButton,
    QWidget,
)

from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.actions import Actions

SPEEDS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0)
_VIDEO_BUTTONS = ("step_back", "play_pause", "step_forward")
_ALWAYS_BUTTONS = ("previous", "next")
_TOGGLES = ("loop", "mute")


def format_time(ms: int) -> str:
    total_seconds, millis = divmod(max(ms, 0), 1000)
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    clock = f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
    return f"{clock}.{millis:03d}"


def speed_label(rate: float) -> str:
    return f"{rate:g}×"


class _JumpSlider(QSlider):
    """A seek slider that jumps to where it is clicked instead of paging toward it."""

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            option = QStyleOptionSlider()
            self.initStyleOption(option)
            groove = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, self
            )
            handle = self.style().subControlRect(
                QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self
            )
            if not handle.contains(event.position().toPoint()):
                value = QStyle.sliderValueFromPosition(
                    self.minimum(),
                    self.maximum(),
                    round(event.position().x() - groove.x() - handle.width() / 2),
                    max(1, groove.width() - handle.width()),
                )
                self.setValue(value)
                self.sliderMoved.emit(value)
        super().mousePressEvent(event)


class Transport(QWidget):
    seek_requested = Signal(int)
    rate_requested = Signal(float)
    volume_changed = Signal(float)

    def __init__(
        self, theme: ThemeManager, actions: Actions, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Transport")
        self._theme = theme
        self._buttons: dict[str, QToolButton] = {}
        for action_id in (*_ALWAYS_BUTTONS, *_VIDEO_BUTTONS, *_TOGGLES):
            self._buttons[action_id] = self._button(actions[action_id])

        self._slider = _JumpSlider(Qt.Orientation.Horizontal)
        self._slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._slider.setRange(0, 0)
        self._slider.sliderMoved.connect(self.seek_requested)
        self._time = QLabel(format_time(0))
        self._frame = QLabel()
        self._frame.setObjectName("Dim")
        self._info = QLabel()
        self._info.setObjectName("Dim")

        self._speed = QToolButton()
        self._speed.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._speed.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.set_speed_keys("", "", "")
        menu = QMenu(self._speed)
        for rate in SPEEDS:
            menu.addAction(speed_label(rate)).triggered.connect(
                lambda _checked=False, value=rate: self.rate_requested.emit(value)
            )
        self._speed.setMenu(menu)
        self.set_rate(1.0)

        self._volume = QSlider(Qt.Orientation.Horizontal)
        self._volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._volume.setRange(0, 100)
        self._volume.setToolTip("Volume")
        self._volume.valueChanged.connect(lambda value: self.volume_changed.emit(value / 100))

        self._layout = QHBoxLayout(self)
        layout = self._layout
        layout.addWidget(self._buttons["previous"])
        for action_id in _VIDEO_BUTTONS:
            layout.addWidget(self._buttons[action_id])
        layout.addWidget(self._buttons["next"])
        layout.addWidget(self._slider, 1)
        layout.addWidget(self._time)
        layout.addWidget(self._frame)
        layout.addWidget(self._info, 1)
        layout.addWidget(self._speed)
        for action_id in _TOGGLES:
            layout.addWidget(self._buttons[action_id])
        layout.addWidget(self._volume)
        theme.changed.connect(self._apply_theme)
        self._apply_theme()
        self.set_video_mode(False)

    def set_speed_keys(self, slower: str, faster: str, normal: str) -> None:
        """Name the keys bound to the speed commands in the speed button's tooltip."""
        keys = "  ".join(key for key in (slower, faster, normal) if key)
        self._speed.setToolTip(f"Playback speed  ( {keys} )" if keys else "Playback speed")

    def set_video_mode(self, video: bool) -> None:
        for action_id in (*_VIDEO_BUTTONS, *_TOGGLES):
            self._buttons[action_id].setVisible(video)
        for widget in (self._slider, self._time, self._frame, self._speed, self._volume):
            widget.setVisible(video)
        self._info.setVisible(not video)

    def set_info(self, text: str) -> None:
        self._info.setText(text)

    def set_duration(self, ms: int) -> None:
        self._slider.setRange(0, max(0, ms))
        self._update_time()

    def set_position(self, ms: int) -> None:
        if not self._slider.isSliderDown():
            self._slider.setValue(ms)
        self._update_time(ms)

    def set_frame(self, index: int, count: int) -> None:
        self._frame.setText(f"frame {index + 1} / {count}" if index >= 0 and count else "")

    def set_rate(self, rate: float) -> None:
        self._speed.setText(speed_label(rate))

    def set_volume(self, volume: float) -> None:
        self._volume.blockSignals(True)
        self._volume.setValue(round(volume * 100))
        self._volume.blockSignals(False)

    def _button(self, action: QAction) -> QToolButton:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setAutoRaise(True)
        return button

    def _update_time(self, position: int | None = None) -> None:
        current = self._slider.value() if position is None else position
        self._time.setText(f"{format_time(current)} / {format_time(self._slider.maximum())}")

    def _apply_theme(self) -> None:
        metrics = self._theme.metrics
        size = QSize(metrics.px(20), metrics.px(20))
        for button in self._buttons.values():
            button.setIconSize(size)
        self._layout.setContentsMargins(
            metrics.pad(8), metrics.pad(4), metrics.pad(8), metrics.pad(4)
        )
        self._layout.setSpacing(metrics.pad(4))
        self._volume.setFixedWidth(metrics.px(80))
