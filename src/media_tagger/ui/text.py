"""Wording shared by the widgets."""

from __future__ import annotations

from datetime import datetime


def plural(count: int, noun: str) -> str:
    """``count`` and ``noun``, made plural unless ``count`` is one: "1 file", "3 files"."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def byline(by: str, at: str) -> str:
    """Who and when, as under a comment: "alex · 23 Dec 14:05" in local time, with the year
    when it isn't this one. A time that doesn't parse shows as it is written."""
    return " · ".join(part for part in (by, _local_time(at)) if part)


def _local_time(at: str) -> str:
    try:
        when = datetime.fromisoformat(at).astimezone()
    except ValueError:
        return at
    year = "" if when.year == datetime.now().astimezone().year else f" {when.year}"
    return f"{when.day} {when:%b}{year} {when:%H:%M}"


def human_size(size: int) -> str:
    """A byte count as people read it: "512 bytes", "2.0 KB", "5.0 GB"."""
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024:
            return f"{size} bytes" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"
