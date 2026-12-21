"""Help > Update Media Tagger…, from checking to the restart, with the updater stood in for."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.update_dialog import UpdateDialog
from media_tagger.update import Installation, Method, Status, UpdateError

pytestmark = pytest.mark.gui

CHECKOUT = Installation(Method.CHECKOUT, Path("/checkout"))
BEHIND = Status(CHECKOUT, "a" * 40, "b" * 40, available=True)
USER = Installation(
    Method.USER_INSTALL, installed="c" * 40, repo="https://example.com/o/r", version="0.2.0"
)
CURRENT = Status(USER, "0.2.0", "0.2.0", available=False)
OLDER = Status(USER, "0.2.0", "0.1.0", available=True)


class Updater:
    """Answers as each test sets it, keeping count of what it was asked."""

    def __init__(self) -> None:
        self.installation = CHECKOUT
        self.status: Status | UpdateError = BEHIND
        self.outcome: str | UpdateError = BEHIND.target
        self.checks = 0
        self.applied: list[Status] = []
        self.named: Status | UpdateError | None = None
        self.asked: list[str] = []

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

    def find(self, installation: Installation, typed: str) -> Status | None:
        self.asked.append(typed)
        if isinstance(self.named, UpdateError):
            raise self.named
        return self.named


@pytest.fixture
def updater() -> Updater:
    return Updater()


@pytest.fixture
def dialog(qtbot: QtBot, theme: ThemeManager, updater: Updater) -> UpdateDialog:
    dialog = UpdateDialog(
        theme, detect=updater.detect, check=updater.check, apply=updater.apply, find=updater.find
    )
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


def _texts(dialog: UpdateDialog) -> str:
    return " ".join(label.text() for label in dialog.findChildren(QLabel) if label.isVisible())


def _name(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater, typed: str, status: Status = CURRENT
) -> None:
    """Check, open the field for a version and type ``typed`` into it."""
    updater.installation, updater.status = USER, status
    dialog.start()
    qtbot.waitUntil(dialog.version_button.isVisible)
    assert not dialog.version_field.isVisible()
    _click(qtbot, dialog.version_button)
    assert dialog.version_field.isVisible() and not dialog.version_button.isVisible()
    qtbot.keyClicks(dialog.version_field, typed)


def test_a_version_without_a_release_gets_no_version_and_nothing_more(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    _name(qtbot, dialog, updater, "0.9")
    _click(qtbot, dialog.install_button)
    qtbot.waitUntil(lambda: dialog.note.text() == "No version “0.9”.")
    assert dialog.message.text() == "Media Tagger is up to date."
    assert dialog.version_field.isVisible() and dialog.version_field.text() == "0.9"
    assert updater.asked == ["0.9"] and updater.applied == []
    assert "0.2.0" not in _texts(dialog)


def test_a_release_named_is_installed_at_once_even_an_older_one(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    updater.named, updater.outcome = OLDER, "0.1.0"
    newer = replace(CURRENT, target="0.3.0", available=True)
    _name(qtbot, dialog, updater, "v0.1.0", status=newer)
    assert dialog.update_button.isVisible()
    assert dialog.install_button.isDefault() and not dialog.update_button.isDefault()
    qtbot.keyClick(dialog.version_field, Qt.Key.Key_Return)
    qtbot.waitUntil(dialog.restart_button.isVisible)
    assert updater.asked == ["v0.1.0"] and updater.applied == [OLDER]
    assert dialog.message.text() == "Updated. Restart Media Tagger to use the new version."


def test_opening_it_again_starts_over_without_the_version_typed(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    _name(qtbot, dialog, updater, "0.1.0", status=replace(CURRENT, target="0.3.0", available=True))
    dialog.close()
    dialog.start()
    dialog.show()
    qtbot.waitUntil(dialog.update_button.isVisible)
    assert dialog.version_button.isVisible() and not dialog.version_field.isVisible()
    assert dialog.version_field.text() == ""
    assert updater.asked == []


def test_escape_in_the_version_field_closes_the_dialog(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    _name(qtbot, dialog, updater, "0.1")
    qtbot.keyClick(dialog.version_field, Qt.Key.Key_Escape)
    assert not dialog.isVisible()
    assert updater.asked == []


def test_a_release_found_after_the_window_closed_isnt_installed(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    updater.named = OLDER
    _name(qtbot, dialog, updater, "0.1.0")
    _click(qtbot, dialog.install_button)
    dialog.shutdown()
    qtbot.wait(20)
    dialog.shutdown()
    assert updater.asked == ["0.1.0"] and updater.applied == []


def test_an_empty_name_asks_nothing(qtbot: QtBot, dialog: UpdateDialog, updater: Updater) -> None:
    _name(qtbot, dialog, updater, "  ")
    _click(qtbot, dialog.install_button)
    assert dialog.message.text() == "Media Tagger is up to date."
    assert updater.asked == [] and not dialog.note.isVisible()


def test_looking_for_a_release_that_fails_says_why(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    updater.named = UpdateError("Couldn't reach api.github.com: offline")
    _name(qtbot, dialog, updater, "0.1.0")
    _click(qtbot, dialog.install_button)
    qtbot.waitUntil(dialog.retry_button.isVisible)
    assert dialog.message.text() == "Couldn't reach api.github.com: offline"
    assert updater.applied == []


def test_the_user_install_can_name_a_release_while_an_update_waits(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    updater.installation, updater.status = USER, replace(CURRENT, target="0.3.0", available=True)
    dialog.start()
    qtbot.waitUntil(dialog.update_button.isVisible)
    assert dialog.version_button.isVisible()
    assert "0.3.0" not in _texts(dialog)


def test_a_local_build_says_so_and_offers_the_newest_release(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    updater.installation = replace(USER, local=True)
    updater.status = Status(updater.installation, "0.2.0", "0.2.0", available=True)
    dialog.start()
    qtbot.waitUntil(dialog.update_button.isVisible)
    assert dialog.message.text() == "This is a local build."
    assert dialog.version_button.isVisible()


def test_a_checkout_offers_no_version_by_name(
    qtbot: QtBot, dialog: UpdateDialog, updater: Updater
) -> None:
    dialog.start()
    qtbot.waitUntil(dialog.update_button.isVisible)
    assert not dialog.version_button.isVisible() and not dialog.version_field.isVisible()


def test_an_installation_that_cant_update_itself_says_how(
    dialog: UpdateDialog, updater: Updater
) -> None:
    updater.installation = Installation(Method.PACKAGE)
    dialog.start()
    assert "make deb" in dialog.message.text()
    assert updater.checks == 0
    assert not dialog.update_button.isVisible()
