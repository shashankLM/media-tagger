"""Wording shared by the widgets."""

from __future__ import annotations


def plural(count: int, noun: str) -> str:
    """``count`` and ``noun``, made plural unless ``count`` is one: "1 file", "3 files"."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"
