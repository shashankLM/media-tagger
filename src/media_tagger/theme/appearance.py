"""What the user chose about the look, and the pixel sizes that follow from it.

Zoom scales everything: fonts, padding, icons, scroll bars and the canvas overlay, so a
widget never sizes itself in raw pixels. It asks ``Metrics.px`` (or ``pad`` for spacing,
which density also scales).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum

from media_tagger.theme.palettes import DEFAULT_FAMILY, FAMILIES

MIN_SCALE = 0.5
MAX_SCALE = 3.0
SCALE_STEP = 0.1
MIN_FONT_PT = 6.0
MAX_FONT_PT = 24.0


class Density(Enum):
    COMPACT = "compact"
    COMFORTABLE = "comfortable"
    SPACIOUS = "spacious"

    @property
    def factor(self) -> float:
        return {"compact": 0.7, "comfortable": 1.0, "spacious": 1.35}[self.value]


class Backdrop(Enum):
    """What the canvas shows around (and through) the media."""

    THEME = "theme"
    BLACK = "black"
    GRAY = "gray"
    CHECKER = "checker"


@dataclass(frozen=True, slots=True)
class Appearance:
    family: str = DEFAULT_FAMILY
    dark: bool = True
    scale: float = 1.0
    #: Empty means the desktop's own UI font.
    font_family: str = ""
    font_size: float = 10.0
    density: Density = Density.COMFORTABLE
    backdrop: Backdrop = Backdrop.THEME

    def normalized(self) -> Appearance:
        return replace(
            self,
            family=self.family if self.family in FAMILIES else DEFAULT_FAMILY,
            scale=round(min(max(self.scale, MIN_SCALE), MAX_SCALE), 2),
            font_size=min(max(self.font_size, MIN_FONT_PT), MAX_FONT_PT),
        )

    def zoomed(self, steps: int) -> Appearance:
        return replace(self, scale=self.scale + steps * SCALE_STEP).normalized()


@dataclass(frozen=True, slots=True)
class Metrics:
    scale: float
    density: float
    font_pt: float

    @classmethod
    def of(cls, appearance: Appearance) -> Metrics:
        return cls(appearance.scale, appearance.density.factor, appearance.font_size)

    def px(self, value: float) -> int:
        """``value`` design pixels at the current zoom; never less than one."""
        return max(1, round(value * self.scale))

    def pad(self, value: float) -> int:
        """Spacing: zoom and density both apply."""
        return max(0, round(value * self.scale * self.density))

    def pt(self, factor: float = 1.0) -> float:
        """A font size, relative to the base size, at the current zoom."""
        return round(self.font_pt * factor * self.scale, 1)
