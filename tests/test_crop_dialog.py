"""The crop rule editor: tried on the frame on show as you type, refused while broken."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from pytestqt.qtbot import QtBot

from media_tagger.core.crop import CropRule
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.crop_dialog import EXAMPLE, CropRuleDialog

pytestmark = pytest.mark.gui

SIDE_BY_SIDE = "is_sbs = ((W*720)/(H*1280)) == 2\nif is_sbs:\n    right = W//2\n"


@pytest.fixture
def make_dialog(qtbot: QtBot, theme: ThemeManager):
    def make(
        rule: CropRule | None = None,
        recent: Sequence[CropRule] = (),
        frame: tuple[int, int] | None = (2560, 720),
    ) -> CropRuleDialog:
        dialog = CropRuleDialog(theme, rule, recent, frame)
        qtbot.addWidget(dialog)
        return dialog

    return make


def _apply_enabled(dialog: CropRuleDialog) -> bool:
    return dialog.buttons.button(dialog.buttons.StandardButton.Ok).isEnabled()


def test_the_rule_is_tried_on_the_frame_on_show(make_dialog) -> None:
    dialog = make_dialog()
    dialog.rule_edit.setPlainText(SIDE_BY_SIDE)
    assert dialog.result.text() == (
        "On this 2560 × 720 frame: left 0, top 0, right 1280, bottom 720, showing 1280 × 720."
    )
    assert dialog.rule() == CropRule(SIDE_BY_SIDE)
    assert _apply_enabled(dialog)


def test_a_broken_rule_names_its_line_and_cannot_be_applied(make_dialog) -> None:
    dialog = make_dialog()
    dialog.rule_edit.setPlainText("# keep the left half\nright = W.real")
    assert dialog.result.text() == "Line 2: attributes (a.b) can't be used in a crop rule"
    assert dialog.rule() is None
    assert not _apply_enabled(dialog)


def test_a_rule_that_fails_on_this_frame_says_so_but_can_still_be_applied(make_dialog) -> None:
    dialog = make_dialog(frame=(720, 720))
    dialog.rule_edit.setPlainText("right = W // (W - H)")
    assert dialog.result.text() == "On this 720 × 720 frame: Line 1: division by zero."
    assert _apply_enabled(dialog)


def test_names_set_but_never_used_get_a_hint(make_dialog) -> None:
    dialog = make_dialog(frame=(1920, 1080))
    dialog.rule_edit.setPlainText("x2 = W // 2")
    assert dialog.result.text() == (
        "On this 1920 × 1080 frame it keeps the whole frame. x2 is set but never used: "
        "the crop comes from left, top, right and bottom."
    )


def test_a_recent_rule_or_the_example_loads_with_its_name(make_dialog) -> None:
    left_half = CropRule("right = W // 2", "Left half")
    dialog = make_dialog(recent=[left_half])
    dialog.recent_box.activated.emit(0)
    assert (dialog.name_edit.text(), dialog.rule_edit.toPlainText()) == (
        "Left half",
        left_half.text,
    )
    assert dialog.rule() == left_half
    dialog.recent_box.activated.emit(1)
    assert dialog.rule_edit.toPlainText() == EXAMPLE
    assert dialog.rule() == CropRule(EXAMPLE)


def test_clearing_the_rule_means_no_crop(make_dialog) -> None:
    dialog = make_dialog(rule=CropRule("right = W // 2"))
    dialog.rule_edit.clear()
    assert dialog.rule() is None
    assert _apply_enabled(dialog)


def test_without_a_frame_on_show_it_says_so(make_dialog) -> None:
    dialog = make_dialog(frame=None)
    dialog.rule_edit.setPlainText("right = W // 2")
    assert dialog.result.text() == "Open a picture or video to try the rule on it."
