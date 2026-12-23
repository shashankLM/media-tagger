from __future__ import annotations

import errno
import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from media_tagger.core import paths, taglog
from media_tagger.core.media import scan
from media_tagger.core.taglog import Annotation, TagLog
from media_tagger.core.tagset import TagSet, TagSetError
from media_tagger.core.workspace import (
    DATA_DIR_NAME,
    LOG_FILE,
    TAGSET_FILE,
    ReadOnlyError,
    Workspace,
    tag_root,
)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "media"
    root.mkdir()
    for name in ("a.jpg", "b.jpg", "c.mp4"):
        (root / name).write_bytes(b"x")
    return root


@pytest.fixture
def sub(folder: Path) -> Path:
    """A folder inside ``folder`` holding d.jpg."""
    inner = folder / "sub"
    inner.mkdir()
    (inner / "d.jpg").write_bytes(b"x")
    return inner


def _tagset() -> TagSet:
    tagset = TagSet("Test")
    tagset.add("Night")
    tagset.add("Rain")
    return tagset


def _open(root: Path, tagset: TagSet | None = None) -> Workspace:
    return Workspace.open(root, scan(root), tagset)


def test_opening_and_reading_writes_nothing(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.annotation("a.jpg")
    workspace.counts()
    workspace.tag_counts()
    assert workspace.data_dir is None
    assert not (folder / DATA_DIR_NAME).exists()


def test_the_first_change_creates_the_data_folder_and_survives_reopening(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg"], "night")
    assert workspace.data_dir == folder.resolve() / DATA_DIR_NAME
    assert (workspace.data_dir / TAGSET_FILE).is_file()
    assert (workspace.data_dir / LOG_FILE).is_file()
    again = _open(folder)
    assert again.annotation("a.jpg").tags == {"night"}
    assert again.tagset.ids() == ["night", "rain"]


def test_toggle_adds_to_all_unless_all_already_have_it(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg"], "night")
    workspace.toggle_tag(["a.jpg", "b.jpg"], "night")
    assert {"night"} == workspace.annotation("a.jpg").tags == workspace.annotation("b.jpg").tags
    workspace.toggle_tag(["a.jpg", "b.jpg"], "night")
    assert not workspace.annotation("a.jpg").tags
    assert not workspace.annotation("b.jpg").tags


def test_a_no_op_returns_none_and_writes_nothing(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    assert workspace.clear_tags(["a.jpg"]) is None
    assert workspace.data_dir is None


def test_reviewed_is_independent_of_tags(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.set_reviewed(["c.mp4"], True)
    assert workspace.annotation("c.mp4") == Annotation(frozenset(), True)
    assert workspace.counts() == (0, 1, 0)


def test_comments_follow_the_earlier_ones_and_survive_reopening(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(taglog, "_login_name", lambda: "alex")
    workspace = _open(folder, _tagset())
    workspace.add_comment(["a.jpg"], "  Harsh brake\n")
    workspace.add_comment(["a.jpg", "b.jpg"], "Phone in hand\nat the light")
    texts = {
        rel: [c.text for c in _open(folder).annotation(rel).comments] for rel in ("a.jpg", "b.jpg")
    }
    assert texts == {
        "a.jpg": ["Harsh brake", "Phone in hand\nat the light"],
        "b.jpg": ["Phone in hand\nat the light"],
    }
    first, second = workspace.annotation("a.jpg").comments
    assert first.by == "alex"
    assert datetime.fromisoformat(first.at) <= datetime.fromisoformat(second.at)
    assert workspace.annotation("b.jpg").comments == (second,)
    assert workspace.counts() == (0, 0, 2)


def test_an_empty_comment_adds_nothing(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    assert workspace.add_comment(["a.jpg"], " \n\t") is None
    assert workspace.data_dir is None


def test_undo_takes_a_comment_back_and_tag_edits_keep_comments(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.add_comment(["a.jpg", "b.jpg"], "Harsh brake")
    workspace.toggle_tag(["a.jpg"], "night")
    workspace.undo()
    assert len(workspace.annotation("a.jpg").comments) == 1
    workspace.undo()
    assert workspace.annotation("a.jpg") == workspace.annotation("b.jpg") == Annotation()
    assert workspace.counts() == (0, 0, 0)
    workspace.redo()
    workspace.toggle_tag(["a.jpg"], "rain")
    without_rain = workspace.tagset.copy()
    without_rain.remove("rain")
    workspace.update_tagset(without_rain)
    assert [c.text for c in _open(folder).annotation("a.jpg").comments] == ["Harsh brake"]
    assert workspace.counts() == (0, 0, 2)


def test_undo_and_redo_append_rather_than_rewrite(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg", "b.jpg"], "rain")
    assert workspace.data_dir is not None
    log = workspace.data_dir / LOG_FILE
    lines = len(log.read_text(encoding="utf-8").splitlines())

    undone = workspace.undo()
    assert undone is not None
    assert set(undone.paths) == {"a.jpg", "b.jpg"}
    assert not workspace.annotation("a.jpg").tags
    assert len(log.read_text(encoding="utf-8").splitlines()) == lines + 2
    assert not _open(folder).annotation("a.jpg").tags

    workspace.redo()
    assert _open(folder).annotation("b.jpg").tags == {"rain"}
    assert not workspace.can_redo


def test_a_new_edit_clears_redo(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg"], "rain")
    workspace.undo()
    workspace.toggle_tag(["b.jpg"], "night")
    assert workspace.can_undo
    assert not workspace.can_redo


def test_tags_a_newer_media_tagger_wrote_are_shown_but_never_written(folder: Path) -> None:
    writer = _open(folder, _tagset())
    writer.toggle_tag(["a.jpg"], "night")
    log = folder / DATA_DIR_NAME / LOG_FILE
    newer = json.dumps({"format": taglog.FORMAT, "version": taglog.VERSION + 1})
    log.write_text(f"{newer}\n{log.read_text(encoding='utf-8')}", encoding="utf-8")
    before = log.read_bytes()
    reader = Workspace.open(folder, scan(folder))
    assert reader.newer and reader.read_only
    assert reader.annotation("a.jpg").tags == {"night"}
    with pytest.raises(ReadOnlyError):
        reader.toggle_tag(["b.jpg"], "night")
    assert log.read_bytes() == before


def test_a_read_only_workspace_refuses_every_write(folder: Path) -> None:
    writer = _open(folder, _tagset())
    writer.toggle_tag(["a.jpg"], "night")
    data = folder / DATA_DIR_NAME
    before = {name: (data / name).read_bytes() for name in (LOG_FILE, TAGSET_FILE)}
    reader = Workspace.open(folder, scan(folder), read_only=True)
    writes = (
        lambda: reader.toggle_tag(["a.jpg"], "rain"),
        lambda: reader.set_tags(["b.jpg"], frozenset({"rain"})),
        lambda: reader.clear_tags(["a.jpg"]),
        lambda: reader.set_reviewed(["a.jpg"], True),
        lambda: reader.add_comment(["a.jpg"], "Harsh brake"),
        reader.undo,
        reader.redo,
        lambda: reader.update_tagset(TagSet("Other")),
    )
    for write in writes:
        with pytest.raises(ReadOnlyError):
            write()
    assert reader.annotation("a.jpg").tags == {"night"}
    assert [tag.name for tag in reader.tagset] == ["Night", "Rain"]
    assert {name: (data / name).read_bytes() for name in before} == before


def test_a_read_only_folder_falls_back_to_the_data_dir(folder: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("root ignores directory permissions")
    folder.chmod(0o555)
    try:
        workspace = _open(folder, _tagset())
        workspace.toggle_tag(["a.jpg"], "night")
        assert workspace.data_dir is not None
        assert workspace.uses_fallback
        assert workspace.data_dir.is_relative_to(paths.data_dir())
        root_note = (workspace.data_dir / "root.txt").read_text(encoding="utf-8")
        assert root_note.strip() == str(folder.resolve())
        assert _open(folder).annotation("a.jpg").tags == {"night"}
    finally:
        folder.chmod(0o755)


def test_deleting_a_tag_strips_it_everywhere_and_clears_undo(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg", "b.jpg"], "night")
    workspace.toggle_tag(["a.jpg"], "rain")
    trimmed = workspace.tagset.copy()
    trimmed.remove("night")

    change = workspace.update_tagset(trimmed)

    assert change is not None
    assert set(change.paths) == {"a.jpg", "b.jpg"}
    assert workspace.annotation("a.jpg").tags == {"rain"}
    assert workspace.annotation("b.jpg") == Annotation()
    assert not workspace.can_undo
    reopened = _open(folder)
    assert reopened.tagset.ids() == ["rain"]
    assert reopened.annotation("a.jpg").tags == {"rain"}


@pytest.mark.parametrize("content", [b"{", b'{"name": "Caf\xe9", "tags": []}'])
def test_an_unreadable_tag_set_file_is_an_error_not_a_guess(folder: Path, content: bytes) -> None:
    data = folder / DATA_DIR_NAME
    data.mkdir()
    (data / TAGSET_FILE).write_bytes(content)
    with pytest.raises(TagSetError):
        _open(folder)


def test_a_file_is_found_by_the_path_the_scan_gives_it(folder: Path, tmp_path: Path) -> None:
    workspace = _open(folder)
    found = workspace.item_at(folder.resolve() / "b.jpg")
    assert found is not None and found.rel == "b.jpg"
    assert workspace.item_at(folder.resolve() / "notes.txt") is None
    assert workspace.item_at(tmp_path / "b.jpg") is None


def test_the_nearest_folder_with_tag_data_is_the_tag_root(folder: Path, sub: Path) -> None:
    assert tag_root(sub) == sub.resolve()
    _open(folder, _tagset()).toggle_tag(["a.jpg"], "night")
    assert tag_root(sub) == folder.resolve()
    (sub / DATA_DIR_NAME).mkdir()
    assert tag_root(sub) == sub.resolve()


def test_a_folder_inside_a_tagged_folder_shows_and_adds_to_its_tags(
    folder: Path, sub: Path
) -> None:
    _open(folder, _tagset()).toggle_tag(["sub/d.jpg"], "night")
    inner = Workspace.open(sub, scan(sub), root=tag_root(sub))
    assert (inner.root, inner.folder) == (folder.resolve(), sub.resolve())
    assert [item.rel for item in inner.items] == ["sub/d.jpg"]
    assert inner.annotation("sub/d.jpg").tags == {"night"}
    assert inner.tagset.ids() == ["night", "rain"]
    assert inner.counts() == (1, 0, 0)
    inner.toggle_tag(["sub/d.jpg"], "rain")
    assert not (sub / DATA_DIR_NAME).exists()
    assert _open(folder).annotation("sub/d.jpg").tags == {"night", "rain"}


def test_a_read_only_tagged_folder_lends_its_tags_from_the_data_dir(
    folder: Path, sub: Path
) -> None:
    if os.geteuid() == 0:
        pytest.skip("root ignores directory permissions")
    folder.chmod(0o555)
    try:
        _open(folder, _tagset()).toggle_tag(["sub/d.jpg"], "night")
        assert tag_root(sub) == folder.resolve()
        inner = Workspace.open(sub, scan(sub), root=tag_root(sub))
        assert inner.uses_fallback
        assert inner.annotation("sub/d.jpg").tags == {"night"}
    finally:
        folder.chmod(0o755)


def test_tags_of_files_that_are_gone_are_kept_but_not_counted(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg", "b.jpg"], "night")
    (folder / "a.jpg").unlink()
    again = _open(folder)
    assert again.counts() == (1, 0, 0)
    assert again.tag_counts()["night"] == 1


def test_counts_follow_edits_undo_and_tag_deletion(folder: Path) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg", "b.jpg"], "night")
    workspace.toggle_tag(["a.jpg"], "rain")
    workspace.set_reviewed(["b.jpg"], True)
    assert workspace.counts() == (2, 1, 0)
    assert workspace.tag_counts() == {"night": 2, "rain": 1}

    workspace.undo()
    workspace.toggle_tag(["a.jpg", "b.jpg"], "night")
    assert workspace.counts() == (1, 0, 0)
    assert workspace.tag_counts() == {"rain": 1}

    without_rain = workspace.tagset.copy()
    without_rain.remove("rain")
    workspace.update_tagset(without_rain)
    assert workspace.counts() == (0, 0, 0)
    assert workspace.tag_counts() == {}


def _full_disk(*_args: object) -> None:
    raise OSError(errno.ENOSPC, "No space left on device")


def test_a_failed_first_save_can_be_tried_again(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _open(folder, _tagset())
    with monkeypatch.context() as patch:
        patch.setattr(TagSet, "save", _full_disk)
        with pytest.raises(OSError):
            workspace.toggle_tag(["a.jpg"], "night")
    assert workspace.annotation("a.jpg") == Annotation()
    assert workspace.toggle_tag(["a.jpg"], "night") is not None
    assert _open(folder).annotation("a.jpg").tags == {"night"}


def test_a_tag_set_that_fails_to_save_is_not_taken_on(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg"], "night")
    trimmed = workspace.tagset.copy()
    trimmed.remove("night")
    with monkeypatch.context() as patch:
        patch.setattr(TagSet, "save", _full_disk)
        with pytest.raises(OSError):
            workspace.update_tagset(trimmed)
    assert workspace.tagset.ids() == ["night", "rain"]
    assert workspace.annotation("a.jpg").tags == {"night"}


def test_an_undo_or_redo_that_fails_to_save_keeps_its_step(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _open(folder, _tagset())
    workspace.toggle_tag(["a.jpg"], "night")
    with monkeypatch.context() as patch:
        patch.setattr(TagLog, "append", _full_disk)
        with pytest.raises(OSError):
            workspace.undo()
    assert (workspace.can_undo, workspace.can_redo) == (True, False)
    assert workspace.undo() is not None
    with monkeypatch.context() as patch:
        patch.setattr(TagLog, "append", _full_disk)
        with pytest.raises(OSError):
            workspace.redo()
    assert (workspace.can_undo, workspace.can_redo) == (False, True)
    assert workspace.redo() is not None
    assert workspace.annotation("a.jpg").tags == {"night"}
