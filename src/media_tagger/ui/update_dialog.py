"""Help > Update Media Tagger…: whether an update exists, installing it, and a restart.

Checking and installing run on a worker thread, and each answer becomes the dialog's new
state. Closing the dialog doesn't stop an install; opening it again shows how it went. Once
updated, it stays that way until the restart, since the code running is still the old one.

The user install also takes a release the user names under "Specific version…". A version
with no release gets "No version …" and nothing more: the dialog never shows which versions
there are.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from media_tagger import APP_NAME, update
from media_tagger.media.jobs import JobFailed, JobQueue
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.keys import keep_keys


@dataclass(frozen=True)
class _Named:
    """A release the user named, to look for and then install."""

    installation: update.Installation
    typed: str


@dataclass(frozen=True)
class _NoRelease:
    typed: str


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
        find: Callable[[update.Installation, str], update.Status | None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Update {APP_NAME}")
        self._detect = detect or update.detect
        self._check = check or update.check
        self._apply = apply or update.apply
        self._find = find or update.find_release
        self._busy = False
        self._updated = False
        self._choosing = False
        self._shut = False
        self._status: update.Status | None = None
        self._jobs = JobQueue(self._work, self._finished, threads=1, parent=self)

        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setTextVisible(False)
        self.version_field = QLineEdit()
        self.version_field.setPlaceholderText("Type a version")
        keep_keys(self.version_field, on_escape=self.reject)
        self.install_button = QPushButton("Install")
        self.install_button.clicked.connect(self._install_named)
        self._version_row = QWidget()
        row = QHBoxLayout(self._version_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.version_field, 1)
        row.addWidget(self.install_button)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("Dim")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.version_button = QPushButton("Specific version…")
        self.version_button.clicked.connect(self._choose_version)
        buttons = QDialogButtonBox()
        self.update_button = self._button(buttons, "Update to latest", self._start_update)
        self.restart_button = self._button(buttons, "Restart now", self.restart_requested.emit)
        self.retry_button = self._button(buttons, "Check again", self.start)
        self.close_button = buttons.addButton(QDialogButtonBox.StandardButton.Close)
        self.close_button.clicked.connect(self.close)
        bottom = QHBoxLayout()
        bottom.addWidget(self.version_button)
        bottom.addStretch(1)
        bottom.addWidget(buttons)

        layout = QVBoxLayout(self)
        layout.addWidget(self.message)
        layout.addWidget(self._progress)
        layout.addWidget(self._version_row)
        layout.addWidget(self.note)
        layout.addStretch(1)
        layout.addLayout(bottom)
        self.resize(theme.metrics.px(480), theme.metrics.px(170))
        self._show("")

    def start(self) -> None:
        """Check for updates again, unless an install runs or has finished. A check starts
        over, without the version typed before: the window opens the dialog this way."""
        if self._busy or self._updated:
            return
        self._choosing = False
        self.version_field.clear()
        installation = self._detect()
        steps = update.manual_steps(installation)
        if steps:
            self._show(steps)
            return
        self._busy = True
        self._show("Checking for updates…", busy=True)
        self._jobs.submit(installation)

    def shutdown(self) -> None:
        """Wait for a running check or install: one cut off can leave half an install. What
        the wait brings is dropped, so that nothing starts once the window has gone."""
        self._shut = True
        self._jobs.shutdown()

    def _button(
        self, buttons: QDialogButtonBox, text: str, slot: Callable[[], object]
    ) -> QPushButton:
        button = buttons.addButton(text, QDialogButtonBox.ButtonRole.ActionRole)
        button.clicked.connect(slot)
        return button

    def _start_update(self) -> None:
        if self._status is not None:
            self._install(self._status)

    def _install(self, status: update.Status) -> None:
        if self._busy:
            return
        self._busy = True
        self._show("Updating…", busy=True)
        self._jobs.submit(status)

    def _choose_version(self) -> None:
        if self._status is None or self._busy:
            return
        self._choosing = True
        self._show_status(self._status)
        self.version_field.setFocus()

    def _install_named(self) -> None:
        status, typed = self._status, self.version_field.text().strip()
        if status is None or self._busy or not typed:
            return
        self._busy = True
        self._show(f"Looking for {typed}…", busy=True)
        self._jobs.submit(_Named(status.installation, typed))

    def _work(self, job: update.Installation | update.Status | _Named) -> object:
        """A check for an installation, the release a name finds, or the update a status
        offers; on a pool thread."""
        try:
            if isinstance(job, _Named):
                return self._find(job.installation, job.typed) or _NoRelease(job.typed)
            if isinstance(job, update.Status):
                return self._apply(job)
            return self._check(job)
        except update.UpdateError as error:
            return error

    def _finished(self, job: update.Installation | update.Status | _Named, result: object) -> None:
        if self._shut:
            return
        self._busy = False
        if isinstance(result, update.UpdateError | JobFailed):
            reason = str(result) if isinstance(result, update.UpdateError) else result.message
            if isinstance(job, update.Status):
                self._show("The update didn't finish.", note=reason, retry=True)
            else:
                self._show(reason, retry=True)
        elif isinstance(result, _NoRelease):
            if self._status is not None:
                self._show_status(self._status, note=f"No version “{result.typed}”.")
            self.version_field.setFocus()
            self.version_field.selectAll()
        elif isinstance(job, _Named) and isinstance(result, update.Status):
            self._install(result)
        elif isinstance(result, update.Status):
            self._show_status(result)
        elif isinstance(result, str):
            self._updated = True
            self._show(f"Updated. Restart {APP_NAME} to use the new version.", restart=True)

    def _show_status(self, status: update.Status, *, note: str = "") -> None:
        self._status = status
        named = status.installation.method is update.Method.USER_INSTALL
        self._show(
            update.summary(status),
            note=note or status.blocker,
            can_update=status.available and not status.blocker,
            can_name=named,
        )

    def _show(
        self,
        message: str,
        *,
        busy: bool = False,
        note: str = "",
        can_update: bool = False,
        can_name: bool = False,
        restart: bool = False,
        retry: bool = False,
    ) -> None:
        """Show ``message``. ``can_name`` offers a release by name: the button, or the field
        once the button was pressed."""
        naming = can_name and self._choosing
        self.message.setText(message)
        self._progress.setVisible(busy)
        self._version_row.setVisible(naming)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.version_button.setVisible(can_name and not self._choosing)
        self.update_button.setVisible(can_update)
        self.restart_button.setVisible(restart)
        self.retry_button.setVisible(retry)
        self.close_button.setText("Cancel" if can_update else "Close")
        default = None
        if restart:
            default = self.restart_button
        elif naming:
            default = self.install_button
        elif can_update:
            default = self.update_button
        for button in (self.update_button, self.restart_button, self.install_button):
            button.setDefault(button is default)
