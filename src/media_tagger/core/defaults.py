"""The tag set a folder without tag data starts from: the one edited most recently."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from media_tagger.core import paths
from media_tagger.core.tagset import TagSet, TagSetError, written_by_newer

log = logging.getLogger(__name__)

DEFAULT_TAGSET_FILE = "default-tagset.json"


def load_default_tagset() -> TagSet:
    path = paths.config_dir() / DEFAULT_TAGSET_FILE
    if not path.is_file():
        return TagSet()
    try:
        return TagSet.load(path)
    except (TagSetError, OSError) as error:
        log.warning("ignoring the default tag set: %s", error)
        return TagSet()


def save_default_tagset(tagset: TagSet) -> None:
    """Keep ``tagset`` for new folders, unless a newer Media Tagger wrote the one kept: the
    user install can go back to an older release, which mustn't lose it."""
    path = paths.config_dir() / DEFAULT_TAGSET_FILE
    if _newer(path):
        log.warning("keeping the default tag set a newer Media Tagger wrote")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tagset.save(path)


def _newer(path: Path) -> bool:
    try:
        return written_by_newer(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return False
