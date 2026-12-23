"""The status bar: progress counts, canvas zoom and crop, interface size, view-only state."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QStatusBar, QWidget

from media_tagger.ui.text import plural

MESSAGE_MS = 4000


class StatusBar(QStatusBar):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizeGripEnabled(False)
        self._location = QLabel()
        self._counts = QLabel()
        self._zoom = QLabel()
        self._crop = QLabel()
        self._scale = QLabel()
        self._lock = QLabel("View only")
        labels = (self._location, self._counts, self._zoom, self._crop, self._scale, self._lock)
        for label in labels:
            self.addPermanentWidget(label)
        self._location.hide()
        self._crop.hide()
        self._scale.hide()
        self._lock.hide()

    def say(self, message: str) -> None:
        self.showMessage(message, MESSAGE_MS)

    def set_counts(self, total: int, tagged: int, reviewed: int, commented: int) -> None:
        """Files with comments count only once there are any."""
        parts = [plural(total, "file"), f"{tagged} tagged", f"{reviewed} reviewed"]
        if commented:
            parts.append(f"{commented} commented")
        self._counts.setText(" · ".join(parts) if total else "")

    def set_zoom(self, text: str) -> None:
        self._zoom.setText(text)

    def set_crop(self, text: str, detail: str = "") -> None:
        self._crop.setText(text)
        self._crop.setToolTip(detail)
        self._crop.setVisible(bool(text))

    def set_ui_scale(self, scale: float) -> None:
        self._scale.setText(f"Interface {round(scale * 100)}%")
        self._scale.setVisible(round(scale, 2) != 1.0)

    def set_locked(self, locked: bool, why: str = "") -> None:
        """Show the view-only badge, naming ``why`` when it isn't the user's own choice."""
        self._lock.setText(f"View only · {why}" if why else "View only")
        self._lock.setVisible(locked)

    def set_location(self, text: str, detail: str = "") -> None:
        self._location.setText(text)
        self._location.setToolTip(detail)
        self._location.setVisible(bool(text))
