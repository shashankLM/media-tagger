"""Help > Reset Media Tagger…: what to forget before starting again as if just installed."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from media_tagger import APP_NAME
from media_tagger.core import reset
from media_tagger.core.workspace import fallback_root
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.text import human_size


class ResetDialog(QDialog):
    def __init__(self, theme: ThemeManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Reset {APP_NAME}")
        intro = QLabel(
            f"{APP_NAME} forgets what it keeps about itself, then starts again as if just "
            "installed. Close its other windows first, or they save their settings again "
            "when they close."
        )
        intro.setWordWrap(True)
        self.settings_box = QCheckBox(
            "Settings: theme, keys, layout, preferences, recent folders, crop rules and "
            "the default tag set"
        )
        self.cache_box = QCheckBox(
            f"Cached thumbnails and other temporary files ({human_size(reset.cache().size())})"
        )
        note = QLabel(
            "Tags are never removed: they stay next to the media, or in "
            f"{fallback_root()} for folders {APP_NAME} can't write to."
        )
        note.setWordWrap(True)
        note.setObjectName("Dim")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.reset_button = buttons.addButton(
            "Reset and restart", QDialogButtonBox.ButtonRole.DestructiveRole
        )
        self.reset_button.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for box in (self.settings_box, self.cache_box):
            box.setChecked(True)
            box.toggled.connect(self._refresh)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(self.settings_box)
        layout.addWidget(self.cache_box)
        layout.addWidget(note)
        layout.addStretch(1)
        layout.addWidget(buttons)
        # Only a button already in the dialog can be its default; Enter must not reset.
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setDefault(True)
        self.resize(theme.metrics.px(520), self.sizeHint().height())

    def _refresh(self) -> None:
        self.reset_button.setEnabled(self.settings_box.isChecked() or self.cache_box.isChecked())
