"""Preferences: appearance (previewed live), behaviour, and keyboard shortcuts.

**Appearance applies as you change it**, so the dialog itself is the preview. Cancel puts
back what was there when it opened.

**A key belongs to one command.** Giving a key to a command takes it from whichever command
had it, and says so, rather than refusing: rebinding a few keys should not need a detour
through clearing others first.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import fields, replace

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from media_tagger.theme.appearance import (
    MAX_FONT_PT,
    MAX_SCALE,
    MIN_FONT_PT,
    MIN_SCALE,
    Appearance,
    Backdrop,
    Density,
)
from media_tagger.theme.manager import ThemeManager
from media_tagger.theme.palettes import FAMILIES
from media_tagger.ui.actions import Actions, menu_of, specs
from media_tagger.ui.settings import Behavior

BEHAVIOR_LABELS = {
    "autoplay": "Play videos as soon as they open",
    "loop": "Loop videos",
    "muted": "Start videos muted",
    "scan_subfolders": "Include subfolders when opening a folder",
    "reopen_last_folder": "Reopen the last folder at start",
    "show_overlay": "Show tags on the media",
}
BACKDROP_LABELS = {
    Backdrop.THEME: "Theme colour",
    Backdrop.BLACK: "Black",
    Backdrop.GRAY: "Grey",
    Backdrop.CHECKER: "Checkerboard",
}


def normalized(key: str) -> str:
    return QKeySequence(key).toString(QKeySequence.SequenceFormat.PortableText)


class PreferencesDialog(QDialog):
    def __init__(
        self,
        theme: ThemeManager,
        behavior: Behavior,
        commands: Actions,
        overrides: Mapping[str, Sequence[str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self._theme = theme
        self._original = theme.appearance
        self._behavior = behavior
        self._commands = commands
        self._specs = {spec.id: spec for spec in specs()}
        self._keys = {
            action_id: [normalized(key) for key in overrides.get(action_id, spec.keys)]
            for action_id, spec in self._specs.items()
        }
        tabs = QTabWidget()
        tabs.addTab(self._appearance_tab(), "Appearance")
        tabs.addTab(self._behavior_tab(), "Behaviour")
        tabs.addTab(self._shortcuts_tab(), "Shortcuts")
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs, 1)
        layout.addWidget(buttons)
        self.resize(720, 560)

    # -- results -------------------------------------------------------------------------------

    def appearance(self) -> Appearance:
        family = self._family.currentData()
        density = self._density.currentData()
        backdrop = self._backdrop.currentData()
        return Appearance(
            family=family if isinstance(family, str) else self._original.family,
            dark=bool(self._dark.currentData()),
            scale=self._scale.value() / 100,
            font_family="" if self._system_font.isChecked() else self._font.currentFont().family(),
            font_size=self._font_size.value(),
            density=density if isinstance(density, Density) else self._original.density,
            backdrop=backdrop if isinstance(backdrop, Backdrop) else self._original.backdrop,
        ).normalized()

    def behavior(self) -> Behavior:
        return replace(
            self._behavior, **{name: box.isChecked() for name, box in self._checks.items()}
        )

    def overrides(self) -> dict[str, list[str]]:
        """Only the commands whose keys differ from their defaults."""
        return {
            action_id: keys
            for action_id, keys in self._keys.items()
            if keys != [normalized(key) for key in self._specs[action_id].keys]
        }

    def keys_of(self, action_id: str) -> list[str]:
        return list(self._keys[action_id])

    def assign(self, action_id: str, key: str) -> str:
        """Give ``key`` (or no key, for "") to ``action_id``; returns a note on what it took."""
        return self._give(action_id, [key] if key else [])

    def _give(self, action_id: str, keys: Sequence[str]) -> str:
        wanted = [normalized(key) for key in keys]
        notes = []
        for other_id, other_keys in self._keys.items():
            for key in wanted:
                if other_id != action_id and key in other_keys:
                    other_keys.remove(key)
                    notes.append(f"{key} was taken from “{self._specs[other_id].text}”.")
        self._keys[action_id] = wanted
        self._refresh_keys()
        return " ".join(notes)

    def accept(self) -> None:
        self._theme.set_appearance(self.appearance(), immediate=True)
        super().accept()

    def reject(self) -> None:
        self._theme.set_appearance(self._original, immediate=True)
        super().reject()

    # -- appearance ------------------------------------------------------------------------------

    def _appearance_tab(self) -> QWidget:
        appearance = self._original
        self._family = QComboBox()
        for key, family in FAMILIES.items():
            self._family.addItem(family.label, key)
        self._family.setCurrentIndex(self._family.findData(appearance.family))
        self._dark = QComboBox()
        self._dark.addItem("Dark", True)
        self._dark.addItem("Light", False)
        self._dark.setCurrentIndex(0 if appearance.dark else 1)
        self._scale = QSpinBox()
        self._scale.setRange(round(MIN_SCALE * 100), round(MAX_SCALE * 100))
        self._scale.setSingleStep(10)
        self._scale.setSuffix(" %")
        self._scale.setValue(round(appearance.scale * 100))
        self._system_font = QCheckBox("Use the desktop font")
        self._system_font.setChecked(not appearance.font_family)
        self._font = QFontComboBox()
        if appearance.font_family:
            self._font.setCurrentFont(QFont(appearance.font_family))
        self._font.setEnabled(bool(appearance.font_family))
        self._system_font.toggled.connect(lambda on: self._font.setEnabled(not on))
        self._font_size = QDoubleSpinBox()
        self._font_size.setRange(MIN_FONT_PT, MAX_FONT_PT)
        self._font_size.setSingleStep(0.5)
        self._font_size.setDecimals(1)
        self._font_size.setSuffix(" pt")
        self._font_size.setValue(appearance.font_size)
        self._density = QComboBox()
        for density in Density:
            self._density.addItem(density.value.capitalize(), density)
        self._density.setCurrentIndex(self._density.findData(appearance.density))
        self._backdrop = QComboBox()
        for backdrop, label in BACKDROP_LABELS.items():
            self._backdrop.addItem(label, backdrop)
        self._backdrop.setCurrentIndex(self._backdrop.findData(appearance.backdrop))

        for combo in (self._family, self._dark, self._density, self._backdrop):
            combo.currentIndexChanged.connect(self._preview)
        self._scale.valueChanged.connect(self._preview)
        self._font_size.valueChanged.connect(self._preview)
        self._font.currentFontChanged.connect(self._preview)
        self._system_font.toggled.connect(self._preview)

        form = QFormLayout()
        form.addRow("Theme", self._family)
        form.addRow("Mode", self._dark)
        form.addRow("Interface size", self._scale)
        form.addRow("Font", self._system_font)
        form.addRow("", self._font)
        form.addRow("Font size", self._font_size)
        form.addRow("Spacing", self._density)
        form.addRow("Behind the media", self._backdrop)
        tab = QWidget()
        tab.setLayout(form)
        return tab

    def _preview(self) -> None:
        self._theme.set_appearance(self.appearance())

    # -- behaviour -----------------------------------------------------------------------------

    def _behavior_tab(self) -> QWidget:
        self._checks: dict[str, QCheckBox] = {}
        layout = QVBoxLayout()
        for field in fields(self._behavior):
            label = BEHAVIOR_LABELS.get(field.name)
            if label is None:
                continue
            box = QCheckBox(label)
            box.setChecked(bool(getattr(self._behavior, field.name)))
            self._checks[field.name] = box
            layout.addWidget(box)
        layout.addStretch(1)
        tab = QWidget()
        tab.setLayout(layout)
        return tab

    # -- shortcuts -----------------------------------------------------------------------------

    def _shortcuts_tab(self) -> QWidget:
        self._table = QTableWidget(len(self._specs), 3)
        self._table.setHorizontalHeaderLabels(["Menu", "Command", "Keys"])
        self._table.verticalHeader().hide()
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for row, (action_id, spec) in enumerate(self._specs.items()):
            menu = QTableWidgetItem(menu_of(action_id))
            menu.setData(Qt.ItemDataRole.UserRole, action_id)
            self._table.setItem(row, 0, menu)
            self._table.setItem(row, 1, QTableWidgetItem(spec.text))
            self._table.setItem(row, 2, QTableWidgetItem())
        self._table.itemSelectionChanged.connect(self._load_selected)

        self._editor = QKeySequenceEdit()
        self._editor.setMaximumSequenceLength(1)
        self._editor.setClearButtonEnabled(True)
        self._editor.editingFinished.connect(self._editor_finished)
        clear = QPushButton("No key")
        clear.clicked.connect(lambda: self._set_selected(""))
        reset = QPushButton("Default")
        reset.clicked.connect(self._reset_selected)
        reset_all = QPushButton("Reset all")
        reset_all.clicked.connect(self._reset_all)
        self._note = QLabel()
        self._note.setObjectName("Dim")
        self._note.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(QLabel("Key"))
        row.addWidget(self._editor, 1)
        for button in (clear, reset, reset_all):
            row.addWidget(button)
        layout = QVBoxLayout()
        layout.addWidget(self._table, 1)
        layout.addLayout(row)
        layout.addWidget(self._note)
        tab = QWidget()
        tab.setLayout(layout)
        self._refresh_keys()
        self._table.selectRow(0)
        return tab

    def _selected_id(self) -> str | None:
        rows = self._table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self._table.item(rows[0].row(), 0)
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _refresh_keys(self) -> None:
        for row in range(self._table.rowCount()):
            item = self._table.item(row, 0)
            keys_item = self._table.item(row, 2)
            if item is None or keys_item is None:
                continue
            keys = self._keys[str(item.data(Qt.ItemDataRole.UserRole))]
            native = QKeySequence.SequenceFormat.NativeText
            keys_item.setText(", ".join(QKeySequence(key).toString(native) for key in keys))

    def _load_selected(self) -> None:
        action_id = self._selected_id()
        keys = self._keys.get(action_id, []) if action_id else []
        self._editor.setKeySequence(QKeySequence(keys[0]) if keys else QKeySequence())
        self._note.clear()

    def _editor_finished(self) -> None:
        sequence = self._editor.keySequence()
        self._set_selected(sequence.toString(QKeySequence.SequenceFormat.PortableText))

    def _set_selected(self, key: str) -> None:
        action_id = self._selected_id()
        if action_id is not None:
            self._note.setText(self.assign(action_id, key))
            if not key:
                self._editor.clear()

    def _reset_selected(self) -> None:
        action_id = self._selected_id()
        if action_id is not None:
            note = self._give(action_id, self._specs[action_id].keys)
            self._load_selected()
            self._note.setText(note)

    def _reset_all(self) -> None:
        self._keys = {
            action_id: [normalized(key) for key in spec.keys]
            for action_id, spec in self._specs.items()
        }
        self._refresh_keys()
        self._load_selected()
        self._note.setText("Every command has its default keys again.")
