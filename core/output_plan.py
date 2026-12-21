"""Planned structure of the output file: which tracks, in what order, with what properties.

The plan is an ordered list of :class:`OutputTrack` entries, one per track that
could end up in the output.  Each entry points back to a track in either the
target file (file index 0 on the mkvmerge command line) or the source file
(file index 1) and carries the user's edits: keep/drop, name, language and the
default / forced / commentary flags.  :func:`mkvmerge_args_for_plan` turns a
plan into the per-file mkvmerge options plus ``--track-order``.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass, replace
from typing import Iterable, List, Optional, Sequence, Tuple

from .tool_paths import resolve_tool_path
from .track_utils import _COMMENTARY_NAME_RE, _simplify_codec

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

TARGET_FILE = 0
SOURCE_FILE = 1

TRACK_TYPES = ("video", "audio", "subtitles")
SOURCE_TYPES = ("audio", "subtitles")     # what may be taken from the source file

MAX_EXTRA_OFFSET_MS = 600_000

_SHORT_CODECS = {
    "AVC/H.264/MPEG-4p10": "H.264",
    "HEVC/H.265/MPEG-H": "HEVC",
    "MPEG-1/2": "MPEG-2",
    "SubStationAlpha": "ASS",
    "SubRip/SRT": "SRT",
    "HDMV PGS": "PGS",
    "VobSub": "VobSub",
}

_LANGUAGE_RE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8})*$")


@dataclass(frozen=True)
class MediaTrack:
    """A track as identified by mkvmerge (any type)."""

    track_id: int
    type: str            # "video" | "audio" | "subtitles" | other mkvmerge types
    codec: str
    language: str
    name: str
    default: bool = False
    forced: bool = False
    commentary: bool = False
    channels: Optional[int] = None
    dimensions: str = ""

    @property
    def details(self) -> str:
        """Short human description: '5.1ch' for audio, '1920x1080' for video."""
        if self.type == "audio" and self.channels:
            return f"{self.channels}ch"
        if self.type == "video" and self.dimensions:
            return self.dimensions
        return ""


@dataclass
class OutputTrack:
    """One row of the output plan."""

    file_index: int      # TARGET_FILE or SOURCE_FILE
    track_id: int
    type: str
    codec: str
    details: str
    name: str
    language: str
    default: bool
    forced: bool
    commentary: bool
    keep: bool = True
    original_name: str = ""
    original_language: str = ""
    extra_offset_ms: int = 0     # optional manual adjustment on top of the detected offset (source rows)

    @property
    def key(self) -> Tuple[int, int]:
        return (self.file_index, self.track_id)

    @property
    def from_source(self) -> bool:
        return self.file_index == SOURCE_FILE


# ── Identification ────────────────────────────────────────────────────────────

def parse_identify_json(data: dict) -> List[MediaTrack]:
    tracks: List[MediaTrack] = []
    for t in data.get("tracks", []):
        props = t.get("properties", {})
        codec_id = props.get("codec_id", "")
        if codec_id.startswith("A_"):
            codec = _simplify_codec(codec_id)
        else:
            codec = t.get("codec", codec_id)
            codec = _SHORT_CODECS.get(codec, codec)
        tracks.append(
            MediaTrack(
                track_id=t["id"],
                type=t.get("type", ""),
                codec=codec or "unknown",
                language=props.get("language", "und") or "und",
                name=props.get("track_name", ""),
                default=bool(props.get("default_track", False)),
                forced=bool(props.get("forced_track", False)),
                commentary=bool(props.get("flag_commentary", False)),
                channels=props.get("audio_channels"),
                dimensions=props.get("pixel_dimensions", ""),
            )
        )
    return tracks


def identify_all_tracks(mkv_path: str, mkvmerge_path: str = "mkvmerge") -> List[MediaTrack]:
    """Identify every track (video, audio, subtitles…) in an MKV file."""
    mkvmerge_path = resolve_tool_path(mkvmerge_path, "mkvmerge")
    try:
        result = subprocess.run(
            [mkvmerge_path, "--identify", "--identification-format", "json", mkv_path],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=_NO_WINDOW,
        )
    except (FileNotFoundError, OSError):
        raise RuntimeError(
            f"mkvmerge not found at '{mkvmerge_path}'. "
            "Install MKVToolNix: https://mkvtoolnix.download/"
        )
    if result.returncode != 0:
        raise RuntimeError(f"mkvmerge --identify failed:\n{result.stderr.strip()}")
    return parse_identify_json(json.loads(result.stdout))


# ── Building / updating a plan ────────────────────────────────────────────────

def _output_track(file_index: int, t: MediaTrack, *, commentary: Optional[bool] = None) -> OutputTrack:
    return OutputTrack(
        file_index=file_index,
        track_id=t.track_id,
        type=t.type,
        codec=t.codec,
        details=t.details,
        name=t.name,
        language=t.language,
        default=t.default,
        forced=t.forced,
        commentary=t.commentary if commentary is None else commentary,
        original_name=t.name,
        original_language=t.language,
    )


def _insert_index_for_new(plan: Sequence[OutputTrack], track_type: str) -> int:
    """Where a newly added source track goes: after the last row of its type.

    With no row of that type yet, it goes after the last row of an earlier
    type (video < audio < subtitles), so audio still lands before subtitles.
    """
    rank = {t: i for i, t in enumerate(TRACK_TYPES)}
    my_rank = rank.get(track_type, len(TRACK_TYPES))
    last_same = last_before = -1
    for i, entry in enumerate(plan):
        r = rank.get(entry.type, len(TRACK_TYPES))
        if entry.type == track_type:
            last_same = i
        elif r < my_rank:
            last_before = i
    if last_same >= 0:
        return last_same + 1
    return last_before + 1


def is_commentary_media(t: MediaTrack) -> bool:
    return t.commentary or bool(_COMMENTARY_NAME_RE.search(t.name))


def default_source_subtitle_ids(source_tracks: Sequence[MediaTrack]) -> List[int]:
    """Source subtitles that are pre-selected: commentary subtitle tracks only."""
    return [t.track_id for t in source_tracks
            if t.type == "subtitles" and is_commentary_media(t)]


def build_default_plan(
    target_tracks: Sequence[MediaTrack],
    source_tracks: Sequence[MediaTrack],
) -> List[OutputTrack]:
    """Target tracks in file order; source audio after the target's audio, source
    subtitles after the target's subtitles."""
    plan = [_output_track(TARGET_FILE, t) for t in target_tracks if t.type in TRACK_TYPES]
    return sync_source_tracks(plan, source_tracks)


def sync_source_tracks(
    plan: Sequence[OutputTrack],
    source_tracks: Sequence[MediaTrack],
) -> List[OutputTrack]:
    """Return a plan whose source rows match ``source_tracks`` exactly.

    Rows for source tracks that are no longer selected are dropped; newly
    selected ones are inserted after the last row of the same type.  Existing
    rows (and the user's edits to them) are kept in place.  New source tracks
    start with the default flag off and keep their forced flag; their
    commentary flag is set when the track carries it or its name mentions
    "commentary".  Only audio and subtitle tracks are taken from the source.
    """
    source_tracks = [t for t in source_tracks if t.type in SOURCE_TYPES]
    wanted = {t.track_id: t for t in source_tracks}
    result = [e for e in plan if not e.from_source or e.track_id in wanted]
    present = {e.track_id for e in result if e.from_source}
    for t in source_tracks:
        if t.track_id in present:
            continue
        entry = _output_track(SOURCE_FILE, t, commentary=is_commentary_media(t))
        entry.default = False
        result.insert(_insert_index_for_new(result, t.type), entry)
    return result


def source_sync_ms(entry: OutputTrack, detected_offset_ms: int) -> int:
    """Total delay applied to a source track: detected offset plus its adjustment."""
    return detected_offset_ms + entry.extra_offset_ms


def set_default(plan: Sequence[OutputTrack], index: int, value: bool) -> None:
    """Set the default flag on one row; turning it on clears it on other rows of that type."""
    entry = plan[index]
    entry.default = value
    if value:
        for i, other in enumerate(plan):
            if i != index and other.type == entry.type:
                other.default = False


def move(plan: List[OutputTrack], rows: Iterable[int], delta: int) -> List[int]:
    """Move the given rows up (delta<0) or down (delta>0) by one step. Returns new row indexes."""
    rows = sorted(set(rows), reverse=delta > 0)
    moved: List[int] = []
    blocked = set()
    for r in rows:
        dest = r + delta
        if dest < 0 or dest >= len(plan) or dest in blocked:
            blocked.add(r)
            moved.append(r)
            continue
        plan[r], plan[dest] = plan[dest], plan[r]
        moved.append(dest)
    return sorted(moved)


# ── Validation ────────────────────────────────────────────────────────────────

def is_valid_language(code: str) -> bool:
    return bool(_LANGUAGE_RE.match(code.strip()))


def validate_plan(plan: Sequence[OutputTrack]) -> Tuple[List[str], List[str]]:
    """Return (errors, warnings) for a plan."""
    errors: List[str] = []
    warnings: List[str] = []
    kept = [e for e in plan if e.keep]
    if not kept:
        errors.append("The output would have no tracks.")
    for e in kept:
        if not is_valid_language(e.language):
            errors.append(
                f"Track {_label(e)}: '{e.language}' is not a valid language code "
                "(use e.g. eng, heb, en-US)."
            )
    if not any(e.type == "video" for e in kept) and any(e.type == "video" for e in plan):
        warnings.append("No video track is kept — the output will be audio/subtitles only.")
    for ttype in TRACK_TYPES:
        defaults = [e for e in kept if e.type == ttype and e.default]
        if len(defaults) > 1:
            warnings.append(f"More than one {ttype} track is marked default.")
    return errors, warnings


def _label(e: OutputTrack) -> str:
    origin = "source" if e.from_source else "target"
    return f"{origin} #{e.track_id}"


# ── mkvmerge arguments ────────────────────────────────────────────────────────

_SELECT_OPTS = {
    "video": ("--video-tracks", "--no-video"),
    "audio": ("--audio-tracks", "--no-audio"),
    "subtitles": ("--subtitle-tracks", "--no-subtitles"),
}


def _flag(v: bool) -> str:
    return "1" if v else "0"


def file_options(plan: Sequence[OutputTrack], file_index: int) -> List[str]:
    """Per-file mkvmerge options (track selection + per-track properties).

    For the target file, every type is restricted to the kept rows.  From the
    source file only the kept audio/subtitle rows are taken; video never is.
    """
    rows = [e for e in plan if e.file_index == file_index]
    kept = [e for e in rows if e.keep]
    args: List[str] = []
    for ttype in TRACK_TYPES:
        select, none = _SELECT_OPTS[ttype]
        ids = [str(e.track_id) for e in kept if e.type == ttype]
        all_of_type = [e for e in rows if e.type == ttype]
        if file_index == SOURCE_FILE and ttype not in SOURCE_TYPES:
            args.append(none)
        elif not ids:
            if all_of_type or file_index == SOURCE_FILE:
                args.append(none)
        elif len(ids) < len(all_of_type) or file_index == SOURCE_FILE:
            args += [select, ",".join(ids)]
    for e in kept:
        tid = e.track_id
        args += ["--track-name", f"{tid}:{e.name}"]
        args += ["--language", f"{tid}:{e.language.strip()}"]
        args += ["--default-track-flag", f"{tid}:{_flag(e.default)}"]
        args += ["--forced-display-flag", f"{tid}:{_flag(e.forced)}"]
        args += ["--commentary-flag", f"{tid}:{_flag(e.commentary)}"]
    return args


def track_order_arg(plan: Sequence[OutputTrack]) -> List[str]:
    order = ",".join(f"{e.file_index}:{e.track_id}" for e in plan if e.keep)
    return ["--track-order", order] if order else []


def describe_plan(plan: Sequence[OutputTrack], offset_ms: Optional[int] = None) -> List[str]:
    """Human-readable lines describing the planned output, for the log.

    With ``offset_ms``, source rows also show the total sync applied to them.
    """
    lines = []
    n = 0
    for e in plan:
        if not e.keep:
            continue
        flags = [f for f, on in (("default", e.default), ("forced", e.forced),
                                 ("commentary", e.commentary)) if on]
        origin = "source" if e.from_source else "target"
        name = f' "{e.name}"' if e.name else ""
        flag_txt = f"  [{', '.join(flags)}]" if flags else ""
        sync_txt = ""
        if e.from_source:
            if offset_ms is not None:
                sync_txt = f", sync {source_sync_ms(e, offset_ms):+d} ms"
            elif e.extra_offset_ms:
                sync_txt = f", offset adjustment {e.extra_offset_ms:+d} ms"
            if offset_ms is not None and e.extra_offset_ms:
                sync_txt += f" incl. {e.extra_offset_ms:+d} ms adjustment"
        lines.append(
            f"  {n}: {e.type:<9} {e.language:<5} {e.codec}{name}  "
            f"(from {origin} #{e.track_id}{sync_txt}){flag_txt}"
        )
        n += 1
    return lines


def copy_plan(plan: Sequence[OutputTrack]) -> List[OutputTrack]:
    return [replace(e) for e in plan]
