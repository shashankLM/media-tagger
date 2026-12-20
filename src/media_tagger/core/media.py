"""Media discovery: which files count, what they are called, and in what order they appear."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath


class MediaKind(Enum):
    IMAGE = "image"
    VIDEO = "video"


IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff"})
VIDEO_EXTENSIONS = frozenset(
    {
        ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mpg", ".mpeg",
        ".ts", ".mts", ".m2ts", ".wmv", ".flv", ".3gp",
    }
)  # fmt: skip


def kind_of(path: Path | str) -> MediaKind | None:
    suffix = Path(path).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return MediaKind.IMAGE
    if suffix in VIDEO_EXTENSIONS:
        return MediaKind.VIDEO
    return None


@dataclass(frozen=True, slots=True)
class MediaItem:
    """One media file.

    ``rel``, the POSIX path relative to the workspace root, is the identity every tag record
    is keyed by, so the data survives the whole folder moving.
    """

    rel: str
    path: Path
    kind: MediaKind
    size: int
    mtime: float

    @property
    def name(self) -> str:
        return PurePosixPath(self.rel).name

    @property
    def folder(self) -> str:
        parent = str(PurePosixPath(self.rel).parent)
        return "" if parent == "." else parent


_DIGITS = re.compile(r"(\d+)")


def natural_key(text: str) -> tuple[tuple[str | int, ...], str]:
    """Sort key that puts ``clip2`` before ``clip10``, ignoring case.

    Splitting on a captured digit group always yields text, digits, text, …, so two keys
    compare str with str and int with int at every position.
    """
    folded = text.casefold()
    parts = tuple(int(p) if i % 2 else p for i, p in enumerate(_DIGITS.split(folded)))
    return parts, folded


Cancelled = Callable[[], bool]


def scan(
    root: Path, *, recursive: bool = True, cancelled: Cancelled | None = None
) -> list[MediaItem]:
    """Every media file under ``root``, naturally sorted by relative path.

    Hidden files and folders are skipped, which also keeps the app's own ``.media-tagger``
    folder out. Symlinked folders are not followed, so a link back up the tree cannot loop;
    symlinked files are listed like any other.
    """
    root = root.resolve()
    return _items(root, _walk(root, recursive, cancelled))


def collect(
    paths: Sequence[Path], *, recursive: bool = True, cancelled: Cancelled | None = None
) -> tuple[Path, list[MediaItem]]:
    """Root and items for a mix of files and folders, as from a command line or a drop.

    The root is the inputs' nearest common folder, so relative paths stay short and the tag
    data lands beside the media.
    """
    if not paths:
        raise ValueError("nothing to open")
    resolved = [path.resolve() for path in paths]
    root = Path(os.path.commonpath([p if p.is_dir() else p.parent for p in resolved]))

    def files() -> Iterator[Path]:
        for path in resolved:
            if path.is_dir():
                yield from _walk(path, recursive, cancelled)
            elif kind_of(path) is not None:
                yield path

    return root, _items(root, files())


def _walk(folder: Path, recursive: bool, cancelled: Cancelled | None) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(folder):
        if cancelled is not None and cancelled():
            return
        dirnames[:] = [d for d in dirnames if not d.startswith(".")] if recursive else []
        base = Path(dirpath)
        for name in filenames:
            if not name.startswith(".") and kind_of(name) is not None:
                yield base / name


def _items(root: Path, files: Iterable[Path]) -> list[MediaItem]:
    items: dict[str, MediaItem] = {}
    for path in files:
        try:
            stat = path.stat()
        except OSError:  # vanished, or a dangling symlink
            continue
        rel = path.relative_to(root).as_posix()
        kind = kind_of(path)
        if kind is not None and rel not in items:
            items[rel] = MediaItem(rel, path, kind, stat.st_size, stat.st_mtime)
    return sorted(items.values(), key=lambda item: natural_key(item.rel))
