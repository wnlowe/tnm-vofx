"""Works out where in its audio file each clip starts (Reaper's SOFFS).

The PT text export gives every clip's timeline position but never says which
part of the source file it plays -- e.g. a select "…_4060_01-02" is a section
from the middle of "…_4060_01.wav". Without an offset, Reaper would play it
from the start of the file.

Primary source: the Broadcast WAV timestamp (bext TimeReference) Pro Tools
writes into recorded files -- the timeline position where the file's first
sample sits. offset = clip start - file start. This assumes the clip is still
at its recorded timeline position (not slid after recording), which is the
only way the export can be interpreted at all.

Fallback, when a file has no usable timestamp: the earliest timeline position
of any clip from that file (normally its full-length clip) stands in for the
file's start. Counted in the report as "estimated".

Clips whose file isn't found are flagged source_missing; the RPP writer turns
them into empty items named "MISSING: <clip name>".
"""

from __future__ import annotations

import logging
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from tnm_vofx.ptrpp.models import PTSession

logger = logging.getLogger("tnm_vofx.ptrpp.source_offsets")

# Clip times from a timecode export are rounded to whole frames, so an offset
# can legitimately land a frame or so outside the file's bounds.
_TOLERANCE_SECONDS = 0.1


@dataclass(frozen=True)
class WavTiming:
    sample_rate: int
    duration_seconds: float
    start_seconds: float | None  # BWF timeline position of the first sample, if stamped


@dataclass
class OffsetReport:
    missing_clips: list[str] = field(default_factory=list)  # "track: clip" for clips with no file
    estimated_clips: list[str] = field(default_factory=list)  # offset guessed from timeline position
    missing_files: list[str] = field(default_factory=list)  # distinct filenames not found


def read_wav_timing(path: str | Path) -> WavTiming | None:
    """Sample rate, duration and BWF start time from a WAV (RIFF or RF64). None if unreadable."""
    try:
        with open(path, "rb") as f:
            header = f.read(12)
            if len(header) < 12 or header[:4] not in (b"RIFF", b"RF64") or header[8:12] != b"WAVE":
                return None
            sample_rate = block_align = data_size = time_reference = None
            rf64_data_size = None
            while True:
                chunk_header = f.read(8)
                if len(chunk_header) < 8:
                    break
                chunk_id = chunk_header[:4]
                size = struct.unpack("<I", chunk_header[4:])[0]
                body_size = size  # bytes this chunk occupies (RF64 data size comes from ds64)
                if chunk_id == b"ds64":
                    body = f.read(size)
                    if len(body) >= 16:
                        rf64_data_size = struct.unpack("<Q", body[8:16])[0]
                elif chunk_id == b"fmt ":
                    body = f.read(size)
                    if len(body) >= 14:
                        sample_rate = struct.unpack("<I", body[4:8])[0]
                        block_align = struct.unpack("<H", body[12:14])[0]
                elif chunk_id == b"bext":
                    body = f.read(size)
                    # Description(256) Originator(32) OriginatorReference(32)
                    # OriginationDate(10) OriginationTime(8) -> TimeReference uint64 at 338.
                    if len(body) >= 346:
                        time_reference = struct.unpack("<Q", body[338:346])[0]
                elif chunk_id == b"data":
                    data_size = rf64_data_size if size == 0xFFFFFFFF and rf64_data_size else size
                    body_size = data_size
                    f.seek(data_size, 1)
                else:
                    f.seek(size, 1)
                if body_size % 2:
                    f.seek(1, 1)  # chunks are padded to an even length
    except OSError:
        return None

    if not sample_rate or not block_align or data_size is None:
        return None
    return WavTiming(
        sample_rate=sample_rate,
        duration_seconds=data_size / block_align / sample_rate,
        start_seconds=time_reference / sample_rate if time_reference is not None else None,
    )


def assign_source_offsets(
    session: PTSession,
    find_file: Callable[[str], Path | None],
    read_timing: Callable[[Path], WavTiming | None] = read_wav_timing,
) -> OffsetReport:
    """Set source_offset_seconds / source_missing on every clip in the session."""
    report = OffsetReport()
    all_clips = [clip for track in session.tracks for clip in track.clips]

    # Fallback file start: earliest timeline position of any clip from that file.
    earliest_start: dict[str, float] = {}
    for clip in all_clips:
        key = clip.source_filename.lower()
        earliest_start[key] = min(earliest_start.get(key, clip.start_seconds), clip.start_seconds)

    timing_cache: dict[Path, WavTiming | None] = {}
    for track in session.tracks:
        for clip in track.clips:
            label = f"{track.name}: {clip.name}"
            path = find_file(clip.source_filename)
            if path is None:
                clip.source_missing = True
                report.missing_clips.append(label)
                if clip.source_filename not in report.missing_files:
                    report.missing_files.append(clip.source_filename)
                continue

            if path not in timing_cache:
                timing_cache[path] = read_timing(path)
            timing = timing_cache[path]

            offset = None
            if timing is not None and timing.start_seconds is not None:
                candidate = clip.start_seconds - timing.start_seconds
                fits = (
                    -_TOLERANCE_SECONDS
                    <= candidate
                    <= timing.duration_seconds - clip.length_seconds + _TOLERANCE_SECONDS
                )
                if fits:
                    offset = max(0.0, candidate)
                else:
                    logger.warning(
                        "BWF timestamp of %s doesn't fit clip %r (offset %.3fs); estimating instead",
                        path.name, clip.name, candidate,
                    )

            if offset is None:
                offset = max(0.0, clip.start_seconds - earliest_start[clip.source_filename.lower()])
                report.estimated_clips.append(label)

            clip.source_offset_seconds = offset

    return report
