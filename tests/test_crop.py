"""Crop rules: the frame's size in, the crop's edges out, and nothing else within reach."""

from __future__ import annotations

import re
import time

import pytest

from media_tagger.core.crop import (
    LABEL_LENGTH,
    MAX_RULE_LENGTH,
    CropBox,
    CropRule,
    CropRuleError,
)

SIDE_BY_SIDE = """\
is_sbs = ((W*720)/(H*1280)) == 2
if is_sbs:
    right = W//2
"""


def test_the_side_by_side_rule_keeps_the_left_half_of_double_width_frames() -> None:
    rule = CropRule(SIDE_BY_SIDE)
    assert rule.box(2560, 720) == CropBox(0, 0, 1280, 720)
    assert rule.box(1920, 1080) == CropBox(0, 0, 1920, 1080)


def test_edges_left_alone_keep_the_whole_frame() -> None:
    assert CropRule("").box(640, 480) == CropBox(0, 0, 640, 480)
    assert CropRule("# nothing yet\n").box(640, 480) == CropBox(0, 0, 640, 480)


@pytest.mark.parametrize(
    ("text", "size", "box"),
    [
        ("left, right = W // 4, W - W // 4", (400, 100), CropBox(100, 0, 300, 100)),
        ("if W > H:\n    right = H\nelse:\n    bottom = W", (300, 200), CropBox(0, 0, 200, 200)),
        ("if W > H:\n    right = H\nelse:\n    bottom = W", (200, 300), CropBox(0, 0, 200, 200)),
        (
            "if W == 1:\n    pass\nelif W > 2 * H:\n    right = W // 2",
            (500, 100),
            CropBox(0, 0, 250, 100),
        ),
        ("top = 10\ntop += 5\nbottom -= top", (100, 100), CropBox(0, 15, 100, 85)),
        ("right = W // 2 if W >= 2 * H and not H == 0 else W", (400, 200), CropBox(0, 0, 200, 200)),
        (
            "right = max(1, min(W, round(W / 3)))\nbottom = abs(-H) - int(2.9)",
            (300, 50),
            CropBox(0, 0, 100, 48),
        ),
        ("left = 10 < W < 1000 and 7 or 0", (500, 10), CropBox(7, 0, 500, 10)),
        ("left = 10 < W < 1000 and 7 or 0", (5000, 10), CropBox(0, 0, 5000, 10)),
        ("top = left = H % 7", (10, 10), CropBox(3, 3, 10, 10)),
    ],
)
def test_rules_work_out_edges_the_way_python_would(
    text: str, size: tuple[int, int], box: CropBox
) -> None:
    assert CropRule(text).box(*size) == box


def test_fractions_round_and_edges_stay_inside_the_frame() -> None:
    assert CropRule("left = W / 3\nright = W + 50\ntop = -5").box(100, 60) == CropBox(
        33, 0, 100, 60
    )


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("right = W //", "Line 2: invalid syntax"),
        ("import os", "import can't be used"),
        ("right = W.bit_length()", "only min, max, abs, round, int can be called"),
        ("right = W.real", "attributes (a.b) can't be used"),
        ("right = open('rule')", "only min, max, abs, round, int can be called"),
        ("right = 'W'", "only numbers, True and False"),
        ("for i in (1, 2):\n    pass", "loops can't be used"),
        ("right = W ** 2", "only + - * / // and %"),
        ("right = W << 1", "only + - * / // and %"),
        ("right = ~W", "only -, + and not"),
        ("right = W if W in (1, 2) else H", "only == != < <= > and >="),
        ("right = round(W, ndigits=1)", "with plain arguments"),
        ("right = round(W, -1000000000)", "round takes one value"),
        ("right = [W][0]", "indexing (a[b]) can't be used"),
        ("W = 10", "W is the frame's width and can't be changed"),
        ("H += 1", "H is the frame's height and can't be changed"),
        ("W // 2", "keeps it nowhere"),
        ("def f():\n    pass", "def can't be used"),
    ],
)
def test_anything_outside_the_small_language_is_refused_with_its_line(
    text: str, message: str
) -> None:
    with pytest.raises(CropRuleError, match=re.escape(message)) as caught:
        CropRule("# keep the left half\n" + text)
    assert caught.value.line == 2


def test_a_failure_on_a_frame_names_its_line() -> None:
    with pytest.raises(CropRuleError, match="Line 3: division by zero"):
        CropRule("half = 0\nif W > 0:\n    right = W // half").box(100, 100)
    with pytest.raises(CropRuleError, match="Line 1: x2 hasn't been set"):
        CropRule("right = x2").box(100, 100)


def test_an_empty_crop_is_an_error() -> None:
    with pytest.raises(CropRuleError, match="the crop is empty: left 100"):
        CropRule("left = W").box(100, 100)


def test_edges_must_be_numbers() -> None:
    with pytest.raises(CropRuleError, match="right must be a number, not True"):
        CropRule("right = W > 10").box(100, 100)
    with pytest.raises(CropRuleError, match=re.escape("right must be a number, not (100, 100)")):
        CropRule("right = W, H").box(100, 100)


def test_runaway_numbers_and_huge_rules_stop_at_once() -> None:
    started = time.monotonic()
    with pytest.raises(CropRuleError, match="a number got too big"):
        CropRule("x = W\n" + "x = x * x\n" * 40).box(100, 100)
    with pytest.raises(CropRuleError, match="arithmetic works on numbers only"):
        CropRule("x = (1, 2) * 1000000000000").box(100, 100)
    assert time.monotonic() - started < 1
    with pytest.raises(CropRuleError, match=str(MAX_RULE_LENGTH)):
        CropRule("#" * (MAX_RULE_LENGTH + 1))
    with pytest.raises(CropRuleError, match="nests too deeply"):
        CropRule("right = " + " + ".join(["1"] * 100))


def test_names_set_but_never_read_are_reported() -> None:
    assert CropRule("x2 = W // 2").unused == ("x2",)
    assert CropRule(SIDE_BY_SIDE).unused == ()
    assert CropRule("n = 2\nn += 1").unused == ()


def test_the_label_is_the_name_else_the_first_line() -> None:
    assert CropRule(SIDE_BY_SIDE, "Left half of SBS").label == "Left half of SBS"
    assert CropRule("# Left half\nright = W // 2").label == "Left half"
    assert CropRule("right = W // 2").label == "right = W // 2"
    long_label = CropRule("right = " + " + ".join(["W // 8"] * 8)).label
    assert len(long_label) == LABEL_LENGTH and long_label.endswith("…")


def test_rules_compare_by_text_and_name() -> None:
    assert CropRule(SIDE_BY_SIDE) == CropRule(SIDE_BY_SIDE)
    assert CropRule(SIDE_BY_SIDE, "a") != CropRule(SIDE_BY_SIDE, "b")
    assert len({CropRule(SIDE_BY_SIDE), CropRule(SIDE_BY_SIDE)}) == 1
