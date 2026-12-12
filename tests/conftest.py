"""Shared fixtures.

Qt runs offscreen, and every test gets its own ``HOME`` and XDG directories, so nothing
touches the developer's real settings, thumbnail cache or tag logs.

A fixture is early enough here, unlike in label-kit, because ``core.paths`` resolves the
directories on every call instead of once at import. ``test_isolation.py`` checks that.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_XDG = {
    "XDG_CONFIG_HOME": ".config",
    "XDG_DATA_HOME": ".local/share",
    "XDG_CACHE_HOME": ".cache",
    "XDG_STATE_HOME": ".local/state",
}


@pytest.fixture(autouse=True)
def isolated_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    for variable, relative in _XDG.items():
        monkeypatch.setenv(variable, str(home / relative))
    return home
