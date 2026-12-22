"""System libraries Qt links but PySide6's wheels leave out: the command that installs them,
and on Debian and Ubuntu, a library fetched from its package without root.

Default Ubuntu desktops lack some: Qt 6.12's libQt6Multimedia links libva, and X11 sessions
need libxcb-cursor0. The loader names a missing library by its soname, and Debian and Ubuntu
name the package that ships it after that soname (Debian Policy 8.1), bar the few kept here.
apt-get downloads a package for anyone, as apt would install it, so the library in it can go
where a program looks for its own.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterable
from pathlib import Path

_CANT_OPEN = re.compile(r"([^\s/:]+\.so[.\d]*): cannot open shared object file")
_NOT_FOUND = re.compile(r"^\s+(\S+\.so[.\d]*) => not found$", re.MULTILINE)
_LDD_TIMEOUT_S = 30
_DPKG_TIMEOUT_S = 30
_APT_TIMEOUT_S = 120

_PACKAGES = {"libz.so.1": "zlib1g", "libbz2.so.1": "libbz2-1.0"}
_GLIB = re.compile(r"libg(lib|object|io|module|thread)-2\.0\.so\.0")
_BROTLI = re.compile(r"libbrotli(common|dec|enc)\.so\.1")


class FetchError(Exception):
    """Why a library couldn't be fetched, worded for the user."""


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


def installed(package: str) -> bool:
    """Whether dpkg has ``package`` installed, which apt then keeps up to date."""
    try:
        result = subprocess.run(
            ["dpkg-query", "--show", "--showformat=${db:Status-Abbrev}", package],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_DPKG_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.startswith("ii")


def can_fetch() -> bool:
    """Whether apt-get and dpkg-deb are here to fetch a library with, as on Debian and Ubuntu."""
    return all(shutil.which(tool) for tool in ("apt-get", "dpkg-deb"))


def fetch(soname: str, folder: Path) -> None:
    """Put ``soname`` in ``folder``, from the Debian package that ships it as apt-get downloads
    it, without root. A copy there already gives way at once, and a program that loaded it
    keeps the one it has. Raises FetchError saying why it couldn't."""
    package = debian_package(soname)
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        _run(["apt-get", "download", package], work, _APT_TIMEOUT_S)
        debs = list(work.glob("*.deb"))
        if len(debs) != 1:
            raise FetchError(f"apt-get download {package} gave no package to unpack")
        files = work / "files"
        _run(["dpkg-deb", "--extract", str(debs[0]), str(files)], work, _DPKG_TIMEOUT_S)
        library = _library_in(files, soname)
        if library is None:
            raise FetchError(f"{package} has no {soname}")
        staged = folder / f".{soname}.new"
        try:
            shutil.copyfile(library, staged)
            staged.replace(folder / soname)
        except OSError as error:
            staged.unlink(missing_ok=True)
            raise FetchError(f"couldn't put {soname} in {folder}: {error}") from error


def _library_in(files: Path, soname: str) -> Path | None:
    """The file ``soname`` names in the unpacked package ``files``, its link followed no
    further than the package. Every entry is looked at: Python before 3.13 globs past a link
    to nothing by its name, and later ones find it."""
    root = files.resolve()
    for path in sorted(files.rglob("*")):
        if path.name != soname:
            continue
        library = path.resolve()
        if library.is_file() and library.is_relative_to(root):
            return library
    return None


def _run(command: list[str], cwd: Path, timeout: float) -> None:
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise FetchError(f"{command[0]} took longer than {timeout:g} seconds") from error
    except OSError as error:
        raise FetchError(f"couldn't run {command[0]}: {error}") from error
    if result.returncode != 0:
        said = (result.stderr.strip() or result.stdout.strip()).splitlines()
        raise FetchError(f"{command[0]} failed" + (f": {said[-1]}" if said else ""))
