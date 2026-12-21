"""The tag log: an append-only record of every change, folded on read.

Each line is a JSON object holding one file's complete state after a change::

    {"path":"clips/a.mp4","tags":["night","rain"],"reviewed":true,"at":"2026-12-20T10:31:02.123+00:00","by":"shashank"}

**A log, not a JSON file rewritten on every change.** An append is cheap and leaves every
earlier line untouched, so a crash can cost at most the line being written. The log is
also the history (who tagged what, and when), and two people's logs, or two passes,
combine by concatenation.

**Whole states, not "added X" deltas.** Folding is then "the last line for a path wins",
and any single line means something on its own.

The rules that keep that true:

* Lines are only ever appended. Undo appends the earlier state again; nothing rewrites.
* File order is the contract: the last line for a path wins.
* A line that does not parse, typically a torn final line from a crash, is skipped and
  counted, never fatal.
"""

from __future__ import annotations

import getpass
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from media_tagger.core.atomic import append_lines

FORMAT = "media-tagger/tags"
VERSION = 1


@dataclass(frozen=True, slots=True)
class Annotation:
    tags: frozenset[str] = frozenset()
    reviewed: bool = False

    @property
    def is_empty(self) -> bool:
        return not self.tags and not self.reviewed


EMPTY = Annotation()


@dataclass(frozen=True, slots=True)
class Folded:
    annotations: dict[str, Annotation] = field(default_factory=dict)
    #: Lines that did not parse and were skipped.
    skipped: int = 0
    #: A header says a newer Media Tagger wrote the log, in a format this one may misread.
    newer: bool = False


def fold(lines: Iterable[str]) -> Folded:
    state: dict[str, Annotation] = {}
    skipped = 0
    newer = False
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            skipped += 1
            continue
        if isinstance(record, dict) and "format" in record:
            # A header, possibly mid-file after two logs were concatenated.
            newer = newer or _newer(record)
            continue
        parsed = _parse(record)
        if parsed is None:
            skipped += 1
            continue
        path, annotation = parsed
        if annotation.is_empty:
            state.pop(path, None)
        else:
            state[path] = annotation
    return Folded(state, skipped, newer)


def read(path: Path) -> Folded:
    try:
        # errors="replace": a crash mid-way through a multi-byte character must cost that
        # one line, not make the whole log unreadable.
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return Folded()
    return fold(text.splitlines())


class TagLog:
    """Appends records to one log file, starting it with a header line on first write."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._user = _login_name()

    def append(self, changes: Mapping[str, Annotation]) -> None:
        if not changes:
            return
        lines: list[str] = []
        if not self.path.exists():
            lines.append(_dump({"format": FORMAT, "version": VERSION}))
        at = datetime.now(UTC).isoformat(timespec="milliseconds")
        for path, annotation in changes.items():
            record = {
                "path": path,
                "tags": sorted(annotation.tags),
                "reviewed": annotation.reviewed,
                "at": at,
                "by": self._user,
            }
            lines.append(_dump(record))
        append_lines(self.path, lines)


def _newer(header: dict[str, Any]) -> bool:
    """Whether ``header`` starts a log of ours in a format newer than this code writes."""
    version = header.get("version")
    return header.get("format") == FORMAT and not (isinstance(version, int) and version <= VERSION)


def _parse(record: Any) -> tuple[str, Annotation] | None:
    if not isinstance(record, dict):
        return None
    path, tags = record.get("path"), record.get("tags", [])
    reviewed = record.get("reviewed", False)
    if not isinstance(path, str) or not path:
        return None
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        return None
    if not isinstance(reviewed, bool):
        return None
    return path, Annotation(frozenset(tags), reviewed)


def _dump(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def _login_name() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError):  # no login name and no LOGNAME/USER in the environment
        return ""
