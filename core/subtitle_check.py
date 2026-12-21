"""Find subtitle lines that a negative sync would push before 0:00.

mkvmerge drops a subtitle entry whose shifted start time is negative — the
whole line, even when most of it would still be on screen.  Before muxing we
read the start times of the first few seconds of each source subtitle track
and report the lines that will be lost.
"""

from __future__ import annotations

import subprocess
import sys
from typing import List

from .tool_paths import resolve_tool_path

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def lost_line_starts(start_times_s: List[float], delay_ms: int, factor: float = 1.0) -> List[float]:
    """Start times (in the source, seconds) of lines that end up before 0:00.

    mkvmerge maps a timestamp t to ``t * factor + delay``.
    """
    return [t for t in start_times_s if t * factor * 1000.0 + delay_ms < 0]


def subtitle_start_times(
    mkv_path: str,
    subtitle_ordinal: int,
    until_s: float,
    ffprobe_path: str = "ffprobe",
) -> List[float]:
    """Start times (s) of subtitle packets in the first ``until_s`` seconds.

    ``subtitle_ordinal`` is the track's position among the file's subtitle
    tracks (0 = first subtitle track), which is how ffprobe addresses it.
    """
    ffprobe_path = resolve_tool_path(ffprobe_path, "ffprobe")
    try:
        result = subprocess.run(
            [
                ffprobe_path,
                "-v", "error",
                "-select_streams", f"s:{subtitle_ordinal}",
                "-read_intervals", f"%+{max(1.0, until_s):.3f}",
                "-show_entries", "packet=pts_time",
                "-of", "csv=p=0",
                mkv_path,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=_NO_WINDOW,
        )
    except (FileNotFoundError, OSError):
        raise RuntimeError(f"ffprobe not found at '{ffprobe_path}'.")
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed:\n{result.stderr.strip()}")
    times: List[float] = []
    for line in result.stdout.splitlines():
        line = line.strip().rstrip(",")
        try:
            t = float(line)
        except ValueError:
            continue
        if t <= until_s:
            times.append(t)
    return times


def format_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:04.1f}"
