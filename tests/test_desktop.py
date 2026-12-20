"""The app-menu entry: its text, the command it starts, and installing and removing it."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from media_tagger.app import main
from media_tagger.core.media import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS
from media_tagger.desktop import (
    ICON,
    MIME_TYPES,
    desktop_entry,
    install,
    installed_files,
    launch_command,
    uninstall,
)


def _exec_line(entry: str) -> str:
    return next(line for line in entry.splitlines() if line.startswith("Exec="))


def test_every_scanned_extension_has_a_mime_type() -> None:
    assert set(MIME_TYPES) == IMAGE_EXTENSIONS | VIDEO_EXTENSIONS


def test_the_entry_names_the_app_its_icon_and_its_file_types() -> None:
    lines = desktop_entry(["/usr/bin/media-tagger"]).splitlines()
    assert "Name=Media Tagger" in lines
    assert "Icon=media-tagger" in lines
    mime = next(line for line in lines if line.startswith("MimeType="))
    assert "image/jpeg;" in mime and "video/x-matroska;" in mime
    assert mime.count("video/mp2t;") == 1
    assert not any("@" in line for line in lines)


@pytest.mark.parametrize(
    ("argument", "written"),
    [
        ("/usr/bin/media-tagger", "/usr/bin/media-tagger"),
        ("/home/me/My Apps/run", '"/home/me/My Apps/run"'),
        ("/opt/100%", "/opt/100%%"),
        ("/opt/a$b", '"/opt/a\\\\$b"'),
    ],
)
def test_exec_arguments_are_quoted_as_the_spec_asks(argument: str, written: str) -> None:
    assert _exec_line(desktop_entry([argument])) == f"Exec={written} %F"


def test_the_entry_is_valid(tmp_path: Path) -> None:
    tool = shutil.which("desktop-file-validate")
    if tool is None:
        pytest.skip("desktop-file-validate isn't installed")
    path = tmp_path / "media-tagger.desktop"
    path.write_text(desktop_entry(["/home/me/My Apps/media-tagger"]), encoding="utf-8")
    result = subprocess.run([tool, str(path)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_launcher_variable_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", "/checkout/bin/media-tagger")
    assert launch_command() == ["/checkout/bin/media-tagger"]


def test_the_launcher_variable_may_be_a_command_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", "/usr/bin/python3 '/home/me/My Apps/main.py'")
    assert launch_command() == ["/usr/bin/python3", "/home/me/My Apps/main.py"]


def test_a_launcher_path_with_spaces_stays_one_word(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    launcher = tmp_path / "My Apps" / "media-tagger"
    launcher.parent.mkdir()
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", str(launcher))
    assert launch_command() == [str(launcher)]


def test_the_script_beside_this_python_comes_next(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    script = tmp_path / "media-tagger"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.delenv("MEDIA_TAGGER_EXEC", raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    assert launch_command() == [str(script)]


def test_without_a_script_this_python_runs_the_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("MEDIA_TAGGER_EXEC", raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert launch_command() == [str(tmp_path / "python"), "-m", "media_tagger"]


def test_install_and_uninstall_for_this_user(
    isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", "/checkout/bin/media-tagger")
    entry, icon = installed_files()
    assert entry == isolated_home / ".local/share/applications/media-tagger.desktop"
    assert install() == [entry, icon]
    assert _exec_line(entry.read_text(encoding="utf-8")) == "Exec=/checkout/bin/media-tagger %F"
    assert icon.read_bytes() == ICON.read_bytes()
    assert uninstall() == [entry, icon]
    assert not entry.exists() and not icon.exists()
    assert uninstall() == []


def test_the_command_line_reports_what_it_did(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEDIA_TAGGER_EXEC", "/checkout/bin/media-tagger")
    assert main(["--install-desktop"]) == 0
    assert capsys.readouterr().out.startswith("Added Media Tagger to the app menu:")
    assert main(["--uninstall-desktop"]) == 0
    assert capsys.readouterr().out.startswith("Removed Media Tagger from the app menu:")
    assert main(["--uninstall-desktop"]) == 0
    assert capsys.readouterr().out == "Media Tagger wasn't in the app menu.\n"
    with pytest.raises(SystemExit):
        main(["--install-desktop", "/some/folder"])
