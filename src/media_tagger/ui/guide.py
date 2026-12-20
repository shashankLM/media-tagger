"""Help > How tagging works: what tags and reviewed mean, naming the keys bound now."""

from __future__ import annotations

import html

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QDialog, QTextBrowser, QVBoxLayout, QWidget

from media_tagger.core.export import NO_TAGS_FOLDER
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.actions import Actions


class TaggingGuide(QDialog):
    def __init__(
        self, theme: ThemeManager, commands: Actions, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("How tagging works")
        self._commands = commands
        metrics = theme.metrics
        self._view = QTextBrowser()
        self._view.setOpenLinks(False)
        self._view.document().setDocumentMargin(metrics.pad(14))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)
        self.resize(metrics.px(560), metrics.px(640))
        self.refresh()

    def text(self) -> str:
        return self._view.toPlainText()

    def refresh(self) -> None:
        """Name the keys bound now: shortcuts can change while the window is kept."""
        key_color = self.palette().color(QPalette.ColorRole.Highlight).name()
        style = f"<style>span.k {{ color: {key_color}; font-weight: 600; }}</style>"
        self._view.setHtml(style + self._body())

    def _key(self, action_id: str) -> str:
        """The key bound to ``action_id``, or the command's name when it has none."""
        key = self._commands.key_text(action_id)
        if key:
            return f"<span class='k'>{html.escape(key)}</span>"
        name = self._commands[action_id].text().replace("&&", "&")
        return f"“{html.escape(name)}”"

    def _body(self) -> str:
        key = self._key
        return (
            "<h3>Tags</h3>"
            "<p>A tag's number key, shown beside it, turns the tag on or off for the current "
            "file, or for every selected file. A file can have several tags. To make a tag, "
            "type its name under the list and press Enter.</p>"
            "<h3>Reviewed means done</h3>"
            "<p>Tags record what you saw; reviewed records that you have finished with the "
            "file. That matters most for files with no tags:</p>"
            "<ul>"
            "<li><b>Reviewed, no tags:</b> checked, and nothing applies. "
            "A negative example.</li>"
            "<li><b>Not reviewed, no tags:</b> nobody has looked at it yet.</li>"
            "</ul>"
            f"<p>{key('review_next')} marks the file reviewed and moves to the next one; "
            f"{key('next')} moves on without marking it. {key('toggle_reviewed')} turns "
            f"reviewed on or off. {key('next_unreviewed')} jumps to the next file not yet "
            "reviewed, so you can stop and pick up where you left off.</p>"
            "<p>If every file gets at least one tag, you can ignore reviewed: give files "
            "where nothing applies a tag such as “none”.</p>"
            "<h3>Keeping track</h3>"
            "<p>The status bar counts tagged and reviewed files. Above the file list, the "
            "drop-down narrows it to Tagged, Untagged, Reviewed or Not reviewed files, and "
            "the filter box takes <code>is:reviewed</code> and <code>-is:reviewed</code>.</p>"
            "<h3>Exports</h3>"
            "<p>CSV and JSON exports record whether each file is reviewed. The folder export "
            f"puts reviewed files with no tags in “{html.escape(NO_TAGS_FOLDER)}” and leaves "
            "out untagged files nobody reviewed.</p>"
        )
