"""The library filter language.

=====================  ============================================================
``rain``               the file's path contains "rain" (case is ignored)
``-rain``              it does not
``#night``             the file has the tag named, or with the id, "night"
``-#night``            it does not
``comment:brake``      one of the file's comments contains "brake" (case is ignored)
``-comment:brake``     none does
``is:tagged``          also ``untagged``, ``reviewed``, ``unreviewed``,
                       ``commented``, ``uncommented``, ``image``, ``video``
``-is:reviewed``       the flag does not hold
=====================  ============================================================

Every term has to hold. A ``#name`` no tag answers to matches no file, which shows the
mistake at once instead of silently matching everything.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from media_tagger.core.media import MediaItem, MediaKind
from media_tagger.core.taglog import Annotation
from media_tagger.core.tagset import TagSet

FLAGS = frozenset(
    {"tagged", "untagged", "reviewed", "unreviewed", "commented", "uncommented", "image", "video"}
)
_COMMENT = "comment:"


@dataclass(frozen=True, slots=True)
class Query:
    words: tuple[str, ...] = ()
    excluded_words: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    excluded_tags: tuple[str, ...] = ()
    flags: frozenset[str] = frozenset()
    excluded_flags: frozenset[str] = frozenset()
    comment_words: tuple[str, ...] = ()
    excluded_comment_words: tuple[str, ...] = ()

    def with_flag(self, flag: str | None) -> Query:
        return self if flag is None else replace(self, flags=self.flags | {flag})

    def matches(self, item: MediaItem, annotation: Annotation) -> bool:
        path = item.rel.casefold()
        if not all(word in path for word in self.words):
            return False
        if any(word in path for word in self.excluded_words):
            return False
        if not all(tag in annotation.tags for tag in self.tags):
            return False
        if any(tag in annotation.tags for tag in self.excluded_tags):
            return False
        if self.comment_words or self.excluded_comment_words:
            said = [comment.text.casefold() for comment in annotation.comments]
            if not all(any(word in text for text in said) for word in self.comment_words):
                return False
            if any(word in text for text in said for word in self.excluded_comment_words):
                return False
        held = _flags_of(item, annotation)
        return self.flags <= held and not (self.excluded_flags & held)


def parse(text: str, tagset: TagSet) -> Query:
    words: list[str] = []
    excluded_words: list[str] = []
    tags: list[str] = []
    excluded_tags: list[str] = []
    flags: set[str] = set()
    excluded_flags: set[str] = set()
    comment_words: list[str] = []
    excluded_comment_words: list[str] = []
    for token in text.split():
        negated = token.startswith("-") and len(token) > 1
        body = token[1:] if negated else token
        lowered = body.casefold()
        if lowered.startswith("#") and len(lowered) > 1:
            (excluded_tags if negated else tags).append(_tag_id(lowered[1:], tagset))
        elif lowered.startswith("is:") and lowered[3:] in FLAGS:
            (excluded_flags if negated else flags).add(lowered[3:])
        elif lowered.startswith(_COMMENT) and len(lowered) > len(_COMMENT):
            word = lowered[len(_COMMENT) :]
            (excluded_comment_words if negated else comment_words).append(word)
        else:
            (excluded_words if negated else words).append(lowered)
    return Query(
        tuple(words),
        tuple(excluded_words),
        tuple(tags),
        tuple(excluded_tags),
        frozenset(flags),
        frozenset(excluded_flags),
        tuple(comment_words),
        tuple(excluded_comment_words),
    )


def _tag_id(name: str, tagset: TagSet) -> str:
    for tag in tagset:
        if name in (tag.id, tag.name.casefold()):
            return tag.id
    return name


def _flags_of(item: MediaItem, annotation: Annotation) -> set[str]:
    return {
        "tagged" if annotation.tags else "untagged",
        "reviewed" if annotation.reviewed else "unreviewed",
        "commented" if annotation.comments else "uncommented",
        "video" if item.kind is MediaKind.VIDEO else "image",
    }
