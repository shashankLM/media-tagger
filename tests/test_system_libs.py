"""Naming a system library Qt couldn't load, and the command that installs it."""

from __future__ import annotations

from pathlib import Path

import pytest

from media_tagger.core.system_libs import (
    debian_package,
    install_command,
    missing_library,
    unresolved,
)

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
