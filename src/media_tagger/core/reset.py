"""What a reset removes, so that Media Tagger starts again as if just installed.

Two parts: the settings, in the config folder, which also holds the default tag set; and
the cache. The cache's runtime folder stays: without ``$XDG_RUNTIME_DIR`` the folder locks
of other open windows live there.

Tags are never part of it. They sit next to the media, or under ``workspace.fallback_root()``
for folders that can't be written to. Nor is the user install, which also lives in the data
folder.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from media_tagger.core import paths


@dataclass(frozen=True)
class Part:
    paths: tuple[Path, ...]

    def size(self) -> int:
        """The bytes the part's files take, leaving out any that vanish meanwhile."""
        total = 0
        for path in self.paths:
            if _is_tree(path):
                for folder, _, names in os.walk(path):
                    total += sum(_size(Path(folder, name)) for name in names)
            else:
                total += _size(path)
        return total

    def remove(self) -> None:
        for path in self.paths:
            if _is_tree(path):
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)


def settings() -> Part:
    return Part((paths.config_dir(),))


def cache() -> Part:
    root = paths.cache_dir()
    if not root.is_dir():
        return Part(())
    locks = paths.runtime_dir()
    return Part(tuple(sorted(child for child in root.iterdir() if child != locks)))


def _is_tree(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _size(path: Path) -> int:
    try:
        return path.lstat().st_size
    except FileNotFoundError:
        return 0
