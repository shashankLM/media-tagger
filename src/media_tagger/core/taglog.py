"""The tag log: an append-only record of every change, folded on read.

Each line is a JSON object holding one file's complete state after a change::

    {"path":"clips/a.mp4","tags":["night","rain"],"reviewed":true,"at":"2026-12-20T10:31:02.123+00:00","by":"shashank"}

``comments`` joins them once the file has any, oldest first, each with its own author and
time: ``[{"text":"Harsh brake","by":"shashank","at":"2026-12-20T10:32:40.004+00:00"}]``.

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

**Versions.** Version 1 holds tags and reviewed; version 2 adds comments. A release that
reads only version 1 would drop a file's comments the next time it wrote that file's state,
and it opens a log whose header names a later version view-only. So a log says version 1
until its first comment, which a version 2 header goes in front of, in the same write:
folders without comments stay open to editing by every release.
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
#: The newest version this code reads and writes.
VERSION = 2
#: What a log says until its first comment.
UNCOMMENTED_VERSION = 1


@dataclass(frozen=True, slots=True)
class Comment:
    text: str
    #: The login name of whoever wrote it; "" when there was none.
    by: str = ""
    #: When, as an ISO 8601 time in UTC.
    at: str = ""


@dataclass(frozen=True, slots=True)
class Annotation:
    tags: frozenset[str] = frozenset()
    reviewed: bool = False
    #: Oldest first, and only ever added to.
    comments: tuple[Comment, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.tags and not self.reviewed and not self.comments


EMPTY = Annotation()


def new_comment(text: str) -> Comment:
    """``text`` as a comment by whoever is logged in, made now."""
    return Comment(text, _login_name(), _now())


@dataclass(frozen=True, slots=True)
class Folded:
    annotations: dict[str, Annotation] = field(default_factory=dict)
    #: Lines that did not parse and were skipped.
    skipped: int = 0
    #: A header says a newer Media Tagger wrote the log, in a format this one may misread.
    newer: bool = False
    #: The highest version the log's headers name; 0 for a log without any.
    version: int = 0


def fold(lines: Iterable[str]) -> Folded:
    state: dict[str, Annotation] = {}
    skipped = 0
    newer = False
    version = 0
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
            version = max(version, _version_of(record))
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
    return Folded(state, skipped, newer, version)


def read(path: Path) -> Folded:
    try:
        # errors="replace": a crash mid-way through a multi-byte character must cost that
        # one line, not make the whole log unreadable.
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return Folded()
    return fold(text.splitlines())


class TagLog:
    """Appends records to one log file, starting it with a header line on first write.

    ``version`` is the highest one the log's headers name so far (``Folded.version``). A
    record with comments needs version 2, so the first one goes behind a header saying so.
    """

    def __init__(self, path: Path, version: int = 0) -> None:
        self.path = path
        self._user = _login_name()
        self._version = version

    def append(self, changes: Mapping[str, Annotation]) -> None:
        if not changes:
            return
        lines: list[str] = []
        commented = any(annotation.comments for annotation in changes.values())
        needed = VERSION if commented else UNCOMMENTED_VERSION
        known = self._version if self.path.exists() else 0
        if known < needed:
            lines.append(_dump({"format": FORMAT, "version": needed}))
        at = _now()
        for path, annotation in changes.items():
            record: dict[str, Any] = {
                "path": path,
                "tags": sorted(annotation.tags),
                "reviewed": annotation.reviewed,
            }
            if annotation.comments:
                record["comments"] = [
                    {"text": c.text, "by": c.by, "at": c.at} for c in annotation.comments
                ]
            record |= {"at": at, "by": self._user}
            lines.append(_dump(record))
        append_lines(self.path, lines)
        # Only once written: after a failed write, the next one must say it again.
        self._version = max(known, needed)


def _newer(header: dict[str, Any]) -> bool:
    """Whether ``header`` starts a log of ours in a format newer than this code writes."""
    version = header.get("version")
    return header.get("format") == FORMAT and not (isinstance(version, int) and version <= VERSION)


def _version_of(header: dict[str, Any]) -> int:
    version = header.get("version")
    return version if header.get("format") == FORMAT and isinstance(version, int) else 0


def _parse(record: Any) -> tuple[str, Annotation] | None:
    if not isinstance(record, dict):
        return None
    path, tags = record.get("path"), record.get("tags", [])
    reviewed = record.get("reviewed", False)
    comments = _comments(record.get("comments", []))
    if not isinstance(path, str) or not path:
        return None
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        return None
    if not isinstance(reviewed, bool) or comments is None:
        return None
    return path, Annotation(frozenset(tags), reviewed, comments)


def _comments(entries: Any) -> tuple[Comment, ...] | None:
    if not isinstance(entries, list):
        return None
    comments = []
    for entry in entries:
        if not isinstance(entry, dict):
            return None
        text, by, at = entry.get("text"), entry.get("by", ""), entry.get("at", "")
        if not (isinstance(text, str) and text and isinstance(by, str) and isinstance(at, str)):
            return None
        comments.append(Comment(text, by, at))
    return tuple(comments)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _dump(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def _login_name() -> str:
    try:
        return getpass.getuser()
    except (OSError, KeyError):  # no login name and no LOGNAME/USER in the environment
        return ""
