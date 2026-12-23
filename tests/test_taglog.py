from __future__ import annotations

import errno
import json
from pathlib import Path

import pytest

from media_tagger.core import taglog
from media_tagger.core.taglog import (
    FORMAT,
    UNCOMMENTED_VERSION,
    VERSION,
    Annotation,
    Comment,
    Folded,
    TagLog,
    fold,
    read,
)

HEADER = json.dumps({"format": FORMAT, "version": VERSION})
COMMENTED = Annotation(comments=(Comment("Harsh brake", "alex", "2026-12-23T14:05:00.000+00:00"),))


def _line(path: str, tags: list[str], reviewed: bool = False) -> str:
    return json.dumps({"path": path, "tags": tags, "reviewed": reviewed})


def test_the_last_line_for_a_path_wins() -> None:
    folded = fold([_line("a.jpg", ["x"]), _line("a.jpg", ["y"], reviewed=True)])
    assert folded.annotations == {"a.jpg": Annotation(frozenset({"y"}), True)}


def test_an_empty_state_removes_the_path() -> None:
    folded = fold([_line("a.jpg", ["x"]), _line("a.jpg", [])])
    assert folded.annotations == {}


def test_torn_and_malformed_lines_are_skipped_and_counted() -> None:
    lines = [
        _line("a.jpg", ["x"]),
        '{"path": "b.jpg", "tags": [1]}',
        "[1, 2]",
        '{"path": "c.jpg", "tags": ["y"]',
        "",
    ]
    folded = fold(lines)
    assert folded.annotations == {"a.jpg": Annotation(frozenset({"x"}))}
    assert folded.skipped == 3


def test_headers_are_ignored_wherever_they_appear() -> None:
    folded = fold([HEADER, _line("a.jpg", ["x"]), HEADER, _line("b.jpg", ["y"])])
    assert set(folded.annotations) == {"a.jpg", "b.jpg"}
    assert folded.skipped == 0


def test_a_log_a_newer_format_wrote_is_read_and_marked_newer() -> None:
    newer = json.dumps({"format": FORMAT, "version": VERSION + 1})
    folded = fold([HEADER, _line("a.jpg", ["x"]), newer, _line("b.jpg", ["y"])])
    assert set(folded.annotations) == {"a.jpg", "b.jpg"}
    assert folded.newer
    assert fold([json.dumps({"format": FORMAT}), _line("a.jpg", ["x"])]).newer
    others = [HEADER, json.dumps({"format": "media-tagger/other", "version": VERSION + 1})]
    assert not fold(others).newer


def test_append_writes_one_header_then_records_with_sorted_tags(tmp_path: Path) -> None:
    path = tmp_path / "tags.jsonl"
    log = TagLog(path)
    log.append({"a.jpg": Annotation(frozenset({"z", "b"}), True)})
    log.append({"b.jpg": Annotation()})
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert json.loads(lines[0]) == {"format": FORMAT, "version": UNCOMMENTED_VERSION}
    first = json.loads(lines[1])
    assert (first["path"], first["tags"], first["reviewed"]) == ("a.jpg", ["b", "z"], True)
    assert first["at"]
    assert read(path).annotations == {"a.jpg": Annotation(frozenset({"b", "z"}), True)}


def _versions(path: Path) -> list[int]:
    """The version each header line names, in order."""
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [record["version"] for record in records if "format" in record]


def test_comments_are_written_and_read_back_in_order(tmp_path: Path) -> None:
    path = tmp_path / "tags.jsonl"
    comments = (
        Comment("Harsh brake", "alex", "2026-12-23T14:05:00.000+00:00"),
        Comment("Phone in hand\nat the light", "sam", "2026-12-23T16:40:00.000+00:00"),
    )
    TagLog(path).append({"a.mp4": Annotation(frozenset({"night"}), comments=comments)})
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert record["comments"][1] == {
        "text": "Phone in hand\nat the light",
        "by": "sam",
        "at": "2026-12-23T16:40:00.000+00:00",
    }
    assert read(path).annotations == {"a.mp4": Annotation(frozenset({"night"}), comments=comments)}


def test_a_log_says_version_1_until_its_first_comment(tmp_path: Path) -> None:
    path = tmp_path / "tags.jsonl"
    log = TagLog(path)
    log.append({"a.jpg": Annotation(frozenset({"x"}))})
    log.append({"b.jpg": Annotation(frozenset({"y"}))})
    assert _versions(path) == [UNCOMMENTED_VERSION]
    log.append({"a.jpg": COMMENTED})
    log.append({"b.jpg": COMMENTED})
    assert _versions(path) == [UNCOMMENTED_VERSION, VERSION]
    lines = path.read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[3]) == {"format": FORMAT, "version": VERSION}
    assert "comments" in json.loads(lines[4])
    assert read(path).version == VERSION
    TagLog(path, read(path).version).append({"c.jpg": COMMENTED})
    assert _versions(path) == [UNCOMMENTED_VERSION, VERSION]


def test_a_log_begun_with_a_comment_starts_at_version_2(tmp_path: Path) -> None:
    path = tmp_path / "tags.jsonl"
    TagLog(path).append({"a.jpg": COMMENTED})
    assert _versions(path) == [VERSION]


def test_a_failed_write_says_the_version_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "tags.jsonl"
    log = TagLog(path)
    log.append({"a.jpg": Annotation(frozenset({"x"}))})

    def full_disk(*_args: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(taglog, "append_lines", full_disk)
        with pytest.raises(OSError):
            log.append({"a.jpg": COMMENTED})
    log.append({"a.jpg": COMMENTED})
    assert _versions(path) == [UNCOMMENTED_VERSION, VERSION]


def test_a_release_that_reads_only_version_1_opens_commented_logs_view_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plain, commented = tmp_path / "plain.jsonl", tmp_path / "commented.jsonl"
    TagLog(plain).append({"a.jpg": Annotation(frozenset({"x"}))})
    TagLog(commented).append({"a.jpg": Annotation(frozenset({"x"}))})
    TagLog(commented, 1).append({"a.jpg": COMMENTED})
    monkeypatch.setattr(taglog, "VERSION", 1)
    assert not read(plain).newer
    assert read(commented).newer


@pytest.mark.parametrize(
    "comments",
    [
        "Harsh brake",
        ["Harsh brake"],
        [{"by": "alex"}],
        [{"text": ""}],
        [{"text": "Harsh brake", "by": 7}],
        [{"text": "Harsh brake", "at": None}],
    ],
)
def test_a_line_with_malformed_comments_is_skipped(comments: object) -> None:
    line = json.dumps({"path": "a.jpg", "tags": ["x"], "comments": comments})
    folded = fold([_line("a.jpg", ["y"]), line])
    assert folded.annotations == {"a.jpg": Annotation(frozenset({"y"}))}
    assert folded.skipped == 1


def test_a_file_with_only_comments_is_kept() -> None:
    line = json.dumps({"path": "a.jpg", "tags": [], "comments": [{"text": "Harsh brake"}]})
    assert fold([line]).annotations == {"a.jpg": Annotation(comments=(Comment("Harsh brake"),))}


def test_reading_a_missing_log_gives_an_empty_state(tmp_path: Path) -> None:
    assert read(tmp_path / "missing.jsonl") == Folded()


def test_a_torn_multibyte_character_costs_only_its_line(tmp_path: Path) -> None:
    path = tmp_path / "tags.jsonl"
    torn = json.dumps({"path": "é.jpg", "tags": ["y"]}, ensure_ascii=False).encode()[:11]
    path.write_bytes((_line("a.jpg", ["x"]) + "\n").encode() + torn)
    folded = read(path)
    assert folded.annotations == {"a.jpg": Annotation(frozenset({"x"}))}
    assert folded.skipped == 1
