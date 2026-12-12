"""Where the app keeps its own files, per the XDG base-directory spec.

Resolved on every call rather than once at import, so tests and embedders can redirect them
through the environment.
"""

from __future__ import annotations

import os
from pathlib import Path

from media_tagger import APP_ID


def _xdg(variable: str, fallback: str) -> Path:
    value = os.environ.get(variable, "")
    # The spec calls a relative path in these variables invalid: it must be ignored.
    base = Path(value) if value and Path(value).is_absolute() else Path.home() / fallback
    return base / APP_ID


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")
