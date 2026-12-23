"""The file list: change signals in runs, filters, and keeping the files in use on screen."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QModelIndex, Qt
from pytestqt.qtbot import QtBot

from media_tagger.core import taglog
from media_tagger.core.media import collect
from media_tagger.core.tagset import TagSet
from media_tagger.core.workspace import Workspace
from media_tagger.media.thumbnails import ThumbnailCache
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui import library
from media_tagger.ui.library import LibraryPanel, QuickFilter

pytestmark = pytest.mark.gui


@pytest.fixture
def thumbnails(qtbot: QtBot) -> Iterator[ThumbnailCache]:
    cache = ThumbnailCache()
    yield cache
    cache.shutdown()


@pytest.fixture
def workspace(photos: Path, weather: TagSet) -> Workspace:
    root, items = collect([photos])
    return Workspace.open(root, items, weather)


@pytest.fixture
def panel(
    qtbot: QtBot, theme: ThemeManager, thumbnails: ThumbnailCache, workspace: Workspace
) -> LibraryPanel:
    panel = LibraryPanel(theme, thumbnails)
    qtbot.addWidget(panel)
    panel.set_workspace(workspace)
    return panel


def _listed(panel: LibraryPanel) -> list[str]:
    return list(panel.rels_from(0))


def _quick(panel: LibraryPanel, quick: QuickFilter) -> None:
    panel.quick.setCurrentIndex(panel.quick.findData(quick))


def test_a_change_is_one_signal_per_run_of_rows(panel: LibraryPanel) -> None:
    runs: list[tuple[int, int]] = []

    def record(first: QModelIndex, last: QModelIndex) -> None:
        runs.append((first.row(), last.row()))

    panel.model.dataChanged.connect(record)
    panel.model.touch(["p0.png", "p1.png", "p2.png", "p4.png", "gone.png"])
    assert runs == [(0, 2), (4, 4)]


def test_rels_from_walks_either_way(panel: LibraryPanel) -> None:
    assert list(panel.rels_from(4)) == ["p4.png", "p5.png"]
    assert list(panel.rels_from(1, -1)) == ["p1.png", "p0.png"]


def test_a_filter_keeps_the_current_file(panel: LibraryPanel) -> None:
    panel.set_current("p1.png")
    panel.filter_edit.setText("p3")
    assert _listed(panel) == ["p1.png", "p3.png"]
    assert panel.current_rel() == "p1.png"
    panel.set_current("p3.png")
    assert _listed(panel) == ["p3.png"]


def test_comment_filters_find_files_by_their_comments(
    panel: LibraryPanel, workspace: Workspace
) -> None:
    workspace.add_comment(["p2.png", "p4.png"], "Harsh brake")
    workspace.add_comment(["p4.png"], "Phone in hand")
    panel.refresh(["p2.png", "p4.png"])
    _quick(panel, QuickFilter.COMMENTED)
    assert _listed(panel) == ["p2.png", "p4.png"]
    panel.filter_edit.setText("comment:PHONE")
    assert _listed(panel) == ["p4.png"]
    panel.filter_edit.setText("")
    _quick(panel, QuickFilter.UNCOMMENTED)
    assert _listed(panel) == ["p0.png", "p1.png", "p3.png", "p5.png"]


def test_a_rows_tooltip_adds_the_files_newest_comments_as_written(
    panel: LibraryPanel, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(taglog, "_login_name", lambda: "alex")
    monkeypatch.setattr(taglog, "_now", lambda: "")
    index = panel.proxy.index(2, 0)
    assert index.data(Qt.ItemDataRole.ToolTipRole) == "p2.png"
    long = "x" * (library.TOOLTIP_CHARS + 1)
    for text in ("one", "two", "<b>three</b>", "four\nlines", long):
        workspace.add_comment(["p2.png"], text)
    cut = "x" * (library.TOOLTIP_CHARS - 1) + "…"
    assert index.data(Qt.ItemDataRole.ToolTipRole) == (
        "<qt>p2.png<br><br><i>2 earlier comments</i><br><br>"
        "&lt;b&gt;three&lt;/b&gt;<br><i>alex</i><br><br>"
        "four<br>lines<br><i>alex</i><br><br>"
        f"{cut}<br><i>alex</i></qt>"
    )


def test_a_tag_filter_follows_edits(panel: LibraryPanel, workspace: Workspace) -> None:
    panel.filter_edit.setText("#rain")
    panel.set_current("p0.png")
    workspace.toggle_tag(["p4.png"], "rain")
    panel.refresh(["p4.png"])
    assert _listed(panel) == ["p0.png", "p4.png"]


def test_a_selection_that_stops_matching_stays_until_it_is_let_go(
    panel: LibraryPanel, workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Two rows past the threshold take the one-refilter path, the one a big selection takes.
    monkeypatch.setattr(library, "BULK_REFILTER", 2)
    _quick(panel, QuickFilter.UNTAGGED)
    panel.set_current("p0.png")
    panel.select_all()
    rels = panel.selected_rels()
    workspace.toggle_tag(rels, "fog")
    panel.refresh(rels)
    assert _listed(panel) == rels
    panel.set_current("p0.png")
    assert _listed(panel) == ["p0.png"]


def test_a_new_folder_drops_the_old_pins(
    panel: LibraryPanel, workspace: Workspace, weather: TagSet
) -> None:
    _quick(panel, QuickFilter.TAGGED)
    panel.set_current("p2.png")
    assert _listed(panel) == ["p2.png"]
    root, items = collect([workspace.root])
    panel.set_workspace(Workspace.open(root, items, weather))
    assert _listed(panel) == []
    assert panel.proxy.pinned == frozenset()
