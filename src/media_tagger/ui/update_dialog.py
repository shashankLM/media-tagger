"""Help > Update Media Tagger…: what is new on main, installing it, and a restart to use it.

Checking and installing run on a worker thread, and each answer becomes the dialog's new
state. Closing the dialog doesn't stop an install; opening it again shows how it went. Once
updated, it stays that way until the restart, since the code running is still the old one.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from media_tagger import APP_NAME, update
from media_tagger.media.jobs import JobFailed, JobQueue
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.text import plural


class UpdateDialog(QDialog):
    #: The user chose to restart into the new version.
    restart_requested = Signal()

    def __init__(
        self,
        theme: ThemeManager,
        parent: QWidget | None = None,
        *,
        detect: Callable[[], update.Installation] | None = None,
        check: Callable[[update.Installation], update.Status] | None = None,
        apply: Callable[[update.Status], str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Update {APP_NAME}")
        self._detect = detect or update.detect
        self._check = check or update.check
        self._apply = apply or update.apply
        self._busy = False
        self._updated = False
        self._status: update.Status | None = None
        self._jobs = JobQueue(self._work, self._finished, threads=1, parent=self)

        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setTextVisible(False)
        self.commits = QPlainTextEdit()
        self.commits.setReadOnly(True)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSizeF(theme.metrics.pt())
        self.commits.setFont(font)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("Dim")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        buttons = QDialogButtonBox()
        self.update_button = self._button(buttons, "Update", self._start_update)
        self.restart_button = self._button(buttons, "Restart now", self.restart_requested.emit)
        self.retry_button = self._button(buttons, "Check again", self.start)
        close = buttons.addButton(QDialogButtonBox.StandardButton.Close)
        close.clicked.connect(self.close)

        layout = QVBoxLayout(self)
        layout.addWidget(self.message)
        layout.addWidget(self._progress)
        layout.addWidget(self.commits, 1)
        layout.addWidget(self.note)
        layout.addStretch(0)
        layout.addWidget(buttons)
        self.resize(theme.metrics.px(560), theme.metrics.px(380))
        self._show("")

    def start(self) -> None:
        """Check for updates again, unless an install runs or has finished."""
        if self._busy or self._updated:
            return
        installation = self._detect()
        steps = update.manual_steps(installation)
        if steps:
            self._show(steps)
            return
        self._busy = True
        self._show("Checking for updates…", busy=True)
        self._jobs.submit(installation)

    def shutdown(self) -> None:
        """Wait for a running check or install: one cut off can leave half an install."""
        self._jobs.shutdown()

    def _button(
        self, buttons: QDialogButtonBox, text: str, slot: Callable[[], object]
    ) -> QPushButton:
        button = buttons.addButton(text, QDialogButtonBox.ButtonRole.ActionRole)
        button.clicked.connect(slot)
        return button

    def _start_update(self) -> None:
        status = self._status
        if status is None or self._busy:
            return
        self._busy = True
        self._show("Updating…", busy=True, commits=self.commits.toPlainText())
        self._jobs.submit(status)

    def _work(self, job: update.Installation | update.Status) -> object:
        """A check for an installation, or the update a status offers; on a pool thread."""
        try:
            if isinstance(job, update.Status):
                return self._apply(job)
            return self._check(job)
        except update.UpdateError as error:
            return error

    def _finished(self, job: update.Installation | update.Status, result: object) -> None:
        self._busy = False
        if isinstance(result, update.UpdateError | JobFailed):
            reason = str(result) if isinstance(result, update.UpdateError) else result.message
            if isinstance(job, update.Status):
                self._show("The update didn't finish.", note=reason, retry=True)
            else:
                self._show(reason, retry=True)
        elif isinstance(result, update.Status):
            self._show_status(result)
        elif isinstance(result, str):
            self._updated = True
            self._show(
                f"Updated to {result[:7]}. Restart {APP_NAME} to use the new version.",
                restart=True,
            )

    def _show_status(self, status: update.Status) -> None:
        self._status = status
        if status.up_to_date:
            self._show(f"{APP_NAME} is up to date ({status.current[:7]}).", retry=True)
            return
        commits = "\n".join(f"{commit.short}  {commit.subject}" for commit in status.commits)
        self._show(
            f"{plural(len(status.commits), 'new commit')} on {update.BRANCH} at {status.remote}:",
            commits=commits,
            note=status.blocker,
            can_update=not status.blocker,
        )

    def _show(
        self,
        message: str,
        *,
        busy: bool = False,
        commits: str = "",
        note: str = "",
        can_update: bool = False,
        restart: bool = False,
        retry: bool = False,
    ) -> None:
        self.message.setText(message)
        self._progress.setVisible(busy)
        self.commits.setPlainText(commits)
        self.commits.setVisible(bool(commits))
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.update_button.setVisible(can_update)
        self.restart_button.setVisible(restart)
        self.retry_button.setVisible(retry)
        default = self.restart_button if restart else self.update_button if can_update else None
        for button in (self.update_button, self.restart_button):
            button.setDefault(button is default)
