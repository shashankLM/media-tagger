"""The tag set a folder without tag data starts from: the one edited most recently."""

from __future__ import annotations

import logging

from media_tagger.core import paths
from media_tagger.core.tagset import TagSet, TagSetError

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
    path = paths.config_dir() / DEFAULT_TAGSET_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tagset.save(path)
