# PyInstaller spec for the bundle inside the .deb; packaging/build-deb.sh runs it.
#
# The bundle holds what the system doesn't provide: Python, PySide6's Qt and the app.
# Shared libraries the system does provide (glibc, X11, GTK, OpenSSL...) are left out and
# become the package's Depends instead: bundled copies would miss security updates, and
# glibc's own pieces, such as libmvec, would tie the package to one glibc release.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

PYTHON_PREFIXES = tuple({Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()})


def bundled(entry):
    _name, source, kind = entry
    path = Path(source).resolve()
    return kind != "BINARY" or any(path.is_relative_to(p) for p in PYTHON_PREFIXES)


a = Analysis([str(Path(SPECPATH) / "entry.py")], datas=collect_data_files("media_tagger"))
left_out = sorted(entry[0] for entry in a.binaries if not bundled(entry))
a.binaries = [entry for entry in a.binaries if bundled(entry)]
print(f"media-tagger.spec: left {len(left_out)} system libraries to the system")

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="media-tagger", upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="media-tagger")
