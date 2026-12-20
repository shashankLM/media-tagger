"""A video whose every frame shows its own number, to check seeking lands where it should."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PySide6.QtGui import QImage

FPS = 30
FRAMES = 90
WIDTH, HEIGHT = 320, 64

#: Eight vertical bands, least significant bit on the left, white for 1.
_NUMBERED_FRAMES = r"geq=lum='255*mod(floor(N/pow(2\,floor(X*8/W)))\,2)':cb=128:cr=128"


#: The open-GOP clip's second keyframe is decoded at 1.0 s and shown as frame 33; frames 30-32
#: are decoded after it but need the GOP before, so no seek can show them.
OPEN_GOP_KEYFRAME = 33


def make_numbered_clip(ffmpeg: str, out: Path, *, closed_gop: bool = True) -> Path:
    """3 s at 30 fps, a keyframe every 30 frames, and B-frames, as real files have.

    MPEG-4 Part 2 because every ffmpeg build can encode it, unlike H.264. Its encoder makes
    open GOPs unless told otherwise, and closed GOPs need scene-cut keyframes off.
    """
    gop = ["-flags", "+cgop", "-sc_threshold", "1000000000"] if closed_gop else []
    subprocess.run(
        [
            ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi",
            "-i", f"color=black:s={WIDTH}x{HEIGHT}:r={FPS}:d={FRAMES / FPS}",
            "-vf", _NUMBERED_FRAMES, "-c:v", "mpeg4", "-q:v", "2", "-g", "30", "-bf", "2",
            *gop, "-pix_fmt", "yuv420p", str(out),
        ],
        check=True,
    )  # fmt: skip
    return out


def frame_number(image: QImage) -> int:
    number = 0
    for bit in range(8):
        x = int((bit + 0.5) * image.width() / 8)
        if image.pixelColor(x, image.height() // 2).value() > 128:
            number |= 1 << bit
    return number
