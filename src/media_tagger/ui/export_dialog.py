"""Exporting the tags: CSV, one-hot CSV, JSON, or a folder per tag holding links."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from media_tagger.core.export import ExportError, export_csv, export_json, export_tag_folders
from media_tagger.core.workspace import Workspace
from media_tagger.ui.text import plural


class ExportFormat(Enum):
    CSV = ("CSV: one row per file, tags in one column", "-tags.csv")
    ONE_HOT = ("CSV: a 0/1 column per tag", "-tags-one-hot.csv")
    JSON = ("JSON: files, tags, comments and the tag set", "-tags.json")
    FOLDERS = ("Folders: one per tag, with links to its files", "-by-tag")

    @property
    def label(self) -> str:
        return self.value[0]

    @property
    def suffix(self) -> str:
        return self.value[1]


def default_target(workspace: Workspace, export_format: ExportFormat) -> Path:
    """Named after the folder opened. Files go in the folder their paths start from; link
    folders go next to it, never inside."""
    root = workspace.root
    stem = workspace.folder.name or "media"
    parent = root.parent if export_format is ExportFormat.FOLDERS else root
    return parent / f"{stem}{export_format.suffix}"


def run_export(workspace: Workspace, export_format: ExportFormat, target: Path) -> str:
    """Export, returning a one-line report; raises ``OSError`` or ``ExportError``."""
    if export_format is ExportFormat.FOLDERS:
        links = export_tag_folders(workspace, target)
        return f"Made {plural(links, 'link')} in {target}"
    if export_format is ExportFormat.JSON:
        count = export_json(workspace, target)
    else:
        count = export_csv(workspace, target, one_hot=export_format is ExportFormat.ONE_HOT)
    return f"Saved the tags of {plural(count, 'file')} to {target}"


class ExportDialog(QDialog):
    def __init__(self, workspace: Workspace, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export tags")
        self._workspace = workspace
        self._edited = False

        self._format = QComboBox()
        for export_format in ExportFormat:
            self._format.addItem(export_format.label, export_format)
        self._format.currentIndexChanged.connect(self._format_changed)
        self._target = QLineEdit()
        self._target.textEdited.connect(self._mark_edited)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        target_row = QHBoxLayout()
        target_row.addWidget(self._target, 1)
        target_row.addWidget(browse)
        self._report = QLabel()
        self._report.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Format", self._format)
        form.addRow("Save to", target_row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        export = buttons.addButton("Export", QDialogButtonBox.ButtonRole.ApplyRole)
        export.setObjectName("Primary")
        export.clicked.connect(self.export)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self._report)
        layout.addStretch(1)
        layout.addWidget(buttons)
        self.resize(640, 200)
        self._format_changed()

    @property
    def report(self) -> str:
        return self._report.text()

    def set_format(self, export_format: ExportFormat) -> None:
        self._format.setCurrentIndex(self._format.findData(export_format))

    def set_target(self, target: Path) -> None:
        self._target.setText(str(target))
        self._edited = True

    def export(self) -> None:
        text = self._target.text().strip()
        if not text:
            self._report.setText("Choose where to save the export.")
            return
        try:
            report = run_export(self._workspace, self._selected(), Path(text).expanduser())
        except (OSError, ExportError) as error:
            self._report.setText(f"Couldn't export: {error}")
            return
        self._report.setText(report)

    def _selected(self) -> ExportFormat:
        selected = self._format.currentData()
        return selected if isinstance(selected, ExportFormat) else ExportFormat.CSV

    def _mark_edited(self) -> None:
        self._edited = True

    def _format_changed(self) -> None:
        if not self._edited:
            self._target.setText(str(default_target(self._workspace, self._selected())))
        self._report.clear()

    def _browse(self) -> None:
        current = self._target.text().strip() or str(self._workspace.root)
        if self._selected() is ExportFormat.FOLDERS:
            chosen = QFileDialog.getExistingDirectory(self, "Export links into", current)
        else:
            chosen, _ = QFileDialog.getSaveFileName(self, "Export to", current)
        if chosen:
            self.set_target(Path(chosen))
