"""System libraries Qt links but PySide6's wheels leave out, and the command that installs them.

Default Ubuntu desktops lack some: Qt 6.12's libQt6Multimedia links libva, and X11 sessions
need libxcb-cursor0. The loader names a missing library by its soname, and Debian and Ubuntu
name the package that ships it after that soname (Debian Policy 8.1), bar the few kept here.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path

_CANT_OPEN = re.compile(r"([^\s/:]+\.so[.\d]*): cannot open shared object file")
_NOT_FOUND = re.compile(r"^\s+(\S+\.so[.\d]*) => not found$", re.MULTILINE)
_LDD_TIMEOUT_S = 30

_PACKAGES = {"libz.so.1": "zlib1g", "libbz2.so.1": "libbz2-1.0"}
_GLIB = re.compile(r"libg(lib|object|io|module|thread)-2\.0\.so\.0")
_BROTLI = re.compile(r"libbrotli(common|dec|enc)\.so\.1")


def missing_library(message: str) -> str | None:
    """The library a loader error such as an ImportError's couldn't find, if that was the error."""
    match = _CANT_OPEN.match(message)
    return match[1] if match else None


def unresolved(path: Path) -> list[str]:
    """The libraries ``path`` needs that the loader can't find here, as ldd lists them; none
    where ldd can't tell."""
    try:
        result = subprocess.run(
            ["ldd", str(path)],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_LDD_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return _NOT_FOUND.findall(result.stdout)


def debian_package(soname: str) -> str:
    """The Debian and Ubuntu package that ships ``soname``."""
    if soname in _PACKAGES:
        return _PACKAGES[soname]
    if _GLIB.fullmatch(soname):
        return "libglib2.0-0"
    if _BROTLI.fullmatch(soname):
        return "libbrotli1"
    name, _, version = soname.rpartition(".so")
    name, version = name.lower().replace("_", "-"), version.lstrip(".")
    return f"{name}-{version}" if name[-1].isdigit() and version else f"{name}{version}"


def install_command(sonames: Iterable[str]) -> str | None:
    """The apt command that installs the packages shipping ``sonames``; None without apt."""
    if shutil.which("apt-get") is None:
        return None
    packages = dict.fromkeys(debian_package(soname) for soname in sonames)
    return "sudo apt install " + " ".join(packages)
