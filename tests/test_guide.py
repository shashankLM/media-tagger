"""The user guide: its pages, the keys and places it names, and where its links lead."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from media_tagger.core.export import NO_TAGS_FOLDER
from media_tagger.core.workspace import DATA_DIR_NAME, LOG_FILE, TAGSET_FILE
from media_tagger.theme.manager import ThemeManager
from media_tagger.theme.palettes import FAMILIES
from media_tagger.ui.actions import Actions
from media_tagger.ui.guide import GUIDE_FILE, UserGuide, pages
from media_tagger.ui.library import QuickFilter

TEXT = GUIDE_FILE.read_text(encoding="utf-8")


@pytest.fixture
def owner(qtbot: QtBot) -> QWidget:
    widget = QWidget()
    qtbot.addWidget(widget)
    return widget


@pytest.fixture
def commands(owner: QWidget) -> Actions:
    return Actions(owner, {})


@pytest.fixture
def guide(theme: ThemeManager, commands: Actions, owner: QWidget) -> UserGuide:
    return UserGuide(theme, commands, owner)


def test_the_contents_list_a_page_per_topic(guide: UserGuide) -> None:
    titles = [guide.contents.item(row).text() for row in range(guide.contents.count())]
    assert titles == [
        "Getting started",
        "Tagging",
        "Reviewed",
        "Comments",
        "Moving around",
        "Filtering",
        "Crop rules",
        "Exporting",
        "Two windows and view-only",
        "Themes and zoom",
        "Where things are kept",
        "Updating and resetting",
        "Keys",
    ]
    assert guide.page() == "getting-started"
    guide.contents.setCurrentRow(titles.index("Crop rules"))
    assert guide.page() == "crop-rules"
    assert guide.text().startswith("Crop rules\n")


def test_the_contents_rows_keep_apart_and_widen_with_the_interface(
    qtbot: QtBot, guide: UserGuide, theme: ThemeManager
) -> None:
    contents = guide.contents
    with qtbot.waitExposed(guide):
        guide.show()
    first, second = (contents.visualItemRect(contents.item(row)) for row in (0, 1))
    assert second.top() >= first.bottom()
    width = contents.width()
    theme.set_appearance(replace(theme.appearance, scale=1.5), immediate=True)
    assert contents.width() > width


def test_every_page_fills_in_its_keys_and_places(guide: UserGuide) -> None:
    for page in pages(TEXT):
        guide.show_page(page.anchor)
        text = guide.text()
        assert text.startswith(page.title)
        assert not re.search(r"\{(key|path):", text), page.title
        assert "**" not in text, page.title


def test_keys_are_the_ones_bound_now(guide: UserGuide, commands: Actions) -> None:
    guide.show_page("reviewed")
    assert "Return marks the file reviewed and moves to the next one; Down moves on" in guide.text()
    commands.apply_shortcuts({"review_next": ["Ctrl+Return"], "next": []})
    guide.refresh()
    assert "Ctrl+Return marks the file reviewed" in guide.text()
    assert "“Next file” moves on without marking it" in guide.text()


def test_keys_that_mean_something_in_markdown_show_as_they_are(
    guide: UserGuide, commands: Actions
) -> None:
    commands.apply_shortcuts(
        {
            "review_next": ["\\"],
            "next": ["`"],
            "toggle_reviewed": ["Ctrl++"],
            "next_unreviewed": ["*"],
        }
    )
    guide.show_page("reviewed")
    text = guide.text()
    assert "\\ marks the file reviewed and moves to the next one; ` moves on" in text
    assert "Ctrl++, or the" in text
    assert "* jumps to the next file not yet reviewed" in text


def test_places_are_the_ones_on_this_computer(
    guide: UserGuide, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    guide.show_page("where-things-are-kept")
    assert "~/.config/media-tagger/settings.ini" in guide.text()
    assert "~/.config/media-tagger/default-tagset.json" in guide.text()
    assert "~/.local/share/media-tagger/workspaces/<hash>/" in guide.text()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "elsewhere"))
    guide.refresh()
    assert f"{tmp_path / 'elsewhere' / 'media-tagger'} (safe to delete)" in guide.text()
    guide.show_page("updating-and-resetting")
    uninstall = "sh ~/.local/share/media-tagger/source/scripts/install.sh --uninstall"
    assert uninstall in guide.text()


def test_links_between_pages_lead_to_pages(guide: UserGuide) -> None:
    targets = set(re.findall(r"\]\(#([^)]+)\)", TEXT))
    assert targets
    assert targets <= {page.anchor for page in pages(TEXT)}
    guide.view.anchorClicked.emit(QUrl("#filtering"))
    assert guide.page() == "filtering"


def test_a_web_link_opens_in_the_browser(guide: UserGuide, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", opened.append)
    guide.view.anchorClicked.emit(QUrl("https://example.org/"))
    assert opened == [QUrl("https://example.org/")]
    assert guide.page() == "getting-started"


def test_a_heading_inside_code_starts_no_page() -> None:
    found = pages("# One\n```python\n# a comment\n```\n# Two\nbody\n")
    assert [page.title for page in found] == ["One", "Two"]
    assert found[1].markdown == "# Two\nbody"


def test_the_guide_names_what_the_app_calls_things() -> None:
    for name in (NO_TAGS_FOLDER, DATA_DIR_NAME, TAGSET_FILE, LOG_FILE):
        assert name in TEXT
    for family in FAMILIES.values():
        assert family.label in TEXT
    for quick in QuickFilter:
        assert quick.label in TEXT
