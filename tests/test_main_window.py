"""The main window end to end: opening, navigating, tagging, review, undo and view-only."""

from __future__ import annotations

import errno
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QByteArray, QEvent, QPoint, QProcess, Qt
from PySide6.QtGui import QAction, QClipboard
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMenu, QSplitter, QToolButton
from pytestqt.qtbot import QtBot

from media_tagger import desktop, update
from media_tagger.core import paths, taglog
from media_tagger.core.crop import CropRule
from media_tagger.core.defaults import DEFAULT_TAGSET_FILE
from media_tagger.core.taglog import Annotation, TagLog
from media_tagger.core.tagset import TagSet
from media_tagger.core.workspace import DATA_DIR_NAME, LOG_FILE, TAGSET_FILE
from media_tagger.theme.manager import ThemeManager
from media_tagger.theme.palettes import FAMILIES
from media_tagger.ui.cheatsheet import ShortcutSheet
from media_tagger.ui.crop_dialog import CropRuleDialog
from media_tagger.ui.export_dialog import ExportDialog
from media_tagger.ui.folder_lock import FolderLock
from media_tagger.ui.guide import UserGuide
from media_tagger.ui.library import QuickFilter
from media_tagger.ui.main_window import MainWindow
from media_tagger.ui.preferences import PreferencesDialog
from media_tagger.ui.reset_dialog import ResetDialog
from media_tagger.ui.settings import Behavior, Settings
from media_tagger.ui.tagset_editor import TagSetEditor
from media_tagger.ui.text import human_size
from media_tagger.ui.update_dialog import UpdateDialog

pytestmark = pytest.mark.gui


def _window(qtbot: QtBot, theme: ThemeManager) -> MainWindow:
    window = MainWindow(theme, Settings())
    qtbot.addWidget(window)
    with qtbot.waitActive(window):
        window.show()
        window.activateWindow()
    return window


@pytest.fixture
def window(qtbot: QtBot, theme: ThemeManager, weather: TagSet) -> MainWindow:
    return _window(qtbot, theme)


def _open(qtbot: QtBot, window: MainWindow, *paths: Path) -> None:
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        window.open_paths(list(paths))


def _tags(window: MainWindow, rel: str) -> set[str]:
    assert window.workspace is not None
    return set(window.workspace.annotation(rel).tags)


def test_opening_a_folder_shows_its_first_file(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    assert window.workspace is not None
    assert [item.rel for item in window.workspace.items] == [f"p{i}.png" for i in range(6)]
    assert window.current is not None and window.current.rel == "p0.png"
    assert window.windowTitle().startswith("photos")
    qtbot.waitUntil(lambda: window.canvas.image is not None)


def test_opening_one_file_shows_its_folder_at_that_file(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos / "p3.png")
    assert window.workspace is not None and len(window.workspace.items) == 6
    assert window.current is not None and window.current.rel == "p3.png"


def test_one_file_through_a_linked_folder_or_a_relative_path_is_the_one_shown(
    qtbot: QtBot,
    window: MainWindow,
    photos: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    link = tmp_path / "link"
    link.symlink_to(photos, target_is_directory=True)
    _open(qtbot, window, link / "p3.png")
    assert window.current is not None and window.current.rel == "p3.png"
    monkeypatch.chdir(photos)
    _open(qtbot, window, Path("p4.png"))
    assert window.current is not None and window.current.rel == "p4.png"


def test_a_folder_without_media_says_so(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("not media")
    _open(qtbot, window, tmp_path)
    assert window.current is None
    assert window.canvas.message == "No images or videos here"


def test_number_keys_toggle_tags_on_the_current_file(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    qtbot.keyClick(window.library.view, Qt.Key.Key_1)
    qtbot.keyClick(window.library.view, Qt.Key.Key_3)
    assert _tags(window, "p0.png") == {"rain", "fog"}
    qtbot.keyClick(window.library.view, Qt.Key.Key_1)
    assert _tags(window, "p0.png") == {"fog"}


def test_keys_past_the_last_tag_do_nothing(qtbot: QtBot, window: MainWindow, photos: Path) -> None:
    _open(qtbot, window, photos)
    assert window.commands["tag_3"].isVisible()
    assert not window.commands["tag_4"].isVisible()
    qtbot.keyClick(window.library.view, Qt.Key.Key_4)
    assert _tags(window, "p0.png") == set()


def test_a_selection_is_tagged_together_and_undone_together(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    window.commands["extend_next"].trigger()
    window.commands["extend_next"].trigger()
    assert window.library.selected_rels() == ["p0.png", "p1.png", "p2.png"]
    window.commands["tag_2"].trigger()
    assert all(_tags(window, f"p{i}.png") == {"night"} for i in range(3))
    window.commands["undo"].trigger()
    assert all(_tags(window, f"p{i}.png") == set() for i in range(3))
    window.commands["redo"].trigger()
    assert all(_tags(window, f"p{i}.png") == {"night"} for i in range(3))


def test_undo_goes_back_to_the_file_it_changes(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    window.commands["tag_1"].trigger()
    window.commands["next"].trigger()
    window.commands["undo"].trigger()
    assert window.current is not None and window.current.rel == "p0.png"
    assert _tags(window, "p0.png") == set()


def test_copy_previous_gives_this_file_the_last_files_tags(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    window.commands["tag_1"].trigger()
    window.commands["tag_3"].trigger()
    window.commands["next"].trigger()
    window.commands["tag_2"].trigger()
    window.commands["copy_previous"].trigger()
    assert _tags(window, "p1.png") == {"rain", "fog"}


def _full_disk(*_args: object) -> None:
    raise OSError(errno.ENOSPC, "No space left on device")


def test_a_copy_that_fails_to_save_is_not_called_already_tagged(
    qtbot: QtBot, window: MainWindow, photos: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open(qtbot, window, photos)
    window.commands["tag_1"].trigger()
    window.commands["next"].trigger()
    toasts: list[str] = []
    monkeypatch.setattr(window.canvas, "toast", lambda text, *_: toasts.append(text))
    with monkeypatch.context() as patch:
        patch.setattr(TagLog, "append", _full_disk)
        window.commands["copy_previous"].trigger()
    assert toasts == []
    assert window.statusBar().currentMessage() == (
        "Couldn't save the tags: No space left on device"
    )
    window.commands["copy_previous"].trigger()
    window.commands["copy_previous"].trigger()
    assert toasts == ["Copied tags from p0.png", "Already tagged the same"]


def test_review_and_next_stays_on_a_file_it_could_not_save(
    qtbot: QtBot, window: MainWindow, photos: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open(qtbot, window, photos)
    with monkeypatch.context() as patch:
        patch.setattr(TagLog, "append", _full_disk)
        window.commands["review_next"].trigger()
    assert window.current is not None and window.current.rel == "p0.png"
    window.commands["review_next"].trigger()
    window.commands["previous"].trigger()
    window.commands["review_next"].trigger()
    assert window.current is not None and window.current.rel == "p1.png"


def test_review_and_next_works_through_a_not_reviewed_filter(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    library = window.library
    library.quick.setCurrentIndex(library.quick.findData(QuickFilter.UNREVIEWED))
    window.commands["review_next"].trigger()
    window.commands["review_next"].trigger()
    assert window.workspace is not None
    assert window.workspace.annotation("p0.png") == Annotation(reviewed=True)
    assert window.current is not None and window.current.rel == "p2.png"
    assert "p0.png" not in library.rels_from(0)
    assert library.row_count() == 4


def test_tagging_does_not_hide_the_file_on_screen(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    library = window.library
    library.quick.setCurrentIndex(library.quick.findData(QuickFilter.UNTAGGED))
    window.commands["tag_1"].trigger()
    assert library.current_rel() == "p0.png"
    window.commands["next"].trigger()
    assert list(library.rels_from(0)) == [f"p{i}.png" for i in range(1, 6)]


def test_view_only_blocks_every_edit(qtbot: QtBot, window: MainWindow, photos: Path) -> None:
    _open(qtbot, window, photos)
    window.commands["lock"].setChecked(True)
    qtbot.keyClick(window.library.view, Qt.Key.Key_1)
    window.add_tag("Snow")
    window.commands["review_next"].trigger()
    assert window.workspace is not None
    assert window.workspace.annotation("p0.png") == Annotation()
    assert [tag.name for tag in window.workspace.tagset] == ["Rain", "Night", "Fog"]
    assert window.workspace.data_dir is None
    window.commands["lock"].setChecked(False)
    qtbot.keyClick(window.library.view, Qt.Key.Key_1)
    assert _tags(window, "p0.png") == {"rain"}


def test_adding_a_tag_puts_it_on_the_file_and_reuses_names(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    window.add_tag("Snow")
    window.add_tag("rain")
    assert window.workspace is not None
    assert [tag.name for tag in window.workspace.tagset] == ["Rain", "Night", "Fog", "Snow"]
    assert _tags(window, "p0.png") == {"snow", "rain"}
    assert window.commands["tag_4"].isVisible()
    assert window.commands["tag_4"].text() == "Snow"


def test_return_in_the_add_field_adds_a_tag_instead_of_reviewing(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    field = window.tag_panel.add_edit
    field.setFocus()
    qtbot.keyClicks(field, "Dusk")
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert window.workspace is not None
    assert window.workspace.annotation("p0.png") == Annotation(frozenset({"dusk"}))
    assert window.current is not None and window.current.rel == "p0.png"


def test_right_arrow_on_a_picture_moves_to_the_next_file(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    qtbot.keyClick(window.library.view, Qt.Key.Key_Right)
    assert window.current is not None and window.current.rel == "p1.png"
    qtbot.keyClick(window.library.view, Qt.Key.Key_Left)
    assert window.current is not None and window.current.rel == "p0.png"


def test_next_unreviewed_skips_reviewed_files(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    assert window.workspace is not None
    window.workspace.set_reviewed(["p1.png", "p2.png"], True)
    window.commands["next_unreviewed"].trigger()
    assert window.current is not None and window.current.rel == "p3.png"


@pytest.fixture
def clipboard(qapp: QApplication) -> QClipboard:
    board = QApplication.clipboard()
    board.clear()
    return board


@pytest.fixture
def toasts(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    said: list[str] = []
    monkeypatch.setattr(window.canvas, "toast", lambda text, *_: said.append(text))
    return said


def test_ctrl_c_copies_the_files_path_and_ctrl_shift_c_its_name_even_view_only(
    qtbot: QtBot, window: MainWindow, photos: Path, clipboard: QClipboard, toasts: list[str]
) -> None:
    assert not window.commands["copy_path"].isEnabled()
    _open(qtbot, window, photos)
    ctrl, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
    window.commands["next"].trigger()
    window.commands["lock"].setChecked(True)
    toasts.clear()
    qtbot.keyClick(window.library.view, Qt.Key.Key_C, ctrl)
    assert clipboard.text() == str(photos.resolve() / "p1.png")
    qtbot.keyClick(window.library.view, Qt.Key.Key_C, ctrl | shift)
    assert clipboard.text() == "p1.png"
    assert toasts == ["Copied the path", "Copied the name"]


def test_copying_several_selected_files_copies_a_line_each(
    qtbot: QtBot, window: MainWindow, photos: Path, clipboard: QClipboard, toasts: list[str]
) -> None:
    _open(qtbot, window, photos)
    window.commands["extend_next"].trigger()
    window.commands["extend_next"].trigger()
    window.commands["copy_name"].trigger()
    assert clipboard.text() == "p0.png\np1.png\np2.png"
    window.commands["copy_path"].trigger()
    assert clipboard.text().split("\n") == [str(photos.resolve() / f"p{i}.png") for i in range(3)]
    assert toasts == ["Copied 3 names", "Copied 3 paths"]


def test_ctrl_c_in_a_text_field_copies_its_text(
    qtbot: QtBot, window: MainWindow, photos: Path, clipboard: QClipboard
) -> None:
    _open(qtbot, window, photos)
    field = window.library.filter_edit
    field.setFocus()
    qtbot.keyClicks(field, "dusk")
    field.selectAll()
    qtbot.keyClick(field, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert clipboard.text() == "dusk"


def _comments(window: MainWindow, rel: str) -> list[str]:
    assert window.workspace is not None
    return [comment.text for comment in window.workspace.annotation(rel).comments]


def _start_comment(qtbot: QtBot, window: MainWindow, text: str) -> None:
    """Ctrl+M from the file list, then ``text``."""
    qtbot.keyClick(window.library.view, Qt.Key.Key_M, Qt.KeyboardModifier.ControlModifier)
    qtbot.keyClicks(window.tag_panel.comment_box, text)


def _panel_texts(window: MainWindow) -> set[str]:
    return {label.text() for label in window.tag_panel.findChildren(QLabel) if label.isVisible()}


def test_ctrl_m_starts_a_comment_and_enter_adds_it_to_the_file_on_screen(
    qtbot: QtBot, window: MainWindow, photos: Path, toasts: list[str]
) -> None:
    assert not window.commands["comment"].isEnabled()
    _open(qtbot, window, photos)
    window.commands["next"].trigger()
    assert "6 files · 0 tagged · 0 reviewed" in _badges(window)
    box = window.tag_panel.comment_box
    _start_comment(qtbot, window, "Harsh brake 2")
    assert box.hasFocus()
    qtbot.keyClick(box, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    qtbot.keyClicks(box, "at 0:12")
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert window.workspace is not None
    assert _comments(window, "p1.png") == ["Harsh brake 2\nat 0:12"]
    assert window.workspace.annotation("p1.png").tags == frozenset()
    assert not window.workspace.annotation("p1.png").reviewed
    assert window.current is not None and window.current.rel == "p1.png"
    assert box.text() == "" and window.library.view.hasFocus()
    assert toasts == ["Comment added"]
    assert window.tag_panel.comments.text().startswith("Harsh brake 2\nat 0:12\n")
    assert "6 files · 0 tagged · 0 reviewed · 1 commented" in _badges(window)


def test_escape_drops_a_comment_and_undo_takes_an_added_one_back(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    box = window.tag_panel.comment_box
    _start_comment(qtbot, window, "draft")
    qtbot.keyClick(box, Qt.Key.Key_Escape)
    assert box.text() == "" and window.library.view.hasFocus()
    assert window.workspace is not None and window.workspace.data_dir is None
    _start_comment(qtbot, window, "kept")
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert _comments(window, "p0.png") == ["kept"]
    qtbot.keyClick(window.library.view, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert _comments(window, "p0.png") == []
    assert window.tag_panel.comments.text() == ""


def test_with_several_selected_enter_comments_on_screen_and_ctrl_enter_on_all(
    qtbot: QtBot, window: MainWindow, photos: Path, toasts: list[str]
) -> None:
    _open(qtbot, window, photos)
    window.commands["extend_next"].trigger()
    window.commands["extend_next"].trigger()
    box = window.tag_panel.comment_box
    _start_comment(qtbot, window, "on screen")
    qtbot.keyClick(box, Qt.Key.Key_Return)
    _start_comment(qtbot, window, "on all")
    qtbot.keyClick(box, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert [_comments(window, f"p{i}.png") for i in range(3)] == [
        ["on all"],
        ["on all"],
        ["on screen", "on all"],
    ]
    assert window.library.selected_rels() == ["p0.png", "p1.png", "p2.png"]
    assert toasts == ["Comment added", "Comment added  ·  3 files"]


def test_ticking_all_selected_keeps_the_comment_going_until_the_selection_changes(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    window.commands["extend_next"].trigger()
    panel = window.tag_panel
    box, tick = panel.comment_box, panel.all_selected
    assert tick.isVisible() and tick.text() == "All 2 selected"
    assert "Enter adds to this file, Ctrl+Enter to all 2 selected" in _panel_texts(window)
    _start_comment(qtbot, window, "both")
    on_the_box = QPoint(tick.height() // 2, tick.height() // 2)
    qtbot.mouseClick(tick, Qt.MouseButton.LeftButton, pos=on_the_box)
    assert tick.isChecked() and box.hasFocus() and box.text() == "both"
    assert window.current is not None and window.current.rel == "p1.png"
    assert "Enter adds to all 2 selected" in _panel_texts(window)
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert _comments(window, "p0.png") == _comments(window, "p1.png") == ["both"]
    window.commands["next"].trigger()
    assert not tick.isChecked() and not tick.isVisible()


def test_a_comment_left_unsent_goes_to_the_file_it_was_written_for(
    qtbot: QtBot, window: MainWindow, photos: Path, toasts: list[str]
) -> None:
    _open(qtbot, window, photos)
    box = window.tag_panel.comment_box
    _start_comment(qtbot, window, "first")
    qtbot.keyClick(box, Qt.Key.Key_PageDown)
    assert window.current is not None and window.current.rel == "p1.png"
    assert _comments(window, "p0.png") == ["first"]
    assert box.text() == "" and box.hasFocus()
    qtbot.keyClicks(box, "second")
    window.library.view.setFocus(Qt.FocusReason.MouseFocusReason)
    assert _comments(window, "p1.png") == ["second"]
    assert toasts == ["Comment added to p0.png", "Comment added"]


def test_a_comment_saved_on_the_way_to_the_next_file_drops_it_from_not_commented(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    library = window.library
    library.quick.setCurrentIndex(library.quick.findData(QuickFilter.UNCOMMENTED))
    _start_comment(qtbot, window, "done")
    qtbot.keyClick(window.tag_panel.comment_box, Qt.Key.Key_PageDown)
    assert _comments(window, "p0.png") == ["done"]
    assert window.current is not None and window.current.rel == "p1.png"
    assert list(library.rels_from(0)) == [f"p{i}.png" for i in range(1, 6)]


def test_a_comment_being_written_is_kept_through_a_reload_and_a_close(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path
) -> None:
    _open(qtbot, window, photos)
    box = window.tag_panel.comment_box
    _start_comment(qtbot, window, "before reloading")
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        qtbot.keyClick(box, Qt.Key.Key_F5)
    assert _comments(window, "p0.png") == ["before reloading"]
    _start_comment(qtbot, window, "before closing")
    window.close()
    again = _window(qtbot, theme)
    _open(qtbot, again, photos)
    assert _comments(again, "p0.png") == ["before reloading", "before closing"]


def test_locking_keeps_the_comment_being_written_and_takes_no_more(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    box = window.tag_panel.comment_box
    _start_comment(qtbot, window, "before locking")
    qtbot.keyClick(box, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
    assert _comments(window, "p0.png") == ["before locking"]
    assert not box.isEnabled() and box.placeholderText() == "View only"
    assert not window.commands["comment"].isEnabled()


def test_a_comment_that_fails_to_save_stays_in_the_box(
    qtbot: QtBot, window: MainWindow, photos: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open(qtbot, window, photos)
    box = window.tag_panel.comment_box
    _start_comment(qtbot, window, "full disk")
    with monkeypatch.context() as patch:
        patch.setattr(TagLog, "append", _full_disk)
        qtbot.keyClick(box, Qt.Key.Key_Return)
    assert box.text() == "full disk" and box.hasFocus()
    assert window.statusBar().currentMessage() == (
        "Couldn't save the tags: No space left on device"
    )
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert _comments(window, "p0.png") == ["full disk"]


@pytest.mark.video
def test_starting_a_comment_pauses_the_video_until_it_is_played_again(
    qtbot: QtBot, theme: ThemeManager, weather: TagSet, photos: Path, numbered_clip: Path
) -> None:
    Settings().set_behavior(replace(Behavior(), autoplay=True, loop=True))
    shutil.copy(numbered_clip, photos / "zz-clip.mp4")
    window = _window(qtbot, theme)
    _open(qtbot, window, photos / "zz-clip.mp4")
    player = window._player
    qtbot.waitUntil(lambda: player.is_playing, timeout=10_000)
    _start_comment(qtbot, window, "stop here")
    assert not player.is_playing
    qtbot.keyClick(window.tag_panel.comment_box, Qt.Key.Key_Return)
    assert not player.is_playing


def _badges(window: MainWindow) -> list[str]:
    return [label.text() for label in window.statusBar().findChildren(QLabel) if label.isVisible()]


def test_a_second_window_on_the_same_folder_is_view_only(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path
) -> None:
    _open(qtbot, window, photos)
    window.commands["tag_1"].trigger()
    data = photos / DATA_DIR_NAME
    before = {name: (data / name).read_bytes() for name in (LOG_FILE, TAGSET_FILE)}
    second = _window(qtbot, theme)
    _open(qtbot, second, photos)
    assert second.workspace is not None and second.workspace.read_only
    assert _tags(second, "p0.png") == {"rain"}
    note = second.statusBar().currentMessage()
    assert "open in another Media Tagger window" in note and "press F5" in note
    assert "View only · open in another window" in _badges(second)
    second.commands["lock"].setChecked(True)
    second.commands["lock"].setChecked(False)
    for action_id in ("tag_2", "clear_tags", "review_next", "undo", "new_tag", "edit_tagset"):
        assert not second.commands[action_id].isEnabled(), action_id
    qtbot.keyClick(second.library.view, Qt.Key.Key_2)
    second.add_tag("Snow")
    assert {name: (data / name).read_bytes() for name in before} == before
    assert window.workspace is not None and not window.workspace.read_only


def test_tags_a_newer_media_tagger_wrote_open_view_only(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    log = photos / DATA_DIR_NAME / LOG_FILE
    log.parent.mkdir()
    newer = json.dumps({"format": taglog.FORMAT, "version": taglog.VERSION + 1})
    record = json.dumps({"path": "p0.png", "tags": ["rain"], "reviewed": False})
    log.write_text(f"{newer}\n{record}\n", encoding="utf-8")
    before = log.read_bytes()
    _open(qtbot, window, photos)
    assert _tags(window, "p0.png") == {"rain"}
    note = "A newer Media Tagger wrote these tags, so this window is view-only."
    assert note in window.statusBar().currentMessage()
    assert "View only · tags from a newer version" in _badges(window)
    window.commands["lock"].setChecked(True)
    window.commands["lock"].setChecked(False)
    assert note in window.statusBar().currentMessage()
    assert not window.commands["tag_2"].isEnabled()
    qtbot.keyClick(window.library.view, Qt.Key.Key_2)
    assert log.read_bytes() == before


def test_reload_takes_over_once_the_other_window_closes(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path
) -> None:
    second = _window(qtbot, theme)
    _open(qtbot, window, photos)
    _open(qtbot, second, photos)
    window.commands["tag_1"].trigger()
    window.close()
    with qtbot.waitSignal(second.open_finished, timeout=10_000):
        second.commands["reload"].trigger()
    assert second.workspace is not None and not second.workspace.read_only
    assert "View only · open in another window" not in _badges(second)
    assert _tags(second, "p0.png") == {"rain"}
    second.commands["tag_2"].trigger()
    assert _tags(second, "p0.png") == {"rain", "night"}


def test_windows_on_different_folders_both_edit_and_switching_lets_go(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    shutil.copy(photos / "p0.png", other / "q0.png")
    _open(qtbot, window, photos)
    _open(qtbot, window, other)
    second = _window(qtbot, theme)
    _open(qtbot, second, photos)
    window.commands["tag_1"].trigger()
    second.commands["tag_1"].trigger()
    assert _tags(window, "q0.png") == {"rain"}
    assert _tags(second, "p0.png") == {"rain"}


def test_closing_a_window_lets_its_folder_go(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    assert FolderLock.acquire(photos) is None
    window.close()
    lock = FolderLock.acquire(photos)
    assert lock is not None
    lock.release()


def test_reload_keeps_the_current_file(qtbot: QtBot, window: MainWindow, photos: Path) -> None:
    _open(qtbot, window, photos)
    window.library.set_current("p4.png")
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        window.commands["reload"].trigger()
    assert window.current is not None and window.current.rel == "p4.png"


def test_tags_survive_reopening_the_folder(qtbot: QtBot, window: MainWindow, photos: Path) -> None:
    _open(qtbot, window, photos)
    window.commands["tag_2"].trigger()
    window.commands["toggle_reviewed"].trigger()
    _open(qtbot, window, photos)
    assert window.workspace is not None
    assert window.workspace.annotation("p0.png") == Annotation(frozenset({"night"}), True)
    assert window.workspace.counts() == (1, 1, 0)


@pytest.fixture
def sub(photos: Path) -> Path:
    """A folder inside ``photos`` with two pictures, q0.png and q1.png."""
    inner = photos / "sub"
    inner.mkdir()
    for index in range(2):
        shutil.copy(photos / f"p{index}.png", inner / f"q{index}.png")
    return inner


def test_a_folder_inside_a_tagged_folder_shows_and_adds_to_its_tags(
    qtbot: QtBot, window: MainWindow, photos: Path, sub: Path
) -> None:
    _open(qtbot, window, photos)
    window.library.set_current("sub/q0.png")
    window.commands["tag_1"].trigger()
    _open(qtbot, window, sub)
    assert window.workspace is not None
    assert [item.rel for item in window.workspace.items] == ["sub/q0.png", "sub/q1.png"]
    assert _tags(window, "sub/q0.png") == {"rain"}
    assert window.windowTitle().startswith("sub")
    assert Settings().recent_folders()[0] == str(sub.resolve())
    assert "Using the tags of photos" in _badges(window)
    window.commands["next"].trigger()
    window.commands["tag_2"].trigger()
    assert not (sub / DATA_DIR_NAME).exists()
    assert '"sub/q1.png"' in (photos / DATA_DIR_NAME / LOG_FILE).read_text(encoding="utf-8")
    _open(qtbot, window, sub / "q1.png")
    assert window.current is not None and window.current.rel == "sub/q1.png"


def test_windows_on_a_tagged_folder_and_a_folder_inside_it_edit_one_at_a_time(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path, sub: Path
) -> None:
    _open(qtbot, window, photos)
    window.commands["tag_1"].trigger()
    second = _window(qtbot, theme)
    _open(qtbot, second, sub)
    assert second.workspace is not None and second.workspace.read_only
    note = second.statusBar().currentMessage()
    assert f"Another Media Tagger window is editing the tags kept in {photos.resolve()}" in note
    assert "press F5" in note
    _open(qtbot, window, sub)
    third = _window(qtbot, theme)
    _open(qtbot, third, photos)
    assert third.workspace is not None and third.workspace.read_only


def _rels(window: MainWindow) -> list[str]:
    assert window.workspace is not None
    return [item.rel for item in window.workspace.items]


def test_include_subfolders_applies_to_the_open_folder_at_once_and_is_remembered(
    qtbot: QtBot, window: MainWindow, photos: Path, sub: Path
) -> None:
    _open(qtbot, window, photos)
    assert window.commands["subfolders"].isChecked()
    assert _rels(window)[-2:] == ["sub/q0.png", "sub/q1.png"]
    window.library.set_current("p2.png")
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        window.commands["subfolders"].trigger()
    assert _rels(window) == [f"p{i}.png" for i in range(6)]
    assert window.current is not None and window.current.rel == "p2.png"
    assert not Settings().behavior().scan_subfolders
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        window.commands["reload"].trigger()
    assert len(_rels(window)) == 6
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        window.commands["subfolders"].trigger()
    assert len(_rels(window)) == 8


def test_preferences_leave_subfolders_out_of_the_open_folder_at_once(
    qtbot: QtBot, window: MainWindow, photos: Path, sub: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open(qtbot, window, photos)
    monkeypatch.setattr(PreferencesDialog, "exec", lambda _dialog: 1)
    monkeypatch.setattr(
        PreferencesDialog, "behavior", lambda _dialog: Behavior(scan_subfolders=False)
    )
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        window.commands["preferences"].trigger()
    assert not window.commands["subfolders"].isChecked()
    assert len(_rels(window)) == 6


def test_one_file_opens_its_folder_without_subfolders_until_they_are_asked_for(
    qtbot: QtBot, window: MainWindow, photos: Path, sub: Path
) -> None:
    _open(qtbot, window, photos / "p3.png")
    assert len(_rels(window)) == 6
    with qtbot.assertNotEmitted(window.open_finished, wait=200):
        window.commands["subfolders"].setChecked(False)
    with qtbot.waitSignal(window.open_finished, timeout=10_000):
        window.commands["subfolders"].setChecked(True)
    assert len(_rels(window)) == 8
    assert window.current is not None and window.current.rel == "p3.png"


def test_hidden_panels_stay_hidden_next_time(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager
) -> None:
    window.commands["toggle_library"].setChecked(False)
    assert window.library.isHidden()
    window.close()
    again = _window(qtbot, theme)
    assert not again.commands["toggle_library"].isChecked()
    assert again.library.isHidden()


def test_focus_mode_hides_everything_but_the_media_and_escape_leaves_it(
    qtbot: QtBot, window: MainWindow
) -> None:
    window.commands["focus_mode"].setChecked(True)
    assert window.library.isHidden() and window.tag_panel.isHidden()
    assert window.menuBar().isHidden()
    qtbot.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not window.commands["focus_mode"].isChecked()
    assert not window.library.isHidden() and not window.menuBar().isHidden()


def test_interface_zoom_is_remembered(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager
) -> None:
    window.commands["ui_zoom_in"].trigger()
    qtbot.waitUntil(lambda: theme.metrics.scale == 1.1)
    assert Settings().appearance().scale == 1.1


def test_the_shortcut_sheet_names_tags_and_follows_rebinding(
    qtbot: QtBot, window: MainWindow, photos: Path
) -> None:
    _open(qtbot, window, photos)
    sheet = ShortcutSheet(window.commands, window)

    def keys_of(command: str) -> str:
        # In plain text each table cell is a line: the keys, then what they do.
        lines = sheet.text().splitlines()
        return lines[lines.index(command) - 1]

    assert keys_of("Rain") == "1"
    assert keys_of("Fog") == "3"
    assert "Tag 4" not in sheet.text()
    window.commands.apply_shortcuts({"next": ["J"]})
    sheet.refresh()
    assert keys_of("Next file") == "J"


def test_sizes_read_like_a_file_manager() -> None:
    assert human_size(512) == "512 bytes"
    assert human_size(2048) == "2.0 KB"
    assert human_size(5 * 1024**3) == "5.0 GB"


@pytest.mark.video
def test_right_arrow_on_a_video_steps_one_frame(
    qtbot: QtBot, theme: ThemeManager, weather: TagSet, photos: Path, numbered_clip: Path
) -> None:
    settings = Settings()
    settings.set_behavior(replace(Behavior(), autoplay=False))
    shutil.copy(numbered_clip, photos / "zz-clip.mp4")
    window = _window(qtbot, theme)
    _open(qtbot, window, photos / "zz-clip.mp4")
    player = window._player
    qtbot.waitUntil(lambda: player.frame_index >= 0, timeout=10_000)
    start = player.frame_index
    qtbot.keyClick(window.library.view, Qt.Key.Key_Right)
    qtbot.waitUntil(lambda: player.frame_index == start + 1, timeout=5_000)
    assert window.current is not None and window.current.rel == "zz-clip.mp4"


def test_without_libva_the_window_opens_and_a_video_says_it_cant_be_shown(
    qtbot: QtBot, theme: ThemeManager, weather: TagSet, photos: Path, without_libva: None
) -> None:
    (photos / "zz-clip.mp4").write_bytes(b"")
    window = _window(qtbot, theme)
    _open(qtbot, window, photos / "zz-clip.mp4")
    qtbot.waitUntil(lambda: window.canvas.message == "Can't show this file")
    window.go_by(-1)
    qtbot.waitUntil(lambda: window.canvas.image is not None)


def test_the_help_menu_adds_and_removes_the_app_menu_entry(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", "/checkout/bin/media-tagger")
    entry, icon = desktop.installed_files()
    status = window.statusBar()
    window.commands["add_to_app_menu"].trigger()
    assert entry.is_file() and icon.is_file()
    assert "Exec=/checkout/bin/media-tagger %F" in entry.read_text(encoding="utf-8")
    assert status.currentMessage() == (
        "Added Media Tagger to the app menu: it starts /checkout/bin/media-tagger"
    )
    window.commands["add_to_app_menu"].trigger()
    assert status.currentMessage().startswith("Updated Media Tagger in the app menu")
    window.commands["remove_from_app_menu"].trigger()
    assert not entry.exists() and not icon.exists()
    assert status.currentMessage() == "Removed Media Tagger from the app menu"
    window.commands["remove_from_app_menu"].trigger()
    assert status.currentMessage() == "Media Tagger wasn't in the app menu"


def _crop_choices(window: MainWindow) -> dict[str, QAction]:
    menu = next(menu for menu in window.findChildren(QMenu) if menu.title() == "Crop")
    menu.aboutToShow.emit()
    return {action.text(): action for action in menu.actions()}


def test_a_crop_rule_from_the_menu_crops_the_folder_and_is_remembered(
    qtbot: QtBot, window: MainWindow, photos: Path, tmp_path: Path
) -> None:
    left_half = CropRule("right = W // 2", "Left half")
    Settings().add_recent_crop_rule(left_half)
    _open(qtbot, window, photos)
    choices = _crop_choices(window)
    assert list(choices) == ["No crop", "Left half"]
    assert choices["No crop"].isChecked()
    choices["Left half"].trigger()
    qtbot.waitUntil(lambda: window.canvas.crop is not None)
    assert (window.canvas.crop.width(), window.canvas.crop.height()) == (32, 48)
    assert "Crop 32 × 48" in _badges(window)
    assert _crop_choices(window)["Left half"].isChecked()

    other = tmp_path / "other"
    shutil.copytree(photos, other)
    _open(qtbot, window, other)
    assert window.canvas.crop is None
    assert not any(badge.startswith("Crop") for badge in _badges(window))
    _open(qtbot, window, photos)
    qtbot.waitUntil(lambda: window.canvas.crop is not None)

    _crop_choices(window)["No crop"].trigger()
    assert window.canvas.crop is None
    assert window.workspace is not None
    assert Settings().crop_rule(window.workspace.root) is None


def test_a_view_only_window_can_still_crop(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path
) -> None:
    _open(qtbot, window, photos)
    second = _window(qtbot, theme)
    _open(qtbot, second, photos)
    assert second.workspace is not None and second.workspace.read_only
    Settings().add_recent_crop_rule(CropRule("bottom = H // 2", "Top half"))
    _crop_choices(second)["Top half"].trigger()
    qtbot.waitUntil(lambda: second.canvas.crop is not None)
    assert (second.canvas.crop.width(), second.canvas.crop.height()) == (64, 24)


def test_the_crop_editor_tries_the_rule_on_this_frame_and_applies_it(
    qtbot: QtBot, window: MainWindow, photos: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _open(qtbot, window, photos)
    qtbot.waitUntil(lambda: window.canvas.image is not None)
    shown: list[str] = []

    def write_and_apply(dialog: CropRuleDialog) -> int:
        shown.append(dialog.result.text())
        dialog.rule_edit.setPlainText("bottom = H // 2")
        shown.append(dialog.result.text())
        return 1

    monkeypatch.setattr(CropRuleDialog, "exec", write_and_apply)
    window.commands["edit_crop"].trigger()
    assert shown == [
        "No rule: every frame shows whole.",
        "On this 64 × 48 frame: left 0, top 0, right 64, bottom 24, showing 64 × 24.",
    ]
    assert window.canvas.crop is not None
    assert (window.canvas.crop.width(), window.canvas.crop.height()) == (64, 24)
    assert Settings().recent_crop_rules() == [CropRule("bottom = H // 2")]
    assert len(_crop_choices(window)) == 2


def test_a_panel_shown_again_keeps_its_width(qtbot: QtBot, window: MainWindow) -> None:
    splitter = window.findChild(QSplitter)
    assert splitter is not None
    sizes = splitter.sizes()
    splitter.setSizes([sizes[0] + 100, sizes[1] - 100, sizes[2]])
    widths = splitter.sizes()
    for action_id in ("toggle_library", "focus_mode"):
        window.commands[action_id].trigger()
        qtbot.waitUntil(lambda: splitter.sizes()[0] == 0)
        window.commands[action_id].trigger()
        assert splitter.sizes() == widths


def test_a_missing_path_is_still_reported_once_the_rest_opens(
    qtbot: QtBot, window: MainWindow, photos: Path, tmp_path: Path
) -> None:
    gone = tmp_path / "gone"
    _open(qtbot, window, photos, gone)
    assert window.statusBar().currentMessage() == f"Not found: {gone}"


def test_notes_about_an_opened_folder_are_said_together(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path
) -> None:
    _open(qtbot, window, photos)
    window.commands["tag_1"].trigger()
    with (photos / DATA_DIR_NAME / LOG_FILE).open("a", encoding="utf-8") as log:
        log.write("not json\n")
    second = _window(qtbot, theme)
    _open(qtbot, second, photos)
    assert (
        second.statusBar()
        .currentMessage()
        .startswith(
            "Skipped 1 damaged line in the tag log  ·  "
            "This folder is open in another Media Tagger window"
        )
    )


def test_a_failing_crop_rule_says_why_only_when_it_is_applied(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path
) -> None:
    Settings().set_crop_rule(photos.resolve(), CropRule("right = W // (W - 64)"))
    _open(qtbot, window, photos)
    second = _window(qtbot, theme)
    _open(qtbot, second, photos)
    qtbot.waitUntil(lambda: second.canvas.crop_error != "")
    assert "open in another Media Tagger window" in second.statusBar().currentMessage()
    assert "Crop failed" in _badges(second)
    Settings().add_recent_crop_rule(CropRule("right = W // (H - 48)", "Broken"))
    _crop_choices(second)["Broken"].trigger()
    assert second.statusBar().currentMessage() == (
        "The crop rule fails on this frame: Line 1: division by zero"
    )


def _library_texts(window: MainWindow) -> set[str]:
    return {label.text() for label in window.library.findChildren(QLabel) if label.isVisible()}


def test_an_empty_folder_says_it_has_no_media_rather_than_no_folder_open(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    _open(qtbot, window, empty)
    assert "No images or videos here" in _library_texts(window)
    assert "No folder open" not in _library_texts(window)


def _tool_button(window: MainWindow, tooltip_start: str) -> QToolButton:
    return next(
        button
        for button in window.findChildren(QToolButton)
        if button.toolTip().startswith(tooltip_start)
    )


def test_the_tag_set_pencil_is_disabled_in_a_view_only_window(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, photos: Path
) -> None:
    _open(qtbot, window, photos)
    assert _tool_button(window, "Edit tag set").isEnabled()
    second = _window(qtbot, theme)
    _open(qtbot, second, photos)
    assert not _tool_button(second, "Edit tag set").isEnabled()


def test_key_hints_name_the_keys_bound_now(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _tool_button(window, "Edit tag set").toolTip() == "Edit tag set (Ctrl+T)"
    rebound = {"edit_tagset": ["Ctrl+Shift+E"], "review_next": ["Ctrl+Return"], "faster": []}
    monkeypatch.setattr(PreferencesDialog, "exec", lambda _dialog: 1)
    monkeypatch.setattr(PreferencesDialog, "overrides", lambda _dialog: rebound)
    window.commands["preferences"].trigger()
    assert _tool_button(window, "Edit tag set").toolTip() == "Edit tag set (Ctrl+Shift+E)"
    hints = {label.text() for label in window.tag_panel.findChildren(QLabel)}
    assert "No tags yet. Type a name below and press Enter, or press Ctrl+Shift+E." in hints
    assert window.tag_panel.reviewed.toolTip().splitlines()[-1] == (
        "Ctrl+Return marks reviewed and moves on; Shift+Return toggles"
    )
    assert _tool_button(window, "Playback speed").toolTip() == "Playback speed  ( [  \\ )"


def test_the_reviewed_button_says_what_reviewed_means(window: MainWindow) -> None:
    meaning = [
        "Reviewed means you're done with this file.",
        "A reviewed file with no tags was checked and nothing applies.",
    ]
    keys = "Return marks reviewed and moves on; Shift+Return toggles"
    assert window.tag_panel.reviewed.toolTip().splitlines() == [*meaning, keys]
    window.tag_panel.set_key_hints("", "", "")
    assert window.tag_panel.reviewed.toolTip().splitlines() == meaning


def test_help_opens_one_user_guide_with_the_keys_bound_now(window: MainWindow) -> None:
    window.commands["guide"].trigger()
    guide = window.findChild(UserGuide)
    assert guide is not None
    assert guide.isVisible()
    guide.show_page("reviewed")
    assert "Reviewed, no tags: checked, and nothing applies." in guide.text()
    assert "Return marks the file reviewed and moves to the next one; Down moves" in guide.text()
    window.commands.apply_shortcuts({"review_next": ["Ctrl+Return"], "next": []})
    window.commands["guide"].trigger()
    assert window.findChildren(UserGuide) == [guide]
    assert "Ctrl+Return marks the file reviewed" in guide.text()
    assert "“Next file” moves on without marking it" in guide.text()


def test_f1_opens_the_user_guide_and_shift_f1_lists_the_shortcuts(
    qtbot: QtBot, window: MainWindow
) -> None:
    with qtbot.waitActive(window):
        window.show()
    qtbot.keyClick(window, Qt.Key.Key_F1)
    guide = window.findChild(UserGuide)
    assert guide is not None
    assert guide.isVisible()
    with qtbot.waitActive(window):
        window.activateWindow()
    qtbot.keyClick(window, Qt.Key.Key_F1, Qt.KeyboardModifier.ShiftModifier)
    sheet = window.findChild(ShortcutSheet)
    assert sheet is not None
    assert sheet.isVisible()


@pytest.mark.parametrize(
    ("action_id", "dialog_type"),
    [
        ("edit_tagset", TagSetEditor),
        ("preferences", PreferencesDialog),
        ("export", ExportDialog),
        ("edit_crop", CropRuleDialog),
        ("reset", ResetDialog),
    ],
)
def test_a_closed_dialog_is_freed(
    qtbot: QtBot,
    window: MainWindow,
    photos: Path,
    monkeypatch: pytest.MonkeyPatch,
    action_id: str,
    dialog_type: type[QDialog],
) -> None:
    _open(qtbot, window, photos)
    monkeypatch.setattr(dialog_type, "exec", lambda _dialog: 0)
    window.commands[action_id].trigger()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert window.findChildren(dialog_type) == []


def test_t_steps_to_the_next_theme_and_says_which(
    qtbot: QtBot, window: MainWindow, theme: ThemeManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    toasts: list[str] = []
    monkeypatch.setattr(window.canvas, "toast", lambda text, *_: toasts.append(text))
    keys = list(FAMILIES)
    start = keys.index(theme.appearance.family)
    following = keys[(start + 1) % len(keys)]
    qtbot.keyClick(window.library.view, Qt.Key.Key_T)
    assert theme.appearance.family == following
    assert toasts == [f"{FAMILIES[following].label} theme"]
    assert Settings().appearance().family == following
    qtbot.keyClick(window.library.view, Qt.Key.Key_T, Qt.KeyboardModifier.ShiftModifier)
    assert theme.appearance.family == keys[start]


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Commands the window starts on its own, recorded instead of run."""
    commands: list[list[str]] = []

    def start(program: str, arguments: list[str]) -> tuple[bool, int]:
        commands.append([program, *arguments])
        return True, 4242

    monkeypatch.setattr(QProcess, "startDetached", start)
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", "/checkout/bin/media-tagger")
    return commands


@pytest.fixture
def new_commit(monkeypatch: pytest.MonkeyPatch) -> update.Status:
    """An updater that finds one new commit and installs it without fail."""
    installation = update.Installation(update.Method.CHECKOUT, Path("/checkout"))
    status = update.Status(installation, "a" * 40, "b" * 40, available=True)
    monkeypatch.setattr(update, "detect", lambda: installation)
    monkeypatch.setattr(update, "check", lambda _installation: status)
    monkeypatch.setattr(update, "apply", lambda _status: status.target)
    return status


def test_help_update_restarts_into_the_new_version_in_the_same_folder(
    qtbot: QtBot,
    window: MainWindow,
    photos: Path,
    started: list[list[str]],
    new_commit: update.Status,
) -> None:
    _open(qtbot, window, photos)
    window.commands["update"].trigger()
    dialog = window.findChild(UpdateDialog)
    assert dialog is not None and dialog.isVisible()
    qtbot.waitUntil(dialog.update_button.isVisible)
    window.commands["update"].trigger()
    assert window.findChildren(UpdateDialog) == [dialog]
    qtbot.waitUntil(dialog.update_button.isVisible)
    qtbot.mouseClick(dialog.update_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(dialog.restart_button.isVisible)
    qtbot.mouseClick(dialog.restart_button, Qt.MouseButton.LeftButton)
    assert started == [["/checkout/bin/media-tagger", str(photos)]]
    assert not window.isVisible()


def test_a_restart_that_cant_start_keeps_the_window(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QProcess, "startDetached", lambda program, arguments: (False, 0))
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", "/checkout/bin/media-tagger")
    window._restart()
    assert window.isVisible()
    assert window.statusBar().currentMessage() == (
        "Couldn't start /checkout/bin/media-tagger: start Media Tagger again"
    )


def _cached_thumb() -> Path:
    thumb = paths.cache_dir() / "thumbs" / "ab" / "abcd.thumb"
    thumb.parent.mkdir(parents=True, exist_ok=True)
    thumb.write_bytes(b"x" * 128)
    return thumb


def test_help_reset_forgets_settings_and_cache_and_starts_afresh(
    qtbot: QtBot,
    window: MainWindow,
    theme: ThemeManager,
    photos: Path,
    started: list[list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _open(qtbot, window, photos)
    qtbot.keyClick(window.library.view, Qt.Key.Key_1)
    thumb = _cached_thumb()
    media_and_tags = sorted(photos.rglob("*"))
    assert (paths.config_dir() / DEFAULT_TAGSET_FILE).is_file()
    window._settings.set_window_state("splitter", QByteArray(b"not written yet"))
    monkeypatch.setattr(ResetDialog, "exec", lambda _dialog: 1)
    window.commands["reset"].trigger()
    assert not window.isVisible()
    assert started == [["/checkout/bin/media-tagger"]]
    assert not thumb.exists()
    assert sorted(photos.rglob("*")) == media_and_tags
    theme.cycle_family(1)
    window._settings.sync()
    assert not paths.config_dir().exists()


def test_a_reset_of_the_cache_alone_keeps_the_settings(
    qtbot: QtBot,
    window: MainWindow,
    started: list[list[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thumb = _cached_thumb()

    def keep_settings(dialog: ResetDialog) -> int:
        dialog.settings_box.setChecked(False)
        return 1

    monkeypatch.setattr(ResetDialog, "exec", keep_settings)
    window.commands["reset"].trigger()
    assert started == [["/checkout/bin/media-tagger"]]
    assert not thumb.exists()
    assert (paths.config_dir() / DEFAULT_TAGSET_FILE).is_file()
    assert Settings().window_state("geometry") is not None
