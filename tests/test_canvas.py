"""The canvas: zoom about a point, zoom limits, staying on screen, and what each mode shows."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from pytestqt.qtbot import QtBot

from media_tagger.core.crop import CropRule
from media_tagger.theme.manager import ThemeManager
from media_tagger.ui.canvas import MediaCanvas

pytestmark = pytest.mark.gui

RED, BLUE, GRAY = "#ff0000", "#0000ff", "#808080"


@pytest.fixture
def canvas(qtbot: QtBot, theme: ThemeManager) -> MediaCanvas:
    canvas = MediaCanvas(theme)
    qtbot.addWidget(canvas)
    canvas.resize(400, 400)
    return canvas


def _image(width: int, height: int, color: str = GRAY) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    return image


def _halves(width: int, height: int) -> QImage:
    """Red on the left half, blue on the right."""
    image = _image(width, height, BLUE)
    painter = QPainter(image)
    painter.fillRect(0, 0, width // 2, height, QColor(RED))
    painter.end()
    return image


def _color_at(canvas: MediaCanvas, x: int, y: int) -> str:
    return canvas.grab().toImage().pixelColor(x, y).name()


def test_a_new_picture_fits_the_canvas(canvas: MediaCanvas) -> None:
    canvas.show_image(_image(800, 400), new_media=True)
    assert canvas.zoom_label() == "Fit 50%"


def test_zooming_keeps_the_point_under_the_pointer_still(canvas: MediaCanvas) -> None:
    # Fitted, the 400 × 200 picture spans x 0–400 and its red/blue edge is at x 200.
    canvas.show_image(_halves(400, 200), new_media=True)
    canvas.zoom_by(2.0, QPointF(100, 200))
    assert canvas.zoom_label() == "200%"
    # Picture x 100 stays under the pointer at 100, which puts the edge (x 200) at 300.
    assert _color_at(canvas, 295, 200) == RED
    assert _color_at(canvas, 305, 200) == BLUE


def test_zooming_in_on_the_margin_does_not_push_the_picture_off(canvas: MediaCanvas) -> None:
    canvas.show_image(_image(400, 200), new_media=True)
    canvas.zoom_by(2.0, QPointF(200, 10))
    assert _color_at(canvas, 200, 2) == GRAY
    assert _color_at(canvas, 200, 397) == GRAY


def test_zoom_stops_at_a_quarter_of_fit_and_at_32x(canvas: MediaCanvas) -> None:
    canvas.show_image(_image(400, 200), new_media=True)
    canvas.zoom_by(1 / 1000)
    assert canvas.zoom_label() == "25%"
    canvas.zoom_by(10**6)
    assert canvas.zoom_label() == "3200%"


def test_a_next_video_frame_keeps_the_zoom(canvas: MediaCanvas) -> None:
    canvas.show_image(_image(400, 200), new_media=True)
    canvas.zoom_by(2.0)
    canvas.show_image(_image(400, 200), new_media=False)
    assert canvas.zoom_label() == "200%"
    canvas.show_image(_image(400, 200), new_media=True)
    assert canvas.zoom_label() == "Fit 100%"


def test_double_click_switches_between_fit_and_actual_size(
    qtbot: QtBot, canvas: MediaCanvas
) -> None:
    canvas.show_image(_image(800, 400), new_media=True)
    with qtbot.waitSignal(canvas.zoom_changed) as zoomed:
        qtbot.mouseDClick(canvas, Qt.MouseButton.LeftButton)
    assert zoomed.args == ["100%"]
    qtbot.mouseDClick(canvas, Qt.MouseButton.LeftButton)
    assert canvas.zoom_label() == "Fit 50%"


def test_a_message_replaces_the_picture(canvas: MediaCanvas) -> None:
    canvas.show_image(_image(10, 10), new_media=True)
    canvas.show_message("No images or videos here", "/media")
    assert canvas.image is None
    assert canvas.message == "No images or videos here"
    assert canvas.zoom_label() == ""


def test_a_crop_rule_shows_and_fits_only_its_part_of_the_picture(
    canvas: MediaCanvas, qtbot: QtBot
) -> None:
    canvas.show_image(_halves(400, 200), new_media=True)
    assert _color_at(canvas, 300, 200) == BLUE
    with qtbot.waitSignal(canvas.crop_changed):
        canvas.set_crop_rule(CropRule("right = W // 2"))
    assert canvas.crop == QRect(0, 0, 200, 200)
    assert canvas.zoom_label() == "Fit 200%"
    assert _color_at(canvas, 300, 200) == RED
    canvas.set_crop_rule(None)
    assert canvas.crop is None
    assert canvas.zoom_label() == "Fit 100%"


def test_a_rule_that_keeps_the_whole_frame_crops_nothing(canvas: MediaCanvas) -> None:
    canvas.show_image(_halves(400, 200), new_media=True)
    canvas.set_crop_rule(CropRule("if W == H:\n    right = W // 2"))
    assert canvas.crop is None and canvas.crop_error == ""


def test_a_failing_rule_shows_the_whole_frame_and_says_why(
    canvas: MediaCanvas, qtbot: QtBot
) -> None:
    canvas.show_image(_halves(400, 200), new_media=True)
    with qtbot.waitSignal(canvas.crop_changed):
        canvas.set_crop_rule(CropRule("right = W // (H - H)"))
    assert canvas.crop is None
    assert canvas.crop_error == "Line 1: division by zero"
    assert _color_at(canvas, 300, 200) == BLUE


def test_the_rule_runs_again_only_for_a_new_frame_size(canvas: MediaCanvas, qtbot: QtBot) -> None:
    canvas.set_crop_rule(CropRule("right = W // 2"))
    with qtbot.waitSignal(canvas.crop_changed):
        canvas.show_image(_halves(400, 200), new_media=True)
    with qtbot.assertNotEmitted(canvas.crop_changed):
        canvas.show_image(_halves(400, 200), new_media=False)
        canvas.show_loading()
        canvas.show_image(_halves(400, 200), new_media=True)
    with qtbot.waitSignal(canvas.crop_changed):
        canvas.show_image(_halves(200, 200), new_media=True)
    assert canvas.crop == QRect(0, 0, 100, 200)
