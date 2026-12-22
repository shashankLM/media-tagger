"""Naming a system library Qt couldn't load, the command that installs it, and fetching one
from its Debian package without root."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from media_tagger.core import system_libs
from media_tagger.core.system_libs import (
    FetchError,
    can_fetch,
    debian_package,
    fetch,
    install_command,
    installed,
    missing_library,
    unresolved,
)

DPKG_DEB = shutil.which("dpkg-deb")
LIBRARY = "usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0.0.0"
SONAME_LINK = "usr/lib/x86_64-linux-gnu/libxcb-cursor.so.0"
COPYRIGHT = "usr/share/doc/libxcb-cursor0/copyright"

LDD_OUTPUT = (
    "\tlinux-vdso.so.1 (0x00007ffc8a5f2000)\n"
    "\tlibxcb-cursor.so.0 => not found\n"
    "\tlibc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f1c2a000000)\n"
    "\tlibva.so.2 => not found\n"
    "\t/lib64/ld-linux-x86-64.so.2 (0x00007f1c2a5f4000)\n"
)


@pytest.mark.parametrize(
    ("message", "library"),
    [
        (
            "libva-drm.so.2: cannot open shared object file: No such file or directory",
            "libva-drm.so.2",
        ),
        (
            "libxcb-cursor.so.0: cannot open shared object file: No such file or directory",
            "libxcb-cursor.so.0",
        ),
        ("No module named 'PySide6.QtMultimedia'", None),
        ("/venv/PySide6/QtMultimedia.abi3.so: undefined symbol: _ZN6QDebugD1Ev", None),
        ("libQt6Core.so.6: version `Qt_6.11' not found (required by /venv/libQt6Gui.so.6)", None),
    ],
)
def test_the_library_the_loader_couldnt_find_is_named(message: str, library: str | None) -> None:
    assert missing_library(message) == library


def test_ldd_says_which_libraries_a_file_needs_and_cant_find(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "ldd-output").write_text(LDD_OUTPUT)
    ldd = tmp_path / "ldd"
    ldd.write_text(f'#!/bin/sh\n[ "$1" = /qt/libqxcb.so ] && cat {tmp_path / "ldd-output"}\n')
    ldd.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    assert unresolved(Path("/qt/libqxcb.so")) == ["libxcb-cursor.so.0", "libva.so.2"]
    ldd.unlink()
    monkeypatch.setenv("PATH", str(tmp_path))
    assert unresolved(Path("/qt/libqxcb.so")) == []


@pytest.mark.parametrize(
    ("soname", "package"),
    [
        ("libva.so.2", "libva2"),
        ("libva-drm.so.2", "libva-drm2"),
        ("libva-x11.so.2", "libva-x11-2"),
        ("libxcb-cursor.so.0", "libxcb-cursor0"),
        ("libEGL.so.1", "libegl1"),
        ("libgssapi_krb5.so.2", "libgssapi-krb5-2"),
        ("libbz2.so.1.0", "libbz2-1.0"),
        ("libnss3.so", "libnss3"),
        ("libz.so.1", "zlib1g"),
        ("libbz2.so.1", "libbz2-1.0"),
        ("libgobject-2.0.so.0", "libglib2.0-0"),
        ("libbrotlidec.so.1", "libbrotli1"),
    ],
)
def test_the_package_is_named_as_debian_and_ubuntu_name_it(soname: str, package: str) -> None:
    assert debian_package(soname) == package


def test_apt_is_told_each_package_once(apt: bool) -> None:
    libraries = ["libva.so.2", "libva-drm.so.2", "libgio-2.0.so.0", "libglib-2.0.so.0"]
    command = "sudo apt install libva2 libva-drm2 libglib2.0-0"
    assert install_command(libraries) == (command if apt else None)


def _tool(folder: Path, name: str, script: str) -> Path:
    path = folder / name
    path.write_text(f"#!/bin/sh\n{script}")
    path.chmod(0o755)
    return path


def test_dpkg_says_which_packages_are_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tool(
        tmp_path,
        "dpkg-query",
        r"""[ "$1 $2" = '--show --showformat=${db:Status-Abbrev}' ] || exit 2
case $3 in
installed) printf 'ii ' ;;
removed) printf 'rc ' ;;
*) echo "dpkg-query: no packages found matching $3" >&2; exit 1 ;;
esac
""",
    )
    monkeypatch.setenv("PATH", str(tmp_path))
    assert installed("installed")
    assert not installed("removed")
    assert not installed("unknown")
    (tmp_path / "dpkg-query").unlink()
    assert not installed("installed")


@pytest.mark.parametrize(
    ("tools", "can"),
    [(("apt-get", "dpkg-deb"), True), (("apt-get",), False), (("dpkg-deb",), False), ((), False)],
)
def test_fetching_takes_apt_get_and_dpkg_deb(
    tools: tuple[str, ...], can: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in tools:
        _tool(tmp_path, name, "")
    monkeypatch.setenv("PATH", str(tmp_path))
    assert can_fetch() is can


def _deb(folder: Path, files: dict[str, str], links: dict[str, str]) -> Path:
    """A libxcb-cursor0 package holding ``files`` and the symlinks ``links``, built by dpkg-deb."""
    if DPKG_DEB is None:
        pytest.skip("dpkg-deb builds the package and unpacks it")
    root = folder / "package"
    (root / "DEBIAN").mkdir(parents=True)
    (root / "DEBIAN" / "control").write_text(
        "Package: libxcb-cursor0\nVersion: 1\nArchitecture: all\n"
        "Maintainer: Nobody <nobody@example.invalid>\nDescription: a test package\n"
    )
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    for name, target in links.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).symlink_to(target)
    deb = folder / "libxcb-cursor0_1_all.deb"
    build = [DPKG_DEB, "--build", "--root-owner-group", str(root), str(deb)]
    subprocess.run(build, check=True, capture_output=True)
    return deb


def _apt_get(folder: Path, serve: str, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An apt-get in a folder of tools first on PATH, which notes how it ran and then runs
    ``serve``, in the folder it downloads to. Returns its notes."""
    tools = folder / "tools"
    tools.mkdir()
    log = tools / "apt.log"
    _tool(tools, "apt-get", f'echo "$*" >> {log}\n{serve}')
    monkeypatch.setenv("PATH", f"{tools}:/usr/bin:/bin")
    return log


def test_a_library_comes_from_its_package_as_apt_get_downloads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    links = {SONAME_LINK: "libxcb-cursor.so.0.0.0"}
    deb = _deb(tmp_path, {LIBRARY: "the library", COPYRIGHT: "MIT"}, links)
    log = _apt_get(tmp_path, f"cp {deb} .\n", monkeypatch)
    folder = tmp_path / "qt-lib"
    folder.mkdir()
    copy = folder / "libxcb-cursor.so.0"
    copy.write_text("an older copy")
    with copy.open() as loaded:
        fetch("libxcb-cursor.so.0", folder)
        assert loaded.read() == "an older copy", "a program that loaded it keeps the one it has"
    assert not copy.is_symlink()
    assert copy.read_text() == "the library"
    assert [path.name for path in folder.iterdir()] == ["libxcb-cursor.so.0"]
    assert log.read_text().splitlines() == ["download libxcb-cursor0"]


@pytest.mark.parametrize(
    "package", ["without the library", "linking to nothing", "linking out of the package"]
)
def test_a_package_without_the_library_puts_nothing_in_place(
    package: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside.so"
    outside.write_text("not from the package")
    links = {
        "without the library": {},
        "linking to nothing": {SONAME_LINK: "libxcb-cursor.so.0.0.0"},
        "linking out of the package": {SONAME_LINK: str(outside)},
    }[package]
    deb = _deb(tmp_path, {COPYRIGHT: "MIT"}, links)
    _apt_get(tmp_path, f"cp {deb} .\n", monkeypatch)
    folder = tmp_path / "qt-lib"
    folder.mkdir()
    with pytest.raises(FetchError, match=r"^libxcb-cursor0 has no libxcb-cursor\.so\.0$"):
        fetch("libxcb-cursor.so.0", folder)
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize(
    ("serve", "why"),
    [
        (
            'echo "W: a warning first" >&2\necho "E: Unable to locate package $2" >&2\nexit 100\n',
            "apt-get failed: E: Unable to locate package libxcb-cursor0",
        ),
        ("exit 0\n", "apt-get download libxcb-cursor0 gave no package to unpack"),
        ("exec sleep 5\n", "apt-get took longer than 0.2 seconds"),
    ],
    ids=["failing", "giving nothing", "hanging"],
)
def test_what_apt_get_cant_do_is_said(
    serve: str, why: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _apt_get(tmp_path, serve, monkeypatch)
    monkeypatch.setattr(system_libs, "_APT_TIMEOUT_S", 0.2)
    folder = tmp_path / "qt-lib"
    folder.mkdir()
    with pytest.raises(FetchError) as raised:
        fetch("libxcb-cursor.so.0", folder)
    assert str(raised.value) == why
    assert list(folder.iterdir()) == []


def test_without_apt_get_fetching_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(FetchError, match=r"^couldn't run apt-get: "):
        fetch("libxcb-cursor.so.0", tmp_path)


def test_a_package_dpkg_deb_cant_unpack_puts_nothing_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if DPKG_DEB is None:
        pytest.skip("dpkg-deb unpacks the package")
    _apt_get(tmp_path, "echo garbage > libxcb-cursor0_1_all.deb\n", monkeypatch)
    folder = tmp_path / "qt-lib"
    folder.mkdir()
    with pytest.raises(FetchError, match=r"^dpkg-deb failed: "):
        fetch("libxcb-cursor.so.0", folder)
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize("folder", ["missing", "with a folder in the library's place"])
def test_a_folder_it_cant_put_the_library_in_is_said_and_left_as_it_was(
    folder: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    links = {SONAME_LINK: "libxcb-cursor.so.0.0.0"}
    deb = _deb(tmp_path, {LIBRARY: "the library"}, links)
    _apt_get(tmp_path, f"cp {deb} .\n", monkeypatch)
    target = tmp_path / "qt-lib"
    if folder != "missing":
        (target / "libxcb-cursor.so.0" / "in the way").mkdir(parents=True)
    where = re.escape(str(target))
    with pytest.raises(FetchError, match=rf"^couldn't put libxcb-cursor\.so\.0 in {where}: "):
        fetch("libxcb-cursor.so.0", target)
    left = sorted(path.name for path in target.iterdir()) if target.exists() else None
    assert left == (None if folder == "missing" else ["libxcb-cursor.so.0"])
