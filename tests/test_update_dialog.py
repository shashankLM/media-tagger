"""Help > Update Media Tagger…, from checking to the restart, with the updater stood in for."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.update_dialog import UpdateDialog
from media_tagger.update import Installation, Method, Status, UpdateError

pytestmark = pytest.mark.gui

CHECKOUT = Installation(Method.CHECKOUT, Path("/checkout"))
BEHIND = Status(CHECKOUT, "a" * 40, "b" * 40, available=True)


class Updater:
    """Answers as each test sets it, keeping count of what it was asked."""

    def __init__(self) -> None:
        self.installation = CHECKOUT
        self.status: Status | UpdateError = BEHIND
        self.outcome: str | UpdateError = BEHIND.target
        self.checks = 0
        self.applied: list[Status] = []

    def detect(self) -> Installation:
        return self.installation

    def check(self, installation: Installation) -> Status:
        self.checks += 1
        if isinstance(self.status, UpdateError):
            raise self.status
        return self.status

    def apply(self, status: Status) -> str:
        self.applied.append(status)
        if isinstance(self.outcome, UpdateError):
            raise self.outcome
        return self.outcome


@pytest.fixture
def updater() -> Updater:
    return Updater()


@pytest.fixture
def dialog(qtbot: QtBot, theme: ThemeManager, updater: Updater) -> UpdateDialog:
    dialog = UpdateDialog(theme, detect=updater.detect, check=updater.check, apply=updater.apply)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def _click(qtbot: QtBot, button: object) -> None:
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def _update(qtbot: QtBot, dialog: UpdateDialog) -> None:
    dialog.start()
    qtbot.waitUntil(dialog.update_button.isVisible)
    _click(qtbot, dialog.update_button)


def test_an_update_is_offered_installed_and_followed_by_a_restart(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    dialog.start()
    qtbot.waitUntil(dialog.update_button.isVisible)
    assert dialog.message.text() == "An update is available."
    assert not dialog.note.isVisible()
    assert dialog.update_button.text() == "Update to latest"
    assert dialog.update_button.isDefault()
    assert dialog.close_button.text() == "Cancel"
    _click(qtbot, dialog.update_button)
    qtbot.waitUntil(dialog.restart_button.isVisible)
    assert updater.applied == [BEHIND]
    assert dialog.message.text() == "Updated. Restart Media Tagger to use the new version."
    assert dialog.close_button.text() == "Close"
    with qtbot.waitSignal(dialog.restart_requested, timeout=1000):
        _click(qtbot, dialog.restart_button)


def test_once_updated_it_stays_so_until_the_restart(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    _update(qtbot, dialog)
    qtbot.waitUntil(dialog.restart_button.isVisible)
    dialog.start()
    assert updater.checks == 1
    assert dialog.restart_button.isVisible()


def test_work_in_the_way_is_explained_and_no_update_offered(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    updater.status = replace(BEHIND, blocker="/checkout is on work, not main.")
    dialog.start()
    qtbot.waitUntil(dialog.note.isVisible)
    assert dialog.message.text() == "An update is available."
    assert dialog.note.text() == "/checkout is on work, not main."
    assert not dialog.update_button.isVisible()
    assert dialog.close_button.text() == "Close"


def test_nothing_new_says_up_to_date(qtbot: QtBot, dialog: UpdateDialog, updater: Updater) -> None:
    updater.status = replace(BEHIND, target=BEHIND.current, available=False)
    dialog.start()
    qtbot.waitUntil(lambda: dialog.message.text() == "Media Tagger is up to date.")
    assert not dialog.update_button.isVisible() and not dialog.retry_button.isVisible()
    assert dialog.close_button.text() == "Close"


def test_a_failed_check_says_why_and_can_be_tried_again(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    updater.status = UpdateError("Couldn't get main from https://example.com: no network")
    dialog.start()
    qtbot.waitUntil(dialog.retry_button.isVisible)
    assert dialog.message.text() == "Couldn't get main from https://example.com: no network"
    updater.status = BEHIND
    _click(qtbot, dialog.retry_button)
    qtbot.waitUntil(dialog.update_button.isVisible)


def test_a_failed_update_says_why(qtbot: QtBot, dialog: UpdateDialog, updater: Updater) -> None:
    updater.outcome = UpdateError("pip couldn't install Media Tagger: no space left")
    _update(qtbot, dialog)
    qtbot.waitUntil(dialog.retry_button.isVisible)
    assert dialog.message.text() == "The update didn't finish."
    assert dialog.note.text() == "pip couldn't install Media Tagger: no space left"


def test_an_installation_that_cant_update_itself_says_how(
    dialog: UpdateDialog, updater: Updater
) -> None:
    updater.installation = Installation(Method.PACKAGE)
    dialog.start()
    assert "make deb" in dialog.message.text()
    assert updater.checks == 0
    assert not dialog.update_button.isVisible()
