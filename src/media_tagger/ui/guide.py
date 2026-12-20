"""Help > User guide: the pages of resources/user-guide.md, naming the keys bound now.

The guide is Markdown, a page per ``#`` heading. In it ``{key:<command>}`` stands for the
first key bound to a command, or the command's name when it has none, and
``{path:<place>}`` for a place on this computer, written inside code so that nothing in a
path reads as Markdown. Neither is ever written out: shortcuts and XDG folders differ from
one person to the next.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QTextBrowser, QWidget

from media_tagger import update
from media_tagger.core import paths
from media_tagger.core.defaults import DEFAULT_TAGSET_FILE
from media_tagger.core.workspace import fallback_root
from media_tagger.desktop import RESOURCES
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.actions import Actions
from media_tagger.ui.settings import SETTINGS_FILE

GUIDE_FILE = RESOURCES / "user-guide.md"
_PLACEHOLDER = re.compile(r"\{(key|path):(\w+)\}")
#: A backslash takes away the Markdown meaning of any ASCII punctuation.
_PUNCTUATION = re.compile(r"([!-/:-@\[-`{-~])")
_WEB = frozenset({"http", "https"})


@dataclass(frozen=True, slots=True)
class Page:
    title: str
    markdown: str

    @property
    def anchor(self) -> str:
        """What a link to the page names: ``[crop rules](#crop-rules)``."""
        return re.sub(r"[^a-z0-9]+", "-", self.title.lower()).strip("-")


def pages(text: str) -> list[Page]:
    """The pages of ``text``: each ``# `` heading outside a code block starts one."""
    chunks: list[list[str]] = []
    fenced = False
    for line in text.splitlines():
        fenced ^= line.startswith("```")
        if line.startswith("# ") and not fenced:
            chunks.append([])
        if chunks:
            chunks[-1].append(line)
    return [Page(chunk[0].removeprefix("# ").strip(), "\n".join(chunk)) for chunk in chunks]


def fill(markdown: str, key: Callable[[str], str], place: Callable[[str], str]) -> str:
    """``markdown`` with every placeholder filled in; ``KeyError`` names an unknown one."""

    def replace(match: re.Match[str]) -> str:
        kind, name = match.groups()
        return key(name) if kind == "key" else place(name)

    return _PLACEHOLDER.sub(replace, markdown)


def _places() -> dict[str, Path]:
    return {
        "settings": paths.config_dir() / SETTINGS_FILE,
        "default_tagset": paths.config_dir() / DEFAULT_TAGSET_FILE,
        "cache": paths.cache_dir(),
        "workspaces": fallback_root(),
        "install": update.install_source(),
    }


def _home_relative(path: Path) -> str:
    home = Path.home()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def _plain(text: str) -> str:
    """``text`` escaped so that Markdown shows it as it is."""
    return _PUNCTUATION.sub(r"\\\1", text)


class UserGuide(QDialog):
    def __init__(
        self, theme: ThemeManager, commands: Actions, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("User guide")
        self._theme = theme
        self._commands = commands
        self._pages = pages(GUIDE_FILE.read_text(encoding="utf-8"))
        metrics = theme.metrics
        self.contents = QListWidget()
        self.contents.setObjectName("Contents")
        # Choosing a row lays the rows out: unstyled, they would keep a height without padding.
        self.contents.ensurePolished()
        self.contents.addItems([page.title for page in self._pages])
        self.contents.setCurrentRow(0)
        self.contents.currentRowChanged.connect(self._show)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._follow)
        self.view.document().setDocumentMargin(metrics.pad(14))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.contents)
        layout.addWidget(self.view, 1)
        self.resize(metrics.px(860), metrics.px(640))
        theme.changed.connect(self._fit_contents)
        self.refresh()

    def text(self) -> str:
        """The page on show, as plain text."""
        return self.view.toPlainText()

    def page(self) -> str:
        """The anchor of the page on show."""
        return self._pages[self.contents.currentRow()].anchor

    def show_page(self, anchor: str) -> None:
        """Show the page ``anchor`` names; ``ValueError`` when none does."""
        self.contents.setCurrentRow([page.anchor for page in self._pages].index(anchor))

    def refresh(self) -> None:
        """Show the page again with the keys bound now: they can change while it is kept."""
        self._fit_contents()
        self._show(self.contents.currentRow())

    def _fit_contents(self) -> None:
        width = self.contents.sizeHintForColumn(0) + 2 * self.contents.frameWidth()
        self.contents.setFixedWidth(width + self._theme.metrics.pad(24))

    def _show(self, row: int) -> None:
        places = {name: _home_relative(path) for name, path in _places().items()}
        self.view.setMarkdown(fill(self._pages[row].markdown, self._key, places.__getitem__))

    def _key(self, action_id: str) -> str:
        """The key bound to ``action_id``, or the command's name when it has none."""
        key = self._commands.key_text(action_id)
        if key:
            return f"**{_plain(key)}**"
        name = self._commands[action_id].text().replace("&&", "&")
        return f"“{_plain(name)}”"

    def _follow(self, url: QUrl) -> None:
        if url.scheme() in _WEB:
            QDesktopServices.openUrl(url)
        else:
            self.show_page(url.fragment())
