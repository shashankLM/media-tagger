from __future__ import annotations

import json
from pathlib import Path

from media_tagger.core.taglog import FORMAT, VERSION, Annotation, Folded, TagLog, fold, read

HEADER = json.dumps({"format": FORMAT, "version": VERSION})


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
    assert json.loads(lines[0]) == {"format": FORMAT, "version": VERSION}
    first = json.loads(lines[1])
    assert (first["path"], first["tags"], first["reviewed"]) == ("a.jpg", ["b", "z"], True)
    assert first["at"]
    assert read(path).annotations == {"a.jpg": Annotation(frozenset({"b", "z"}), True)}


def test_reading_a_missing_log_gives_an_empty_state(tmp_path: Path) -> None:
    assert read(tmp_path / "missing.jsonl") == Folded()


def test_a_torn_multibyte_character_costs_only_its_line(tmp_path: Path) -> None:
    path = tmp_path / "tags.jsonl"
    torn = json.dumps({"path": "é.jpg", "tags": ["y"]}, ensure_ascii=False).encode()[:11]
    path.write_bytes((_line("a.jpg", ["x"]) + "\n").encode() + torn)
    folded = read(path)
    assert folded.annotations == {"a.jpg": Annotation(frozenset({"x"}))}
    assert folded.skipped == 1
