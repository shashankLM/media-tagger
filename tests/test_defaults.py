"""The tag set a new folder starts from: saved on each edit; a damaged file starts empty."""

from __future__ import annotations

import logging

import pytest

from media_tagger.core import paths
from media_tagger.core.defaults import (
    DEFAULT_TAGSET_FILE,
    load_default_tagset,
    save_default_tagset,
)
from media_tagger.core.tagset import TagSet


def test_without_a_file_the_set_is_empty() -> None:
    assert load_default_tagset() == TagSet()


def test_a_saved_set_comes_back() -> None:
    tagset = TagSet("Weather")
    tagset.add("Rain")
    tagset.add("Fog", color="#808080", description="Low visibility")
    save_default_tagset(tagset)
    assert load_default_tagset() == tagset


@pytest.mark.parametrize("content", [b"{ not json", b'{"name": "Caf\xe9", "tags": []}'])
def test_a_damaged_file_starts_empty_and_says_why(
    caplog: pytest.LogCaptureFixture, content: bytes
) -> None:
    path = paths.config_dir() / DEFAULT_TAGSET_FILE
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    with caplog.at_level(logging.WARNING):
        assert load_default_tagset() == TagSet()
    assert "ignoring the default tag set" in caplog.text
