"""Modules that must run without Qt never import it.

Checked by reading the source, not by importing it: an import-based check would miss a
``PySide6`` import sitting inside a function body.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "media_tagger"
QT_ROOTS = {"PySide6", "shiboken6"}

QT_FREE = sorted(
    [
        *(PACKAGE / "core").rglob("*.py"),
        PACKAGE / "desktop.py",
        PACKAGE / "media" / "ffmpeg.py",
        PACKAGE / "media" / "lru.py",
        PACKAGE / "theme" / "appearance.py",
        PACKAGE / "theme" / "palettes.py",
        PACKAGE / "theme" / "qss.py",
        PACKAGE / "update.py",
    ]
)


def _qt_imports(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module]
        else:
            continue
        for name in names:
            if name.split(".")[0] in QT_ROOTS:
                yield f"line {node.lineno}: {name}"


def test_every_listed_module_exists() -> None:
    assert len(QT_FREE) > 2, f"no modules found under {PACKAGE / 'core'}; the path is wrong"
    assert [path for path in QT_FREE if not path.is_file()] == []


@pytest.mark.parametrize("path", QT_FREE, ids=lambda p: str(p.relative_to(PACKAGE)))
def test_module_imports_no_qt(path: Path) -> None:
    assert list(_qt_imports(path)) == []
