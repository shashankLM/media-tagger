"""The application style sheet, filled in from a palette and the current metrics.

The style sheet only dresses what a palette cannot: padding, radii, scroll bars, sliders,
tabs and menus. Check boxes, radio buttons and combo-box arrows are left to the Fusion
style, which draws them from the QPalette; styling them here would mean shipping images.

Object names used by widgets: ``Panel`` (a side panel), ``PanelTitle`` (its caption),
``Dim`` (secondary text), ``Primary`` (the main button of a dialog), ``Transport`` (the
bar under the canvas), ``Badge`` (a small rounded label).
"""

from __future__ import annotations

from dataclasses import asdict
from string import Template

from media_tagger.theme.appearance import Metrics
from media_tagger.theme.palettes import Palette

_TEMPLATE = Template("""
QMainWindow, QDialog { background: $window; }
QWidget#Panel { background: $panel; }
QWidget#Transport { background: $panel; border-top: 1px solid $border; }
QLabel#PanelTitle {
    color: $text_dim; font-size: ${caption_pt}pt; font-weight: 600;
    padding: ${pad_m}px ${pad_m}px ${pad_s}px ${pad_m}px;
}
QLabel#Dim { color: $text_dim; }
QLabel#Badge {
    background: $raised; color: $text_dim; border: 1px solid $border;
    border-radius: ${radius_s}px; padding: 0 ${pad_s}px;
}

QMenuBar { background: $window; border-bottom: 1px solid $border; padding: ${pad_xs}px; }
QMenuBar::item { background: transparent; padding: ${pad_s}px ${pad_m}px; border-radius: ${radius_s}px; }
QMenuBar::item:selected, QMenuBar::item:pressed { background: $raised; }
QMenu { background: $raised; border: 1px solid $border; padding: ${pad_s}px; }
QMenu::item { padding: ${pad_s}px ${pad_l}px ${pad_s}px ${pad_m}px; border-radius: ${radius_s}px; }
QMenu::item:selected { background: $accent; color: $on_accent; }
QMenu::item:disabled { color: $text_dim; }
QMenu::separator { height: 1px; background: $border; margin: ${pad_s}px ${pad_m}px; }

QStatusBar { background: $window; border-top: 1px solid $border; color: $text_dim; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $text_dim; padding: 0 ${pad_m}px; }

QToolTip {
    background: $raised; color: $text; border: 1px solid $border;
    padding: ${pad_s}px ${pad_m}px;
}

QPushButton {
    background: $raised; color: $text; border: 1px solid $border;
    border-radius: ${radius}px; padding: ${pad_s}px ${pad_l}px; min-height: ${control}px;
}
QPushButton:hover { border-color: $accent; }
QPushButton:pressed, QPushButton:checked { background: $selection; color: $on_selection; }
QPushButton:disabled { color: $text_dim; }
QPushButton#Primary, QPushButton:default { background: $accent; color: $on_accent; border-color: $accent; }

QToolButton {
    background: transparent; border: 1px solid transparent; border-radius: ${radius}px;
    padding: ${pad_xs}px;
}
QToolButton:hover { background: $raised; border-color: $border; }
QToolButton:pressed { background: $selection; }
QToolButton:checked { background: $selection; border-color: $accent; }

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QKeySequenceEdit {
    background: $raised; color: $text; border: 1px solid $border; border-radius: ${radius}px;
    padding: ${pad_xs}px ${pad_m}px; min-height: ${control}px;
    selection-background-color: $accent; selection-color: $on_accent;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus,
QDoubleSpinBox:focus, QComboBox:focus, QKeySequenceEdit:focus { border-color: $accent; }
QSpinBox, QDoubleSpinBox { padding-right: ${arrow}px; }
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right; border: none; width: ${arrow}px;
}
QComboBox::down-arrow, QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: url("$arrow_down"); width: ${glyph}px; height: ${glyph}px;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: url("$arrow_up"); width: ${glyph}px; height: ${glyph}px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border; subcontrol-position: top right;
    width: ${arrow}px; border: none; background: transparent;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; subcontrol-position: bottom right;
    width: ${arrow}px; border: none; background: transparent;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {
    background: $selection; border-radius: ${radius_s}px;
}
QComboBox QAbstractItemView {
    background: $raised; border: 1px solid $border; outline: 0;
    selection-background-color: $accent; selection-color: $on_accent;
}

QListView, QTreeView, QTableView {
    background: $panel; color: $text; border: none; outline: 0;
    selection-background-color: $selection; selection-color: $on_selection;
}
QTableView { gridline-color: $border; }
QListWidget#Contents { padding: ${pad_s}px; }
QListWidget#Contents::item { padding: ${pad_s}px ${pad_m}px; border-radius: ${radius_s}px; }
QListWidget#Contents::item:hover { background: $raised; }
QListWidget#Contents::item:selected { background: $selection; color: $on_selection; }
QHeaderView::section {
    background: $panel; color: $text_dim; border: none; border-bottom: 1px solid $border;
    padding: ${pad_s}px ${pad_m}px;
}

QScrollBar:vertical { background: transparent; width: ${scrollbar}px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: ${scrollbar}px; margin: 0; }
QScrollBar::handle:vertical {
    background: $border; border-radius: ${scroll_radius}px; min-height: ${scroll_min}px;
    margin: ${scroll_margin}px;
}
QScrollBar::handle:horizontal {
    background: $border; border-radius: ${scroll_radius}px; min-width: ${scroll_min}px;
    margin: ${scroll_margin}px;
}
QScrollBar::handle:hover { background: $text_dim; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QSlider::groove:horizontal { height: ${groove}px; background: $border; border-radius: ${groove_radius}px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: ${groove_radius}px; }
QSlider::handle:horizontal {
    background: $text; width: ${handle}px; height: ${handle}px;
    margin: -${handle_overhang}px 0; border-radius: ${handle_radius}px;
}
QSlider::handle:horizontal:hover { background: $accent; }

QSplitter::handle { background: $window; }
QSplitter::handle:horizontal { width: ${splitter}px; }
QSplitter::handle:vertical { height: ${splitter}px; }
QSplitter::handle:hover { background: $border; }

QTabWidget::pane { border: 1px solid $border; border-radius: ${radius}px; background: $panel; top: -1px; }
QTabBar::tab {
    background: transparent; color: $text_dim; border: none;
    border-bottom: ${tab_line}px solid transparent; padding: ${pad_s}px ${pad_l}px;
}
QTabBar::tab:selected { color: $text; border-bottom-color: $accent; }
QTabBar::tab:hover { color: $text; }

QGroupBox {
    border: 1px solid $border; border-radius: ${radius}px;
    margin-top: ${group_top}px; padding: ${pad_m}px ${pad_m}px ${pad_s}px ${pad_m}px;
}
QGroupBox::title { subcontrol-origin: margin; left: ${pad_m}px; padding: 0 ${pad_s}px; color: $text_dim; }

QCheckBox, QRadioButton { spacing: ${pad_m}px; }

QProgressBar {
    background: $raised; border: 1px solid $border; border-radius: ${radius_s}px;
    text-align: center; color: $text; max-height: ${progress}px;
}
QProgressBar::chunk { background: $accent; border-radius: ${radius_s}px; }
""")


def stylesheet(palette: Palette, metrics: Metrics, *, arrow_down: str, arrow_up: str) -> str:
    """The style sheet; ``arrow_down`` and ``arrow_up`` are image paths for drop-down arrows."""
    px, pad = metrics.px, metrics.pad
    handle = px(14)
    groove = px(4)
    return _TEMPLATE.substitute(
        asdict(palette),
        caption_pt=metrics.pt(0.85),
        pad_xs=pad(2),
        pad_s=pad(4),
        pad_m=pad(8),
        pad_l=pad(14),
        radius=px(6),
        radius_s=px(4),
        control=px(22),
        arrow=px(20),
        glyph=px(10),
        arrow_down=arrow_down,
        arrow_up=arrow_up,
        scrollbar=px(11),
        scroll_radius=px(3),
        scroll_min=px(28),
        scroll_margin=px(2),
        groove=groove,
        groove_radius=max(1, groove // 2),
        handle=handle,
        handle_radius=handle // 2,
        handle_overhang=(handle - groove) // 2,
        splitter=px(5),
        tab_line=px(2),
        group_top=px(14),
        progress=px(16),
    )
