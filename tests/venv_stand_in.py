"""A venv whose pip only takes notes, for the install script's tests.

Its pip installs a release's folder as far as the install's checks look, without Qt: it copies
the package into site-packages, with the dist-info of the version its files say and of PySide6
6.11.3, writes the media-tagger command, which runs the package, and adds the folder's
pyproject.toml to pip-installs.json, and the options and PIP_NO_CACHE_DIR it ran with to
pip-runs.json. ``pip check`` fails while the venv holds a file named
pip-check-fails, saying what that holds, and ``pip list`` lists the dist-infos. Run as a
script, this makes such a venv in the folder named, which is how the stand-ins for python3 and
uv make theirs.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

CHECK_FAILS = "pip-check-fails"
QT_VERSION = "6.11.3"

PIP = f"""\
import json, os, re, shutil, sys, sysconfig
from pathlib import Path

prefix = Path(sys.prefix)
site = Path(sysconfig.get_path("purelib"))


def note(name, entry):
    notes = prefix / name
    entries = json.loads(notes.read_text()) if notes.exists() else []
    entries.append(entry)
    notes.write_text(json.dumps(entries))


def dist_info(name, version):
    folder = site / f"{{name.replace('-', '_')}}-{{version}}.dist-info"
    folder.mkdir()
    (folder / "METADATA").write_text(
        f"Metadata-Version: 2.1\\nName: {{name}}\\nVersion: {{version}}\\n"
    )


command = sys.argv[1:2]
if command == ["check"]:
    broken = prefix / "{CHECK_FAILS}"
    if broken.exists():
        print(broken.read_text(), end="")
        sys.exit(1)
    print("No broken requirements found.")
elif command == ["list"]:
    for folder in sorted(site.glob("*.dist-info")):
        print(*folder.name.removesuffix(".dist-info").split("-"))
elif command == ["install"]:
    source = Path(sys.argv[-1])
    note("pip-installs.json", (source / "pyproject.toml").read_text())
    cache = os.environ.get("PIP_NO_CACHE_DIR")
    note("pip-runs.json", {{"options": sys.argv[2:-1], "PIP_NO_CACHE_DIR": cache}})
    package = source / "src" / "media_tagger"
    init = (package / "__init__.py").read_text()
    version = re.search(r'^__version__ = "(.*)"$', init, re.MULTILINE).group(1)
    shutil.rmtree(site / "media_tagger", ignore_errors=True)
    shutil.copytree(package, site / "media_tagger")
    for folder in site.glob("media_tagger-*.dist-info"):
        shutil.rmtree(folder)
    dist_info("media-tagger", version)
    if not list(site.glob("PySide6-*.dist-info")):
        dist_info("PySide6", "{QT_VERSION}")
    program = prefix / "bin" / "media-tagger"
    program.write_text(f'#!/bin/sh\\nexec {{prefix / "bin" / "python"}} -m media_tagger "$@"\\n')
    program.chmod(0o755)
print("pip, standing in")
"""


def site_packages(venv: Path) -> Path:
    """The venv's site-packages, as its Python has it."""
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
    return Path(purelib)


def make(venv: Path) -> Path:
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    pip = site_packages(venv) / "pip"
    pip.mkdir(parents=True)
    (pip / "__init__.py").write_text("", encoding="utf-8")
    (pip / "__main__.py").write_text(PIP, encoding="utf-8")
    return venv


if __name__ == "__main__":
    make(Path(sys.argv[1]))
