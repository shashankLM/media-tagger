"""Writing the open folder's crop rule, tried on the frame on show as you type."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtGui import QFontDatabase, QFontMetricsF
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from media_tagger.core.crop import CropRule, CropRuleError
from media_tagger.theme.manager import ThemeManager

EXAMPLE = """\
# Left half of side-by-side video, twice as wide as 16:9
is_sbs = (W * 720) / (H * 1280) == 2
if is_sbs:
    right = W // 2
"""
HELP = (
    "W and H are the frame's width and height. Set left, top, right and bottom to the edges "
    "to keep; any you leave out stay at 0, 0, W and H. if, elif, else, and, or, not, min, "
    "max, abs, round and int work as in Python. Each folder keeps its own rule."
)


class CropRuleDialog(QDialog):
    def __init__(
        self,
        theme: ThemeManager,
        rule: CropRule | None,
        recent: Sequence[CropRule],
        frame: tuple[int, int] | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Crop rule")
        self._theme = theme
        self._frame = frame
        self._rule = rule

        self.recent_box = QComboBox()
        self.recent_box.setPlaceholderText("Recent rules and an example")
        for item in recent:
            self.recent_box.addItem(item.label, item)
        self.recent_box.addItem("Example: left half of side-by-side video", CropRule(EXAMPLE))
        self.recent_box.setCurrentIndex(-1)
        self.recent_box.activated.connect(self._load_choice)
        self.name_edit = QLineEdit(rule.name if rule is not None else "")
        self.name_edit.setPlaceholderText("Shown in View > Crop; the first line if left empty")
        self.rule_edit = QPlainTextEdit(rule.text if rule is not None else "")
        self.rule_edit.setPlaceholderText(EXAMPLE)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSizeF(theme.metrics.pt())
        self.rule_edit.setFont(font)
        self.rule_edit.setTabStopDistance(4 * QFontMetricsF(font).horizontalAdvance(" "))
        self.result = QLabel()
        self.result.setWordWrap(True)
        help_text = QLabel(HELP)
        help_text.setWordWrap(True)
        help_text.setObjectName("Dim")
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._apply = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._apply.setText("Apply to this folder")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        form = QFormLayout()
        form.addRow("Start from", self.recent_box)
        form.addRow("Name", self.name_edit)
        layout = QVBoxLayout(self)
        layout.addWidget(help_text)
        layout.addLayout(form)
        layout.addWidget(self.rule_edit, 1)
        layout.addWidget(self.result)
        layout.addWidget(self.buttons)
        self.resize(theme.metrics.px(560), theme.metrics.px(460))

        self.rule_edit.textChanged.connect(self._check)
        self.name_edit.textChanged.connect(self._check)
        self._check()

    def rule(self) -> CropRule | None:
        """The rule as written; None when the text is empty, which means no crop."""
        return self._rule

    def _load_choice(self, index: int) -> None:
        choice = self.recent_box.itemData(index)
        if isinstance(choice, CropRule):
            self.name_edit.setText(choice.name)
            self.rule_edit.setPlainText(choice.text)

    def _check(self) -> None:
        text = self.rule_edit.toPlainText()
        if not text.strip():
            self._rule = None
            self._apply.setEnabled(True)
            self._show("No rule: every frame shows whole.")
            return
        try:
            self._rule = CropRule(text, self.name_edit.text().strip())
        except CropRuleError as error:
            self._rule = None
            self._apply.setEnabled(False)
            self._show(str(error), failed=True)
            return
        self._apply.setEnabled(True)
        self._try_on_frame(self._rule)

    def _try_on_frame(self, rule: CropRule) -> None:
        hint = ""
        if rule.unused:
            names = ", ".join(rule.unused)
            verb = "is" if len(rule.unused) == 1 else "are"
            hint = f" {names} {verb} set but never used: the crop comes from left, top, right and bottom."
        if self._frame is None:
            self._show("Open a picture or video to try the rule on it." + hint)
            return
        width, height = self._frame
        try:
            box = rule.box(width, height)
        except CropRuleError as error:
            self._show(f"On this {width} × {height} frame: {error}." + hint, failed=True)
            return
        if (box.width, box.height) == (width, height):
            self._show(f"On this {width} × {height} frame it keeps the whole frame." + hint)
        else:
            self._show(
                f"On this {width} × {height} frame: left {box.left}, top {box.top}, "
                f"right {box.right}, bottom {box.bottom}, showing {box.width} × {box.height}."
                + hint
            )

    def _show(self, text: str, *, failed: bool = False) -> None:
        self.result.setText(text)
        self.result.setStyleSheet(f"color: {self._theme.palette.danger};" if failed else "")
