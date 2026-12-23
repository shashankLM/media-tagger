"""A workspace: one opened folder's media, tag set and tag state.

**Nothing is written until something changes.** Opening a folder to look at it leaves no
trace; the data folder appears with the first tag or tag-set edit. That is what lets the
same app serve as a plain viewer.

**Where the data lives.** In ``<root>/.media-tagger/`` when the folder is writable, so tags
travel with the media. A read-only folder (a mounted archive, someone else's share) falls
back to ``<XDG data>/media-tagger/workspaces/<hash of root>/``, with a ``root.txt`` naming
the folder it belongs to. If both exist, the one beside the media wins.

**A folder inside a tagged folder** uses that folder's data, the nearest above it
(``tag_root``), so the tags made from there show and new ones join them. The workspace's
``root`` is then the tagged folder, which every key is relative to, and its ``folder`` the
one opened.

**Write, then remember.** Every edit is appended to the log before the in-memory state
changes, so a failed write (a full disk) leaves memory agreeing with what is on disk.

**Counts are kept, not recounted.** The window shows per-tag and progress counts after
every key press; recounting 100 000 files each time would make held keys stutter.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from media_tagger.core import paths
from media_tagger.core.media import MediaItem
from media_tagger.core.taglog import EMPTY, Annotation, TagLog, new_comment, read
from media_tagger.core.tagset import TagSet

DATA_DIR_NAME = ".media-tagger"
TAGSET_FILE = "tagset.json"
LOG_FILE = "tags.jsonl"
UNDO_LIMIT = 500


@dataclass(frozen=True, slots=True)
class Change:
    """One gesture: every file it touched, with its state before and after."""

    before: Mapping[str, Annotation]
    after: Mapping[str, Annotation]

    @property
    def paths(self) -> list[str]:
        return list(self.after)


def find_data_dir(root: Path) -> Path | None:
    for candidate in (root / DATA_DIR_NAME, _fallback_dir(root)):
        if candidate.is_dir():
            return candidate
    return None


def tag_root(folder: Path) -> Path:
    """The folder whose tag data ``folder`` uses: the nearest of it and the folders above it
    that has some, else ``folder`` itself, where its first edit puts the data."""
    folder = folder.resolve()
    for candidate in (folder, *folder.parents):
        if find_data_dir(candidate) is not None:
            return candidate
    return folder


def create_data_dir(root: Path) -> Path:
    local = root / DATA_DIR_NAME
    try:
        local.mkdir(exist_ok=True)
    except OSError:
        fallback = _fallback_dir(root)
        fallback.mkdir(parents=True, exist_ok=True)
        (fallback / "root.txt").write_text(f"{root}\n", encoding="utf-8")
        return fallback
    return local


def fallback_root() -> Path:
    """Where tags go for folders that can't be written to, in a folder each."""
    return paths.data_dir() / "workspaces"


def _fallback_dir(root: Path) -> Path:
    return fallback_root() / paths.folder_key(root)


class ReadOnlyError(RuntimeError):
    """A write to a workspace opened read-only."""


class Workspace:
    def __init__(
        self,
        root: Path,
        items: Sequence[MediaItem],
        tagset: TagSet,
        annotations: dict[str, Annotation],
        data_dir: Path | None,
        skipped_lines: int = 0,
        *,
        read_only: bool = False,
        folder: Path | None = None,
        newer: bool = False,
        log_version: int = 0,
    ) -> None:
        self.root = root
        #: The folder opened: ``root``, or a folder inside it that uses its tags.
        self.folder = root if folder is None else folder
        #: A newer Media Tagger wrote the tag log, in a format this one may misread.
        self.newer = newer
        #: Refuse every write: another window is editing these tags from its own copy, or a
        #: newer Media Tagger wrote them.
        self.read_only = read_only or newer
        self.items: tuple[MediaItem, ...] = tuple(items)
        self.tagset = tagset
        self.skipped_lines = skipped_lines
        self._annotations = annotations
        self._by_rel = {item.rel: item for item in self.items}
        self._tag_counts: Counter[str] = Counter()
        self._tagged = self._reviewed = self._commented = 0
        for item in self.items:
            self._count(self.annotation(item.rel), 1)
        self._data_dir = data_dir
        self._log = TagLog(data_dir / LOG_FILE, log_version) if data_dir is not None else None
        self._undo: list[Change] = []
        self._redo: list[Change] = []

    @classmethod
    def open(
        cls,
        folder: Path,
        items: Sequence[MediaItem],
        default_tagset: TagSet | None = None,
        *,
        root: Path | None = None,
        read_only: bool = False,
    ) -> Workspace:
        """Load the tag data of ``root`` if it has any; otherwise start from ``default_tagset``.

        ``items`` are the files found in ``folder``, keyed relative to it. ``root`` is
        ``folder`` itself or the folder above it whose tags it uses (``tag_root``); the
        items are then keyed relative to ``root``, as its tags are.

        Raises ``TagSetError`` when the tag set file exists but is unreadable:
        guessing would mean silently tagging against the wrong set. A ``read_only``
        workspace raises ``ReadOnlyError`` on any write, and so does one whose log a newer
        Media Tagger wrote.
        """
        folder = folder.resolve()
        root = folder if root is None else root.resolve()
        inside = folder.relative_to(root).as_posix()
        if inside != ".":
            items = [replace(item, rel=f"{inside}/{item.rel}") for item in items]
        data_dir = find_data_dir(root)
        tagset = default_tagset.copy() if default_tagset is not None else TagSet()
        if data_dir is None:
            return cls(root, items, tagset, {}, None, read_only=read_only, folder=folder)
        if (data_dir / TAGSET_FILE).exists():
            tagset = TagSet.load(data_dir / TAGSET_FILE)
        folded = read(data_dir / LOG_FILE)
        return cls(
            root,
            items,
            tagset,
            folded.annotations,
            data_dir,
            folded.skipped,
            read_only=read_only,
            folder=folder,
            newer=folded.newer,
            log_version=folded.version,
        )

    @property
    def data_dir(self) -> Path | None:
        """Where the tag data is kept, or None while nothing has been written."""
        return self._data_dir

    @property
    def uses_fallback(self) -> bool:
        return self._data_dir is not None and self._data_dir != self.root / DATA_DIR_NAME

    def item(self, rel: str) -> MediaItem | None:
        return self._by_rel.get(rel)

    def item_at(self, path: Path) -> MediaItem | None:
        """The file at ``path``, a path as the scan gives it, if it is one of these."""
        if not path.is_relative_to(self.root):
            return None
        return self._by_rel.get(path.relative_to(self.root).as_posix())

    def annotation(self, rel: str) -> Annotation:
        return self._annotations.get(rel, EMPTY)

    def counts(self) -> tuple[int, int, int]:
        """(tagged, reviewed, commented) among the files in this workspace."""
        return self._tagged, self._reviewed, self._commented

    def tag_counts(self) -> Counter[str]:
        """Files per tag among the files in this workspace; tags on no file are left out."""
        return +self._tag_counts

    def toggle_tag(self, rels: Sequence[str], tag_id: str) -> Change | None:
        """Add ``tag_id`` to every file in ``rels``, or remove it if they all have it already."""
        current = {rel: self.annotation(rel) for rel in rels}
        add = not all(tag_id in a.tags for a in current.values())
        return self._apply(
            {
                rel: replace(a, tags=a.tags | {tag_id} if add else a.tags - {tag_id})
                for rel, a in current.items()
            }
        )

    def set_tags(self, rels: Iterable[str], tags: frozenset[str]) -> Change | None:
        return self._apply({rel: replace(self.annotation(rel), tags=tags) for rel in rels})

    def clear_tags(self, rels: Iterable[str]) -> Change | None:
        return self.set_tags(rels, frozenset())

    def set_reviewed(self, rels: Iterable[str], reviewed: bool) -> Change | None:
        return self._apply({rel: replace(self.annotation(rel), reviewed=reviewed) for rel in rels})

    def add_comment(self, rels: Iterable[str], text: str) -> Change | None:
        """Add ``text`` after the comments of every file in ``rels``, as one change.

        Comments are only ever added: nothing edits or removes one but undoing its change.
        """
        text = text.strip()
        if not text:
            return None
        comment = new_comment(text)
        current = {rel: self.annotation(rel) for rel in rels}
        return self._apply(
            {rel: replace(a, comments=(*a.comments, comment)) for rel, a in current.items()}
        )

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> Change | None:
        self._check_writable()
        if not self._undo:
            return None
        change = self._undo[-1]
        self._apply(dict(change.before), record=False)
        self._undo.pop()
        self._redo.append(change)
        return change

    def redo(self) -> Change | None:
        self._check_writable()
        if not self._redo:
            return None
        change = self._redo[-1]
        self._apply(dict(change.after), record=False)
        self._redo.pop()
        self._undo.append(change)
        return change

    def update_tagset(self, tagset: TagSet) -> Change | None:
        """Save ``tagset`` as this workspace's set.

        A tag the new set no longer has is removed from every file, so the data never
        refers to tags nobody can see, and so re-creating a tag with the same name starts
        it empty. That also clears undo history, which could otherwise bring the deleted
        tag back onto files.
        """
        self._check_writable()
        removed = set(self.tagset.ids()) - set(tagset.ids())
        saved = tagset.copy()
        saved.save(self._ensure_data_dir() / TAGSET_FILE)
        self.tagset = saved
        if not removed:
            return None
        stripped = {
            rel: replace(a, tags=a.tags - removed)
            for rel, a in self._annotations.items()
            if a.tags & removed
        }
        change = self._apply(stripped, record=False)
        self._undo.clear()
        self._redo.clear()
        return change

    def _apply(self, after: Mapping[str, Annotation], *, record: bool = True) -> Change | None:
        self._check_writable()
        before = {rel: self.annotation(rel) for rel in after}
        changed = {rel: a for rel, a in after.items() if a != before[rel]}
        if not changed:
            return None
        self._ensure_data_dir()
        assert self._log is not None
        self._log.append(changed)
        for rel, annotation in changed.items():
            if rel in self._by_rel:
                self._count(before[rel], -1)
                self._count(annotation, 1)
            if annotation.is_empty:
                self._annotations.pop(rel, None)
            else:
                self._annotations[rel] = annotation
        change = Change({rel: before[rel] for rel in changed}, changed)
        if record:
            self._undo.append(change)
            del self._undo[:-UNDO_LIMIT]
            self._redo.clear()
        return change

    def _check_writable(self) -> None:
        if self.read_only:
            raise ReadOnlyError(f"{self.root} is open read-only")

    def _count(self, annotation: Annotation, sign: int) -> None:
        self._tag_counts.update(dict.fromkeys(annotation.tags, sign))
        self._tagged += sign * bool(annotation.tags)
        self._reviewed += sign * annotation.reviewed
        self._commented += sign * bool(annotation.comments)

    def _ensure_data_dir(self) -> Path:
        if self._data_dir is None:
            data_dir = create_data_dir(self.root)
            if not (data_dir / TAGSET_FILE).exists():
                self.tagset.save(data_dir / TAGSET_FILE)
            self._log = TagLog(data_dir / LOG_FILE)
            self._data_dir = data_dir
        return self._data_dir
