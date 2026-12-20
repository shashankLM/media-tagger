"""Exporting from the window: where files go by default, the report, and refused targets."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from media_tagger.core.media import collect
from media_tagger.core.tagset import TagSet
from media_tagger.core.workspace import Workspace, tag_root
from media_tagger.ui.export_dialog import ExportDialog, ExportFormat, default_target, run_export

pytestmark = pytest.mark.gui


@pytest.fixture
def workspace(photos: Path, weather: TagSet) -> Workspace:
    root, items = collect([photos])
    workspace = Workspace.open(root, items, weather)
    workspace.toggle_tag(["p0.png"], "rain")
    return workspace


@pytest.fixture
def dialog(qtbot: QtBot, workspace: Workspace) -> ExportDialog:
    dialog = ExportDialog(workspace)
    qtbot.addWidget(dialog)
    return dialog


def test_files_go_beside_the_media_and_link_folders_next_to_it(
    workspace: Workspace, photos: Path
) -> None:
    assert default_target(workspace, ExportFormat.CSV) == photos / "photos-tags.csv"
    assert default_target(workspace, ExportFormat.JSON) == photos / "photos-tags.json"
    assert default_target(workspace, ExportFormat.FOLDERS) == photos.parent / "photos-by-tag"


def test_a_folder_inside_a_tagged_folder_exports_under_its_own_name(
    workspace: Workspace, photos: Path
) -> None:
    (photos / "sub").mkdir()
    shutil.copy(photos / "p0.png", photos / "sub" / "q0.png")
    folder, items = collect([photos / "sub"])
    inner = Workspace.open(folder, items, root=tag_root(folder))
    assert default_target(inner, ExportFormat.CSV) == photos / "sub-tags.csv"
    assert default_target(inner, ExportFormat.FOLDERS) == photos.parent / "sub-by-tag"


def test_each_export_reports_what_it_made(workspace: Workspace, tmp_path: Path) -> None:
    csv = tmp_path / "out.csv"
    assert run_export(workspace, ExportFormat.CSV, csv) == f"Saved the tags of 6 files to {csv}"
    assert csv.is_file()
    links = tmp_path / "links"
    assert run_export(workspace, ExportFormat.FOLDERS, links) == f"Made 1 link in {links}"


def test_the_path_follows_the_format_until_it_is_edited(
    dialog: ExportDialog, photos: Path, tmp_path: Path
) -> None:
    assert dialog._target.text() == str(photos / "photos-tags.csv")
    dialog.set_format(ExportFormat.JSON)
    assert dialog._target.text() == str(photos / "photos-tags.json")
    dialog.set_target(tmp_path / "mine.csv")
    dialog.set_format(ExportFormat.ONE_HOT)
    assert dialog._target.text() == str(tmp_path / "mine.csv")
    dialog.export()
    assert dialog.report == f"Saved the tags of 6 files to {tmp_path / 'mine.csv'}"


def test_links_inside_the_media_folder_are_refused(dialog: ExportDialog, photos: Path) -> None:
    dialog.set_format(ExportFormat.FOLDERS)
    dialog.set_target(photos / "by-tag")
    dialog.export()
    assert dialog.report.startswith("Couldn't export:")
    assert not (photos / "by-tag").exists()


def test_an_empty_path_asks_for_one(dialog: ExportDialog) -> None:
    dialog._target.clear()
    dialog.export()
    assert dialog.report == "Choose where to save the export."
