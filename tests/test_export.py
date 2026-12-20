from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from media_tagger.core.export import (
    NO_TAGS_FOLDER,
    ExportError,
    export_csv,
    export_json,
    export_tag_folders,
)
from media_tagger.core.media import scan
from media_tagger.core.tagset import TagSet
from media_tagger.core.workspace import Workspace


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    root = tmp_path / "media"
    for rel in ("a.jpg", "sub/b.mp4", "c.png"):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    tagset = TagSet()
    tagset.add("Night")
    tagset.add("Rain")
    workspace = Workspace.open(root, scan(root), tagset)
    workspace.toggle_tag(["a.jpg"], "rain")
    workspace.toggle_tag(["a.jpg"], "night")
    workspace.set_reviewed(["c.png"], True)
    return workspace


def _read_csv(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def test_csv_lists_every_file_with_tags_in_tag_set_order(
    workspace: Workspace, tmp_path: Path
) -> None:
    out = tmp_path / "tags.csv"
    assert export_csv(workspace, out) == 3
    assert _read_csv(out) == [
        ["path", "kind", "reviewed", "tags"],
        ["a.jpg", "image", "0", "Night;Rain"],
        ["c.png", "image", "1", ""],
        ["sub/b.mp4", "video", "0", ""],
    ]


def test_one_hot_csv_has_a_column_per_tag(workspace: Workspace, tmp_path: Path) -> None:
    out = tmp_path / "tags.csv"
    export_csv(workspace, out, one_hot=True)
    header, first, *_ = _read_csv(out)
    assert header == ["path", "kind", "reviewed", "Night", "Rain"]
    assert first == ["a.jpg", "image", "0", "1", "1"]


def test_json_carries_the_tag_set_and_every_item(workspace: Workspace, tmp_path: Path) -> None:
    out = tmp_path / "tags.json"
    export_json(workspace, out)
    document = json.loads(out.read_text(encoding="utf-8"))
    assert [tag["name"] for tag in document["tagset"]["tags"]] == ["Night", "Rain"]
    assert document["items"][0] == {
        "path": "a.jpg",
        "kind": "image",
        "tags": ["Night", "Rain"],
        "reviewed": False,
    }
    assert len(document["items"]) == 3


def test_unknown_tag_ids_are_written_raw_not_dropped(workspace: Workspace, tmp_path: Path) -> None:
    workspace.set_tags(["c.png"], frozenset({"mystery"}))
    out = tmp_path / "tags.csv"
    export_csv(workspace, out)
    assert _read_csv(out)[2] == ["c.png", "image", "1", "mystery"]


def test_one_hot_csv_gives_unknown_tag_ids_a_column_too(
    workspace: Workspace, tmp_path: Path
) -> None:
    workspace.set_tags(["c.png"], frozenset({"mystery"}))
    out = tmp_path / "tags.csv"
    export_csv(workspace, out, one_hot=True)
    header, first, second, _ = _read_csv(out)
    assert header == ["path", "kind", "reviewed", "Night", "Rain", "mystery"]
    assert first == ["a.jpg", "image", "0", "1", "1", "0"]
    assert second == ["c.png", "image", "1", "0", "0", "1"]


def test_tag_folders_hold_a_symlink_per_tag(workspace: Workspace, tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert export_tag_folders(workspace, out) == 3
    link = out / "Night" / "a.jpg"
    assert link.is_symlink()
    assert link.resolve() == (workspace.root / "a.jpg").resolve()
    assert (out / NO_TAGS_FOLDER / "c.png").is_symlink()
    assert export_tag_folders(workspace, out) == 3


def test_tag_folders_refuse_a_folder_inside_the_workspace(workspace: Workspace) -> None:
    for inside in (workspace.root, workspace.root / "by tag"):
        with pytest.raises(ExportError):
            export_tag_folders(workspace, inside)
    assert not (workspace.root / "by tag").exists()
