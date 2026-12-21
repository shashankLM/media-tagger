from __future__ import annotations

import json
from pathlib import Path

import pytest

from media_tagger.core.tagset import PALETTE, VERSION, TagSet, TagSetError, hotkey_for


def test_new_tags_get_slug_ids_and_palette_colours() -> None:
    tagset = TagSet()
    night = tagset.add("Night")
    rain = tagset.add("Heavy rain!")
    assert (night.id, rain.id) == ("night", "heavy-rain")
    assert (night.color, rain.color) == (PALETTE[0], PALETTE[1])


def test_hotkeys_follow_position() -> None:
    keys = [hotkey_for(i) for i in (0, 8, 9, 10, 19, 20, -1)]
    assert keys == ["1", "9", "0", "Alt+1", "Alt+0", None, None]


def test_ids_stay_unique_when_names_slug_alike() -> None:
    tagset = TagSet()
    assert tagset.add("A/B").id == "a-b"
    assert tagset.add("a b").id == "a-b-2"


def test_names_must_be_present_and_unique_ignoring_case() -> None:
    tagset = TagSet()
    tagset.add("Night")
    with pytest.raises(TagSetError):
        tagset.add("   ")
    with pytest.raises(TagSetError):
        tagset.add("NIGHT")


def test_renaming_keeps_the_id() -> None:
    tagset = TagSet()
    tag = tagset.add("night")
    renamed = tagset.update(tag.id, name="Night", color="#ABCDEF")
    assert (renamed.id, renamed.name, renamed.color) == ("night", "Night", "#abcdef")


def test_move_reorders_tags() -> None:
    tagset = TagSet()
    tagset.add("A")
    b = tagset.add("B")
    tagset.move(b.id, 0)
    assert tagset.ids() == ["b", "a"]


def test_next_colour_reuses_a_freed_palette_slot() -> None:
    tagset = TagSet()
    first = tagset.add("A")
    tagset.add("B")
    tagset.remove(first.id)
    assert tagset.next_color() == PALETTE[0]


def test_an_invalid_colour_is_refused() -> None:
    with pytest.raises(TagSetError):
        TagSet().add("A", color="red")


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    tagset = TagSet("Driving")
    tagset.add("Night", description="  dark scenes ")
    tagset.add("Rain", color="#ABCDEF")
    path = tmp_path / "tagset.json"
    tagset.save(path)
    assert TagSet.load(path) == tagset


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        '{"tags": "nope"}',
        '{"format": "something-else", "tags": []}',
        '{"tags": [{"id": "a", "name": "A", "color": "#zzzzzz"}]}',
        '{"tags": [{"id": "a", "name": "A", "color": "#000000"},'
        ' {"id": "a", "name": "B", "color": "#000000"}]}',
        '{"tags": [{"id": "", "name": "A", "color": "#000000"}]}',
        '{"tags": [7]}',
    ],
)
def test_a_broken_file_raises_tagset_error(tmp_path: Path, payload: str) -> None:
    path = tmp_path / "tagset.json"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(TagSetError):
        TagSet.load(path)


def test_a_tag_set_a_newer_format_wrote_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "tagset.json"
    data = {**TagSet("Driving").to_json(), "version": VERSION + 1}
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(TagSetError, match="A newer Media Tagger made this tag set"):
        TagSet.load(path)


def test_an_empty_tag_set_is_still_truthy() -> None:
    assert TagSet()
