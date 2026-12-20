"""Where the app keeps its own files, per the XDG base-directory spec.

Resolved on every call rather than once at import, so tests and embedders can redirect them
through the environment.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from media_tagger import APP_ID


def _base(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "")
    # The spec calls a relative path in these variables invalid: it must be ignored.
    return Path(value) if value and Path(value).is_absolute() else Path.home() / fallback


def data_home() -> Path:
    """The user's data folder itself, where menu entries and icons are installed."""
    return _base("XDG_DATA_HOME", ".local/share")


def config_dir() -> Path:
    return _base("XDG_CONFIG_HOME", ".config") / APP_ID


def data_dir() -> Path:
    return data_home() / APP_ID


def cache_dir() -> Path:
    return _base("XDG_CACHE_HOME", ".cache") / APP_ID


def runtime_dir() -> Path:
    """For files that matter only while the app runs, such as locks.

    ``$XDG_RUNTIME_DIR`` is emptied at logout. Without it, the cache folder stands in, as
    the spec asks for a folder the user alone can write.
    """
    value = os.environ.get("XDG_RUNTIME_DIR", "")
    if value and Path(value).is_absolute():
        return Path(value) / APP_ID
    return cache_dir() / "run"


def folder_key(root: Path) -> str:
    """A short, stable name for a media folder, for files about it kept elsewhere."""
    return hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
