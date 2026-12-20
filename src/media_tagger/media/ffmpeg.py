"""ffprobe and ffmpeg, run as subprocesses.

A separate process rather than a second FFmpeg loaded into the app: a file that crashes or
hangs the decoder costs one thumbnail instead of the session, and a timeout really stops it.
Both tools are optional; without them videos still play, they just get no thumbnail.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

PROBE_TIMEOUT = 10.0
GRAB_TIMEOUT = 20.0


@functools.cache
def find_tool(name: str) -> str | None:
    """The tool installed beside this Python first (a conda env ships its own), then PATH."""
    bundled = Path(sys.prefix) / "bin" / name
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return str(bundled)
    return shutil.which(name)


@dataclass(frozen=True, slots=True)
class VideoInfo:
    width: int
    height: int
    #: Frames per second; 0.0 when the file does not say.
    fps: float
    #: Seconds; 0.0 when unknown.
    duration: float
    #: 0 when unknown.
    frames: int
    codec: str


def probe(path: Path, timeout: float = PROBE_TIMEOUT) -> VideoInfo | None:
    tool = find_tool("ffprobe")
    if tool is None:
        return None
    output = _run(
        [
            tool, "-v", "error", "-select_streams", "v:0",
            "-show_entries",
            "stream=codec_name,width,height,avg_frame_rate,r_frame_rate,nb_frames,duration"
            ":format=duration",
            "-of", "json", _input(path),
        ],
        timeout,
    )  # fmt: skip
    if output is None:
        return None
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return None
    streams = data.get("streams") if isinstance(data, dict) else None
    if not streams:
        return None
    stream: dict[str, Any] = streams[0]
    fps = _rate(stream.get("avg_frame_rate")) or _rate(stream.get("r_frame_rate"))
    duration = _number(stream.get("duration")) or _number(data.get("format", {}).get("duration"))
    frames = int(_number(stream.get("nb_frames"))) or round(duration * fps)
    return VideoInfo(
        width=int(_number(stream.get("width"))),
        height=int(_number(stream.get("height"))),
        fps=fps,
        duration=duration,
        frames=frames,
        codec=str(stream.get("codec_name") or ""),
    )


def grab_frame(path: Path, at: float, max_side: int, timeout: float = GRAB_TIMEOUT) -> bytes | None:
    """One frame near ``at`` seconds as JPEG bytes, fitted within ``max_side`` pixels.

    Falls back to the first frame when ``at`` is past the end of a short clip.
    """
    tool = find_tool("ffmpeg")
    if tool is None:
        return None
    scale = f"scale={max_side}:{max_side}:force_original_aspect_ratio=decrease:force_divisible_by=2"
    for seconds in dict.fromkeys((max(at, 0.0), 0.0)):
        output = _run(
            [
                tool, "-nostdin", "-v", "error", "-ss", f"{seconds:.3f}", "-i", _input(path),
                "-map", "0:v:0", "-frames:v", "1", "-vf", scale,
                "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "pipe:1",
            ],
            timeout,
        )  # fmt: skip
        if output:
            return output
    return None


def _input(path: Path) -> str:
    # The file: protocol keeps a name containing ":" from being read as some other protocol.
    return f"file:{path.absolute()}"


def _run(command: list[str], timeout: float) -> bytes | None:
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        log.warning("%s timed out after %.0f s", Path(command[0]).name, timeout)
        return None
    except OSError as error:
        log.warning("couldn't run %s: %s", command[0], error)
        return None
    if result.returncode != 0:
        log.debug("%s failed: %s", Path(command[0]).name, result.stderr.decode(errors="replace"))
        return None
    return result.stdout


def _rate(value: Any) -> float:
    if not isinstance(value, str) or "/" not in value:
        return _number(value)
    numerator, _, denominator = value.partition("/")
    top, bottom = _number(numerator), _number(denominator)
    return top / bottom if bottom else 0.0


def _number(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if number == number and number not in (float("inf"), float("-inf")) else 0.0
