"""Print the Depends field for a frozen bundle: the system packages its libraries load.

dpkg-shlibdeps maps libraries to packages and minimum versions, but it stops at the first
library it cannot find. So files that need a library this machine lacks (optional Qt
plugins, mostly) are left out, with a warning naming what they need.

Usage: deb_depends.py BUNDLE_DIR
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ELF_MAGIC = b"\x7fELF"
#: PyInstaller's contents folder. Its bootloader puts this one folder on LD_LIBRARY_PATH;
#: the bundled libraries' own RUNPATHs find the rest.
CONTENTS = "_internal"
_CONTROL = "Source: bundle\n\nPackage: bundle\nArchitecture: any\n"


def elf_files(bundle: Path) -> list[Path]:
    found = []
    for path in sorted(bundle.rglob("*")):
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as handle:
                if handle.read(len(ELF_MAGIC)) == ELF_MAGIC:
                    found.append(path)
    return found


def missing_libraries(path: Path, env: dict[str, str]) -> list[str]:
    result = subprocess.run(
        ["ldd", str(path)], capture_output=True, text=True, env=env, check=False
    )
    return [
        line.split("=>")[0].strip() for line in result.stdout.splitlines() if "not found" in line
    ]


def main() -> int:
    bundle = Path(sys.argv[1]).resolve()
    contents = bundle / CONTENTS
    if not contents.is_dir():
        print(f"deb_depends: {contents} is missing", file=sys.stderr)
        return 1
    files = elf_files(bundle)
    # Every folder holding a bundled library, so dpkg-shlibdeps takes them as private.
    library_dirs = sorted({path.parent for path in files if ".so" in path.name})
    env = dict(os.environ, LD_LIBRARY_PATH=str(contents))
    usable = []
    for path in files:
        missing = missing_libraries(path, env)
        if missing:
            name = path.relative_to(bundle)
            print(f"deb_depends: leaving out {name}: needs {', '.join(missing)}", file=sys.stderr)
        else:
            usable.append(str(path))
    with tempfile.TemporaryDirectory() as scratch:
        control = Path(scratch) / "debian" / "control"
        control.parent.mkdir()
        control.write_text(_CONTROL, encoding="utf-8")
        result = subprocess.run(
            ["dpkg-shlibdeps", "-O", "--ignore-missing-info"]
            + [f"-l{directory}" for directory in library_dirs]
            + usable,
            cwd=scratch,
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return 1
    for line in result.stdout.splitlines():
        if line.startswith("shlibs:Depends="):
            print(line.removeprefix("shlibs:Depends="))
            return 0
    print("deb_depends: dpkg-shlibdeps printed no Depends", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
