from __future__ import annotations

from pathlib import Path

from media_tagger.core.media import MediaKind, collect, kind_of, natural_key, scan


def _touch(root: Path, *rels: str) -> None:
    for rel in rels:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 3)


def test_kind_is_decided_by_extension_ignoring_case() -> None:
    assert kind_of("a.JPG") is MediaKind.IMAGE
    assert kind_of("b.MkV") is MediaKind.VIDEO
    assert kind_of("notes.txt") is None
    assert kind_of("archive.tar.gz") is None


def test_natural_order_puts_2_before_10_and_ignores_case() -> None:
    names = ["clip10.mp4", "Clip2.mp4", "clip1.mp4", "a.jpg"]
    assert sorted(names, key=natural_key) == ["a.jpg", "clip1.mp4", "Clip2.mp4", "clip10.mp4"]


def test_scan_lists_media_naturally_sorted_and_skips_hidden_things(tmp_path: Path) -> None:
    _touch(
        tmp_path,
        "clip10.mp4",
        "clip2.mp4",
        "B.PNG",
        "a.jpg",
        "notes.txt",
        ".hidden.jpg",
        ".media-tagger/x.jpg",
        "sub/c.webp",
        "sub/.git/d.jpg",
    )
    rels = [item.rel for item in scan(tmp_path)]
    assert rels == ["a.jpg", "B.PNG", "clip2.mp4", "clip10.mp4", "sub/c.webp"]


def test_scan_records_kind_size_and_absolute_path(tmp_path: Path) -> None:
    _touch(tmp_path, "sub/v.mov")
    (item,) = scan(tmp_path)
    assert item.kind is MediaKind.VIDEO
    assert item.size == 3
    assert item.path == tmp_path.resolve() / "sub" / "v.mov"
    assert (item.name, item.folder) == ("v.mov", "sub")


def test_scan_without_recursion_stays_at_the_top(tmp_path: Path) -> None:
    _touch(tmp_path, "a.jpg", "sub/b.jpg")
    assert [item.rel for item in scan(tmp_path, recursive=False)] == ["a.jpg"]


def test_scan_does_not_follow_folder_symlinks(tmp_path: Path) -> None:
    _touch(tmp_path, "a.jpg")
    (tmp_path / "loop").symlink_to(tmp_path, target_is_directory=True)
    assert [item.rel for item in scan(tmp_path)] == ["a.jpg"]


def test_scan_stops_when_cancelled(tmp_path: Path) -> None:
    _touch(tmp_path, "a/1.jpg", "b/2.jpg")
    assert scan(tmp_path, cancelled=lambda: True) == []


def test_collect_roots_mixed_inputs_at_their_common_folder(tmp_path: Path) -> None:
    _touch(tmp_path, "x/a.jpg", "y/b.mp4", "y/deeper/c.png", "y/notes.txt")
    root, items = collect([tmp_path / "x" / "a.jpg", tmp_path / "y"])
    assert root == tmp_path.resolve()
    assert [item.rel for item in items] == ["x/a.jpg", "y/b.mp4", "y/deeper/c.png"]


def test_collect_drops_duplicates_and_non_media(tmp_path: Path) -> None:
    _touch(tmp_path, "a.jpg", "b.txt")
    root, items = collect([tmp_path / "a.jpg", tmp_path / "a.jpg", tmp_path / "b.txt"])
    assert root == tmp_path.resolve()
    assert [item.rel for item in items] == ["a.jpg"]
