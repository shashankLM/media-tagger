from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from media_tagger.core import taglog
from media_tagger.core.export import (
    NO_TAGS_FOLDER,
    ExportError,
    comments_cell,
    export_csv,
    export_json,
    export_tag_folders,
)
from media_tagger.core.media import scan
from media_tagger.core.taglog import Comment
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
        ["path", "kind", "reviewed", "tags", "comments"],
        ["a.jpg", "image", "0", "Night;Rain", ""],
        ["c.png", "image", "1", "", ""],
        ["sub/b.mp4", "video", "0", "", ""],
    ]


def test_one_hot_csv_has_a_column_per_tag(workspace: Workspace, tmp_path: Path) -> None:
    out = tmp_path / "tags.csv"
    export_csv(workspace, out, one_hot=True)
    header, first, *_ = _read_csv(out)
    assert header == ["path", "kind", "reviewed", "Night", "Rain", "comments"]
    assert first == ["a.jpg", "image", "0", "1", "1", ""]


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
        "comments": [],
    }
    assert len(document["items"]) == 3


def test_unknown_tag_ids_are_written_raw_not_dropped(workspace: Workspace, tmp_path: Path) -> None:
    workspace.set_tags(["c.png"], frozenset({"mystery"}))
    out = tmp_path / "tags.csv"
    export_csv(workspace, out)
    assert _read_csv(out)[2] == ["c.png", "image", "1", "mystery", ""]


def test_one_hot_csv_gives_unknown_tag_ids_a_column_too(
    workspace: Workspace, tmp_path: Path
) -> None:
    workspace.set_tags(["c.png"], frozenset({"mystery"}))
    out = tmp_path / "tags.csv"
    export_csv(workspace, out, one_hot=True)
    header, first, second, _ = _read_csv(out)
    assert header == ["path", "kind", "reviewed", "Night", "Rain", "mystery", "comments"]
    assert first == ["a.jpg", "image", "0", "1", "1", "0", ""]
    assert second == ["c.png", "image", "1", "0", "0", "1", ""]


def test_comments_share_a_cell_each_after_a_line_naming_when_and_who(
    workspace: Workspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(taglog, "_login_name", lambda: "alex")
    workspace.add_comment(["sub/b.mp4"], "Harsh brake")
    workspace.add_comment(["sub/b.mp4"], "Phone in hand\nat the light")
    first, second = workspace.annotation("sub/b.mp4").comments
    cell = f"[{first.at} alex]\nHarsh brake\n[{second.at} alex]\nPhone in hand\nat the light"
    out = tmp_path / "tags.csv"
    export_csv(workspace, out)
    assert _read_csv(out)[3] == ["sub/b.mp4", "video", "0", "", cell]
    export_csv(workspace, out, one_hot=True)
    assert _read_csv(out)[3][-1] == cell
    export_json(workspace, tmp_path / "tags.json")
    document = json.loads((tmp_path / "tags.json").read_text(encoding="utf-8"))
    assert document["items"][2]["comments"] == [
        {"text": "Harsh brake", "by": "alex", "at": first.at},
        {"text": "Phone in hand\nat the light", "by": "alex", "at": second.at},
    ]


def test_a_comment_without_an_author_or_time_still_starts_its_own_line() -> None:
    comments = [Comment("Harsh brake", at="2026-12-23T14:05:00.000+00:00"), Comment("Fog")]
    assert comments_cell(comments) == "[2026-12-23T14:05:00.000+00:00]\nHarsh brake\n[]\nFog"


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
