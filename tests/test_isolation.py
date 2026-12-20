from __future__ import annotations

from pathlib import Path

import pytest

from media_tagger import APP_ID
from media_tagger.core import paths


def test_app_directories_resolve_inside_the_test_home(isolated_home: Path) -> None:
    for directory in (paths.config_dir(), paths.data_dir(), paths.cache_dir(), paths.runtime_dir()):
        assert directory.is_relative_to(isolated_home)


def test_a_relative_xdg_value_is_ignored(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative/config")
    assert paths.config_dir() == isolated_home / ".config" / APP_ID
