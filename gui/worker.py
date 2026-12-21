"""QThread worker — runs the full pipeline and emits progress signals."""

import threading
from typing import List, Optional

from PySide6.QtCore import QThread, Signal

from core.detect_offset import CancellationError, SyncResult
from core.output_plan import OutputTrack


class WorkerParams:
    def __init__(
        self,
        source_path: str,
        target_path: str,
        track_ids: List[int],
        output_path: str,
        sample_start: int = 120,
        sample_duration: int = 300,
        sample_rate: int = 8000,
        ffmpeg_path: str = "ffmpeg",
        ffprobe_path: str = "ffprobe",
        mkvmerge_path: str = "mkvmerge",
        dry_run: bool = False,
        src_ref_audio_index: int = 0,
        tgt_ref_audio_index: int = 0,
        min_ncc: float = 0.02,
        automatic_ncc: bool = True,
        output_plan: Optional[List[OutputTrack]] = None,
    ):
        self.source_path = source_path
        self.target_path = target_path
        self.track_ids = track_ids
        self.output_path = output_path
        self.sample_start = sample_start
        self.sample_duration = sample_duration
        self.sample_rate = sample_rate
        self.ffmpeg_path = ffmpeg_path
        self.ffprobe_path = ffprobe_path
        self.mkvmerge_path = mkvmerge_path
        self.dry_run = dry_run
        self.src_ref_audio_index = src_ref_audio_index
        self.tgt_ref_audio_index = tgt_ref_audio_index
        self.min_ncc = min_ncc
        self.automatic_ncc = automatic_ncc
        self.output_plan = output_plan


class PipelineWorker(QThread):
    # (message, level) where level is "info" | "success" | "warning" | "error"
    log = Signal(str, str)
    mux_progress = Signal(int)      # 0–100 percent during mkvmerge
    offset_detected = Signal(int)   # emitted with the final offset_ms after analysis
    # Emitted when abs(offset) > 30 000 ms; worker blocks until
    # set_large_offset_response() is called from the main thread.
    large_offset_query = Signal(int)
    finished = Signal(bool, str)    # (success, output_path_or_error)

    def __init__(self, params: WorkerParams, parent=None):
        super().__init__(parent)
        self.params = params
        self._cancel_event = threading.Event()
        self._proceed_event = threading.Event()
        self._proceed_ok = True

    def cancel(self) -> None:
        """Cancel the running pipeline. Safe to call from any thread."""
        self._proceed_ok = False
        self._proceed_event.set()   # unblock any large-offset wait
        self._cancel_event.set()

    def set_large_offset_response(self, ok: bool) -> None:
        """Called from the main thread to answer a large-offset confirmation."""
        self._proceed_ok = ok
        self._proceed_event.set()

    def _log(self, msg: str) -> None:
        level = "info"
        if msg.startswith("✓"):
            level = "success"
        elif msg.startswith("⚠"):
            level = "warning"
        elif msg.startswith("✗") or "failed" in msg.lower() or "error" in msg.lower():
            level = "error"
        self.log.emit(msg, level)

    def _warn_lost_subtitle_lines(self, src_media, result: SyncResult) -> None:
        """Log a warning for source subtitle lines a negative sync pushes before 0:00."""
        from core.output_plan import source_sync_ms
        from core.subtitle_check import format_ts, lost_line_starts, subtitle_start_times

        p = self.params
        sub_ids = [t.track_id for t in src_media if t.type == "subtitles"]
        factor = 1.0
        if result.drift_factor != 1.0 and result.source_duration_ms > 0:
            # Same ratio mkvmerge gets in core.mux (o/p).
            factor = round(result.source_duration_ms * result.drift_factor) / result.source_duration_ms
        for e in p.output_plan:
            if not (e.keep and e.from_source and e.type == "subtitles"):
                continue
            delay = source_sync_ms(e, result.offset_ms)
            if delay >= 0 or e.track_id not in sub_ids:
                continue
            label = f'source #{e.track_id}' + (f' "{e.name}"' if e.name else "")
            try:
                starts = subtitle_start_times(
                    p.source_path, sub_ids.index(e.track_id),
                    until_s=-delay / 1000.0 / factor + 1.0,
                    ffprobe_path=p.ffprobe_path,
                )
            except Exception as exc:  # the check is advisory only
                self._log(f"⚠ Could not check subtitle timing for {label}: {exc}")
                continue
            lost = lost_line_starts(starts, delay, factor)
            if lost:
                n = len(lost)
                line_word = "line" if n == 1 else "lines"
                when = (f"source time {format_ts(lost[0])}" if n == 1
                        else f"source times {format_ts(lost[0])}–{format_ts(lost[-1])}")
                self._log(
                    f"⚠ Subtitles {label}: {n} {line_word} would start before 0:00 after the "
                    f"{delay:+d} ms shift and will be dropped by mkvmerge ({when}). "
                    "To keep them, add a positive adjustment in the Offset column."
                )

    def run(self) -> None:
        p = self.params
        try:
            from core.detect_offset import detect_offset
            from core.mux import run_mux
            from core.output_plan import SOURCE_TYPES, describe_plan, identify_all_tracks

            # Validate all requested mux tracks exist in source
            src_media = identify_all_tracks(p.source_path, p.mkvmerge_path)
            valid_ids = {t.track_id for t in src_media if t.type in SOURCE_TYPES}
            invalid = [tid for tid in p.track_ids if tid not in valid_ids]
            if invalid:
                raise RuntimeError(
                    f"Track IDs {invalid} not found in source file.\n"
                    f"Valid audio/subtitle track IDs: {sorted(valid_ids)}"
                )
            if p.output_plan:
                # The files may have changed since the plan was built.
                tgt_ids = {t.track_id for t in identify_all_tracks(p.target_path, p.mkvmerge_path)}
                stale = [
                    f"{'source' if e.from_source else 'target'} #{e.track_id}"
                    for e in p.output_plan
                    if e.keep and e.track_id not in (valid_ids if e.from_source else tgt_ids)
                ]
                if stale:
                    raise RuntimeError(
                        f"Output layout refers to tracks that no longer exist ({', '.join(stale)}). "
                        "Reload the files and check the Output File section."
                    )

            result: SyncResult = detect_offset(
                source_path=p.source_path,
                target_path=p.target_path,
                sample_start=float(p.sample_start),
                sample_duration=float(p.sample_duration),
                sample_rate=p.sample_rate,
                ffmpeg_path=p.ffmpeg_path,
                ffprobe_path=p.ffprobe_path,
                mkvmerge_path=p.mkvmerge_path,
                progress=self._log,
                cancel_event=self._cancel_event,
                src_ref_audio_index=p.src_ref_audio_index,
                tgt_ref_audio_index=p.tgt_ref_audio_index,
                min_ncc=p.min_ncc,
                automatic_ncc=p.automatic_ncc,
            )

            self.offset_detected.emit(result.offset_ms)

            # Large offset: pause and ask the user before proceeding to mux
            if abs(result.offset_ms) > 30_000:
                self._proceed_event.clear()
                self._proceed_ok = True
                self.large_offset_query.emit(result.offset_ms)
                self._proceed_event.wait()
                if not self._proceed_ok or self._cancel_event.is_set():
                    self._log("⚠ Aborted by user.")
                    self.finished.emit(False, "aborted")
                    return

            n = len(p.track_ids)
            track_word = "track" if n == 1 else "tracks"
            if result.drift_factor != 1.0:
                self._log(
                    f"Muxing {n} {track_word} with offset {result.offset_ms:+d} ms "
                    f"and drift correction (factor {result.drift_factor:.6f})…"
                )
            else:
                self._log(f"Muxing {n} {track_word} with offset {result.offset_ms:+d} ms…")
            if p.output_plan:
                self._warn_lost_subtitle_lines(src_media, result)
                self._log("Planned output layout:")
                for line in describe_plan(p.output_plan, result.offset_ms):
                    self._log(line)
            run_mux(
                target_path=p.target_path,
                source_path=p.source_path,
                track_ids=p.track_ids,
                offset_ms=result.offset_ms,
                output_path=p.output_path,
                mkvmerge_path=p.mkvmerge_path,
                dry_run=p.dry_run,
                progress=self._log,
                progress_pct=lambda pct: self.mux_progress.emit(pct),
                cancel_event=self._cancel_event,
                drift_factor=result.drift_factor,
                source_duration_ms=result.source_duration_ms,
                plan=p.output_plan,
            )

            # List output tracks
            if p.dry_run:
                self.finished.emit(True, p.output_path)
                return
            self._log("Tracks in output file:")
            for t in identify_all_tracks(p.output_path, p.mkvmerge_path):
                name = (' "' + t.name + '"') if t.name else ""
                flags = [f for f, on in (("default", t.default), ("forced", t.forced),
                                         ("commentary", t.commentary)) if on]
                flag_txt = f"  [{', '.join(flags)}]" if flags else ""
                self._log(
                    f"  Track {t.track_id}: {t.type:<9} {t.language}  {t.codec}  {t.details}{name}{flag_txt}"
                )

            self.finished.emit(True, p.output_path)

        except CancellationError:
            self._log("⚠ Cancelled.")
            self.finished.emit(False, "cancelled")
        except Exception as exc:
            self._log(f"✗ {exc}")
            self.finished.emit(False, str(exc))
