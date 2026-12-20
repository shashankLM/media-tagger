"""Wording shared by the widgets."""

from __future__ import annotations


def plural(count: int, noun: str) -> str:
    """``count`` and ``noun``, made plural unless ``count`` is one: "1 file", "3 files"."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def human_size(size: int) -> str:
    """A byte count as people read it: "512 bytes", "2.0 KB", "5.0 GB"."""
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024:
            return f"{size} bytes" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"
