"""A venv whose pip only takes notes, for the install script's tests.

The pip adds the pyproject.toml of each folder it installs to pip-installs.json, and writes the
media-tagger command as an empty script. Run as a script, this makes such a venv in the folder
named, which is how the stand-ins for python3 and uv make theirs.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PIP = """\
import json, sys
from pathlib import Path

if sys.argv[1:] != ["--version"]:
    notes = Path(sys.prefix) / "pip-installs.json"
    installs = json.loads(notes.read_text()) if notes.exists() else []
    installs.append((Path(sys.argv[-1]) / "pyproject.toml").read_text())
    notes.write_text(json.dumps(installs))
    program = Path(sys.prefix) / "bin" / "media-tagger"
    program.write_text("#!/bin/sh\\n")
    program.chmod(0o755)
print("pip, standing in")
"""


def make(venv: Path) -> Path:
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    purelib = subprocess.run(
        [
            str(venv / "bin" / "python"),
            "-c",
            "import sysconfig; print(sysconfig.get_path('purelib'))",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    pip = Path(purelib) / "pip"
    pip.mkdir(parents=True)
    (pip / "__init__.py").write_text("", encoding="utf-8")
    (pip / "__main__.py").write_text(PIP, encoding="utf-8")
    return venv


if __name__ == "__main__":
    make(Path(sys.argv[1]))
