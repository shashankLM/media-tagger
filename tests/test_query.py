from __future__ import annotations

from pathlib import Path

import pytest

from media_tagger.core.media import MediaItem, MediaKind
from media_tagger.core.query import Query, parse
from media_tagger.core.taglog import Annotation, Comment
from media_tagger.core.tagset import TagSet


@pytest.fixture
def tagset() -> TagSet:
    tagset = TagSet()
    tagset.add("Night")
    tagset.add("Heavy rain")
    return tagset


def _item(rel: str, kind: MediaKind = MediaKind.IMAGE) -> MediaItem:
    return MediaItem(rel, Path("/media") / rel, kind, 1, 0.0)


def _matches(
    text: str, tagset: TagSet, item: MediaItem, *tags: str, reviewed: bool = False
) -> bool:
    return parse(text, tagset).matches(item, Annotation(frozenset(tags), reviewed))


def test_an_empty_query_matches_everything(tagset: TagSet) -> None:
    assert parse("   ", tagset) == Query()
    assert _matches("", tagset, _item("a.jpg"))


def test_words_match_the_path_ignoring_case(tagset: TagSet) -> None:
    item = _item("Trips/Rainy_Day.JPG")
    assert _matches("rainy trips", tagset, item)
    assert not _matches("rainy -trips", tagset, item)
    assert not _matches("sunny", tagset, item)


def test_tags_match_by_name_or_id(tagset: TagSet) -> None:
    item = _item("a.jpg")
    assert _matches("#Night", tagset, item, "night")
    assert _matches("#heavy-rain", tagset, item, "heavy-rain")
    assert not _matches("-#night", tagset, item, "night")
    assert _matches("-#night", tagset, item, "heavy-rain")


def test_an_unknown_tag_matches_nothing(tagset: TagSet) -> None:
    assert not _matches("#nope", tagset, _item("a.jpg"), "night")


@pytest.mark.parametrize(
    ("text", "tags", "reviewed", "kind", "expected"),
    [
        ("is:untagged", (), False, MediaKind.IMAGE, True),
        ("is:tagged", (), False, MediaKind.IMAGE, False),
        ("is:reviewed", ("night",), True, MediaKind.IMAGE, True),
        ("-is:reviewed", ("night",), True, MediaKind.IMAGE, False),
        ("is:video", (), False, MediaKind.VIDEO, True),
        ("is:image is:unreviewed", (), False, MediaKind.VIDEO, False),
    ],
)
def test_flags(
    tagset: TagSet,
    text: str,
    tags: tuple[str, ...],
    reviewed: bool,
    kind: MediaKind,
    expected: bool,
) -> None:
    assert _matches(text, tagset, _item("a", kind), *tags, reviewed=reviewed) is expected


def _commented(*texts: str) -> Annotation:
    return Annotation(comments=tuple(Comment(text) for text in texts))


def test_comment_words_match_any_comment_ignoring_case(tagset: TagSet) -> None:
    item = _item("brake/a.mp4", MediaKind.VIDEO)
    annotation = _commented("Harsh BRAKE at the junction", "Phone in hand")
    assert parse("comment:brake comment:Phone", tagset).matches(item, annotation)
    assert not parse("comment:brake comment:rain", tagset).matches(item, annotation)
    assert not parse("-comment:phone", tagset).matches(item, annotation)
    assert parse("-comment:rain", tagset).matches(item, annotation)
    assert not parse("comment:brake", tagset).matches(item, Annotation())
    assert parse("brake", tagset).matches(item, Annotation())


def test_commented_flags(tagset: TagSet) -> None:
    item = _item("a.jpg")
    assert parse("is:commented", tagset).matches(item, _commented("Harsh brake"))
    assert not parse("is:commented", tagset).matches(item, Annotation())
    assert parse("is:uncommented", tagset).matches(item, Annotation())
    assert not parse("-is:commented", tagset).matches(item, _commented("Harsh brake"))


def test_an_empty_comment_term_is_just_a_word(tagset: TagSet) -> None:
    assert parse("comment:", tagset).words == ("comment:",)


def test_an_unknown_flag_is_just_a_word(tagset: TagSet) -> None:
    assert parse("is:blurry", tagset).words == ("is:blurry",)


def test_with_flag_adds_the_quick_filter(tagset: TagSet) -> None:
    query = parse("#night", tagset).with_flag("reviewed")
    assert not query.matches(_item("a.jpg"), Annotation(frozenset({"night"})))
    assert query.with_flag(None) is query
