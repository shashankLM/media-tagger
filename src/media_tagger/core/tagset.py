"""Tag sets: the named, coloured tags a workspace can apply.

Tags are referenced everywhere by ``id``, a slug fixed when the tag is created, so renaming
one never rewrites history. A hotkey is not stored: it follows the tag's position (the first
ten get 1–9 and 0, the next ten Alt+1–Alt+0), and reordering is how keys are reassigned.

``TagSet`` deliberately has no ``__len__``: an empty set must not be falsy, or
``tagset or default`` quietly swaps a real, empty set for another one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from media_tagger.core.atomic import write_text_atomic

FORMAT = "media-tagger/tagset"
VERSION = 1

#: Mid-tone colours that read on dark and light themes alike, in the order new tags get them.
PALETTE = (
    "#4c9aff", "#36b37e", "#ff8b3d", "#a77bf3", "#ef5f6b", "#2bb7c4",
    "#e6b422", "#e86fb0", "#8f9bb3", "#8fbf3f", "#f2994a", "#5b6ee1",
)  # fmt: skip

HOTKEY_DIGITS = "1234567890"
MAX_HOTKEYS = 2 * len(HOTKEY_DIGITS)
DEFAULT_SET_NAME = "Tags"

_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_NOT_SLUG = re.compile(r"[^a-z0-9]+")


class TagSetError(ValueError):
    """A tag set file, or an edit, that would leave the set invalid."""


def written_by_newer(data: Any) -> bool:
    """Whether ``data`` is a tag set in a newer version of the format, which only a newer
    Media Tagger reads."""
    if not isinstance(data, dict) or data.get("format", FORMAT) != FORMAT:
        return False
    version = data.get("version", VERSION)
    return not (isinstance(version, int) and version <= VERSION)


@dataclass(frozen=True, slots=True)
class Tag:
    id: str
    name: str
    color: str
    description: str = ""


def hotkey_for(index: int) -> str | None:
    """Key for the tag at ``index`` in QKeySequence notation, or None past the twentieth."""
    if 0 <= index < len(HOTKEY_DIGITS):
        return HOTKEY_DIGITS[index]
    if len(HOTKEY_DIGITS) <= index < MAX_HOTKEYS:
        return f"Alt+{HOTKEY_DIGITS[index - len(HOTKEY_DIGITS)]}"
    return None


def slugify(name: str) -> str:
    return _NOT_SLUG.sub("-", name.casefold()).strip("-") or "tag"


def _checked_color(color: str) -> str:
    if not _COLOR.fullmatch(color):
        raise TagSetError(f"“{color}” isn't a colour like #4c9aff.")
    return color.lower()


@dataclass(slots=True)
class TagSet:
    name: str = DEFAULT_SET_NAME
    tags: list[Tag] = field(default_factory=list)

    def __iter__(self) -> Iterator[Tag]:
        return iter(self.tags)

    def get(self, tag_id: str) -> Tag | None:
        return next((tag for tag in self.tags if tag.id == tag_id), None)

    def index_of(self, tag_id: str) -> int:
        return next((i for i, tag in enumerate(self.tags) if tag.id == tag_id), -1)

    def ids(self) -> list[str]:
        return [tag.id for tag in self.tags]

    def copy(self) -> TagSet:
        return TagSet(self.name, list(self.tags))

    def add(self, name: str, color: str | None = None, description: str = "") -> Tag:
        name = self._checked_name(name)
        tag = Tag(
            id=self._unique_id(slugify(name)),
            name=name,
            color=_checked_color(color) if color else self.next_color(),
            description=description.strip(),
        )
        self.tags.append(tag)
        return tag

    def update(
        self,
        tag_id: str,
        *,
        name: str | None = None,
        color: str | None = None,
        description: str | None = None,
    ) -> Tag:
        index = self._require(tag_id)
        tag = self.tags[index]
        if name is not None:
            tag = replace(tag, name=self._checked_name(name, ignore=tag_id))
        if color is not None:
            tag = replace(tag, color=_checked_color(color))
        if description is not None:
            tag = replace(tag, description=description.strip())
        self.tags[index] = tag
        return tag

    def remove(self, tag_id: str) -> None:
        del self.tags[self._require(tag_id)]

    def move(self, tag_id: str, index: int) -> None:
        tag = self.tags.pop(self._require(tag_id))
        self.tags.insert(max(0, min(index, len(self.tags))), tag)

    def next_color(self) -> str:
        used = {tag.color for tag in self.tags}
        free = [color for color in PALETTE if color not in used]
        return free[0] if free else PALETTE[len(self.tags) % len(PALETTE)]

    def to_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": VERSION,
            "name": self.name,
            "tags": [
                {"id": t.id, "name": t.name, "color": t.color, "description": t.description}
                for t in self.tags
            ],
        }

    @classmethod
    def from_json(cls, data: Any) -> TagSet:
        if not isinstance(data, dict) or not isinstance(data.get("tags"), list):
            raise TagSetError("This isn't a tag set: it has no list of tags.")
        if data.get("format", FORMAT) != FORMAT:
            raise TagSetError(f"This is a “{data['format']}” file, not a tag set.")
        if written_by_newer(data):
            raise TagSetError(
                "A newer Media Tagger made this tag set: update Media Tagger to use it."
            )
        tags: list[Tag] = []
        seen: set[str] = set()
        for entry in data["tags"]:
            if not isinstance(entry, dict):
                raise TagSetError("Every tag must be an object with an id, name and colour.")
            tag_id, name = entry.get("id"), entry.get("name")
            color, description = entry.get("color"), entry.get("description", "")
            if not (isinstance(tag_id, str) and tag_id and isinstance(name, str) and name.strip()):
                raise TagSetError("Every tag needs a non-empty id and name.")
            if tag_id in seen:
                raise TagSetError(f"Two tags share the id “{tag_id}”.")
            if not isinstance(color, str) or not isinstance(description, str):
                raise TagSetError(f"Tag “{name}” has a colour or description that isn't text.")
            seen.add(tag_id)
            tags.append(Tag(tag_id, name.strip(), _checked_color(color), description.strip()))
        name = data.get("name", "Tags")
        return cls(name if isinstance(name, str) and name.strip() else "Tags", tags)

    def save(self, path: Path) -> None:
        write_text_atomic(path, json.dumps(self.to_json(), indent=2, ensure_ascii=False) + "\n")

    @classmethod
    def load(cls, path: Path) -> TagSet:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise TagSetError(f"{path} isn't valid JSON: {error}") from error
        return cls.from_json(data)

    def _require(self, tag_id: str) -> int:
        index = self.index_of(tag_id)
        if index < 0:
            raise TagSetError(f"There's no tag with the id “{tag_id}”.")
        return index

    def _checked_name(self, name: str, ignore: str | None = None) -> str:
        name = name.strip()
        if not name:
            raise TagSetError("A tag needs a name.")
        for tag in self.tags:
            if tag.id != ignore and tag.name.casefold() == name.casefold():
                raise TagSetError(f"There's already a tag called “{tag.name}”.")
        return name

    def _unique_id(self, base: str) -> str:
        taken = set(self.ids())
        candidate, n = base, 2
        while candidate in taken:
            candidate, n = f"{base}-{n}", n + 1
        return candidate
