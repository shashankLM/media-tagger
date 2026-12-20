"""main.py starts this checkout with any Python that has PySide6, from any folder."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

from media_tagger import __version__
from media_tagger.desktop import installed_files

MAIN = Path(__file__).resolve().parent.parent / "main.py"


def _run_main(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "MEDIA_TAGGER_EXEC"}}
    return subprocess.run(
        [sys.executable, str(MAIN), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_main_py_runs_the_checkout_from_another_folder(tmp_path: Path) -> None:
    result = _run_main("--version", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"media-tagger {__version__}\n"


def test_a_menu_entry_made_through_main_py_starts_main_py(tmp_path: Path) -> None:
    result = _run_main("--install-desktop", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    entry, _ = installed_files()
    exec_line = next(
        line for line in entry.read_text(encoding="utf-8").splitlines() if line.startswith("Exec=")
    )
    assert shlex.split(exec_line.removeprefix("Exec=")) == [sys.executable, str(MAIN), "%F"]
