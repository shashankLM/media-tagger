#!/usr/bin/env python3
"""Run Media Tagger from this checkout without installing it: ``python main.py [paths]``.

Any Python 3.11+ with PySide6 will do. A menu entry added from a window started this way
runs this file again with the same Python.
"""

from __future__ import annotations

import importlib.util
import os
import shlex
import sys
from pathlib import Path


def run() -> int:
    if importlib.util.find_spec("PySide6") is None:
        sys.exit(
            f"{sys.executable} has no PySide6: install it, or run main.py with a Python that has it"
        )
    script = Path(__file__).resolve()
    sys.path.insert(0, str(script.parent / "src"))
    os.environ["MEDIA_TAGGER_EXEC"] = shlex.join([sys.executable, str(script)])
    from media_tagger.app import main

    return main()


if __name__ == "__main__":
    raise SystemExit(run())
