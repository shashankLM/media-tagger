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
from media_tagger.core.tagset import FORMAT, VERSION, TagSet


def test_without_a_file_the_set_is_empty() -> None:
    assert load_default_tagset() == TagSet()


def test_a_saved_set_comes_back() -> None:
    tagset = TagSet("Weather")
    tagset.add("Rain")
    tagset.add("Fog", color="#808080", description="Low visibility")
    save_default_tagset(tagset)
    assert load_default_tagset() == tagset


def test_a_set_a_newer_version_saved_is_kept(caplog: pytest.LogCaptureFixture) -> None:
    path = paths.config_dir() / DEFAULT_TAGSET_FILE
    path.parent.mkdir(parents=True)
    newer = f'{{"format": "{FORMAT}", "version": {VERSION + 1}, "tags": [], "groups": []}}\n'
    path.write_text(newer, encoding="utf-8")
    assert load_default_tagset() == TagSet()
    tagset = TagSet("Weather")
    tagset.add("Rain")
    with caplog.at_level(logging.WARNING):
        save_default_tagset(tagset)
    assert path.read_text(encoding="utf-8") == newer
    assert "keeping the default tag set a newer Media Tagger wrote" in caplog.text


@pytest.mark.parametrize(
    "content", [b"{ not json", b'{"format": "media-tagger/tags", "version": 9, "tags": []}']
)
def test_a_damaged_file_gives_way_to_the_next_set_saved(content: bytes) -> None:
    path = paths.config_dir() / DEFAULT_TAGSET_FILE
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    tagset = TagSet("Weather")
    tagset.add("Rain")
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
