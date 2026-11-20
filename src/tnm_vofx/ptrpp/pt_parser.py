"""Parses Pro Tools' "File > Export > Session Info as Text" export.

*** BEST-EFFORT, NOT YET VALIDATED AGAINST A REAL EXPORT ***
This is built from documented/community-known structure of the PT text export:
tab-delimited data blocks headed by letter-spaced section titles (PT writes
section headers with each character space-separated, e.g.
"F I L E S   I N   S E S S I O N"), with per-track metadata lines like
"TRACK NAME:\\tVocal 1" preceding each track's own "C L I P S   I N   T R A C K"
block. The exact column set varies by Pro Tools version and by which export
checkboxes were used (timecode vs. samples, subframes, etc.).

This parser fails loudly (ValueError naming the offending section/columns) on
structure it doesn't recognize rather than silently mis-mapping data -- but it
has NOT been run against a real PT export yet. It must be validated against one
before being trusted for production use; expect to adjust the header name
aliases and/or section-detection regex once a real sample is available.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tnm_vofx.ptrpp.models import PTClip, PTFile, PTMarker, PTSession, PTTrack

_SECTION_HEADER_RE = re.compile(r"^(?:[A-Z0-9#]\s+){2,}[A-Z0-9#]$")
# HH:MM:SS:FF, with ";" before frames for drop-frame and optional ".subframes".
_TIMECODE_RE = re.compile(r"^(\d+):(\d+):(\d+)[:;](\d+)(?:\.\d+)?$")
_TRACK_NAME_LINE_RE = re.compile(r"^TRACK\s*NAME\s*:?\s*\t?\s*(.+)$", re.IGNORECASE)

_FILES_HEADER = "FILES IN SESSION"
# Real exports title it "ONLINE FILES IN SESSION" (plus a separate OFFLINE list).
_FILES_HEADERS = {_FILES_HEADER, "ONLINE FILES IN SESSION"}
_CLIPS_HEADER = "CLIPS IN TRACK"
_MARKERS_HEADER = "MARKERS LISTING"
# Real exports: one TRACK LISTING section holding every track as
# "TRACK NAME:/COMMENTS:/USER DELAY:/STATE:/PLUG-INS:" lines followed by that
# track's clip table (header row starting "CHANNEL"), with no per-track
# section header.
_TRACK_LISTING_HEADER = "TRACK LISTING"
_CLIP_SOURCES_HEADERS = {"ONLINE CLIPS IN SESSION", "CLIPS IN SESSION"}
_TRACK_META_RE = re.compile(r"^([A-Z][A-Z \-]*):\s*(.*)$")


def timecode_to_seconds(timecode: str, frame_rate: float, drop_frame: bool | None = None) -> float:
    """Real seconds since 00:00:00:00.

    Timecode counts whole frames at the nominal rate (24/30/60 for 23.976/
    29.97/59.94), but fractional rates actually run 1000/1001 slower, so a
    timecode "second" is 1.001 real seconds; treating it as one real second
    drifts ~3.6 s per hour. Drop-frame timecode (";" before the frames, or a
    "Drop Frame" session) skips frame numbers 0-1 (0-3 at 59.94) at the start
    of every minute except each tenth, to keep the label near clock time.
    """
    match = _TIMECODE_RE.match(timecode.strip())
    if not match:
        raise ValueError(f"Unrecognized timecode format: {timecode!r}")
    hours, minutes, seconds, frames = (int(g) for g in match.groups())
    nominal = round(frame_rate)
    fractional = abs(frame_rate - nominal) > 1e-6
    true_rate = nominal * 1000 / 1001 if fractional else float(nominal)
    if drop_frame is None:
        drop_frame = ";" in timecode

    total_frames = ((hours * 60 + minutes) * 60 + seconds) * nominal + frames
    if drop_frame and fractional and nominal in (30, 60):
        dropped_per_minute = 2 * (nominal // 30)
        total_minutes = hours * 60 + minutes
        total_frames -= dropped_per_minute * (total_minutes - total_minutes // 10)
    return total_frames / true_rate


def _normalize_header(line: str) -> str:
    """Un-letter-spaces a PT section header: "F I L E S   I N   S E S S I O N" -> "FILES IN SESSION".

    PT separates letters *within* a word by a single space and separates
    *words* by a wider gap (2+ spaces) -- so word boundaries are runs of 2+
    whitespace, and single spaces within a chunk are letter-spacing to strip.
    """
    words = re.split(r"\s{2,}", line.strip())
    return " ".join(word.replace(" ", "") for word in words)


def _parse_header_meta(lines: list[str]) -> dict[str, str]:
    end = next((i for i, line in enumerate(lines) if not line.strip()), len(lines))
    meta: dict[str, str] = {}
    for line in lines[:end]:
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip().upper()] = value.strip()
    return meta


def _parse_tsv_block(body_lines: list[str]) -> tuple[list[str], list[list[str]]]:
    """First non-blank line is the header row; data rows run contiguously after it.

    Stops at the first blank line following the start of the table, rather than
    just filtering blanks out of the whole body -- a section's captured body
    can run past the table itself (e.g. the next track's "TRACK NAME:" metadata
    lines, since those aren't section headers and don't start a new section).
    """
    table_lines: list[str] = []
    for line in body_lines:
        if not line.strip():
            if table_lines:
                break
            continue  # skip leading blank lines before the table starts
        table_lines.append(line)
    if not table_lines:
        return [], []
    if "\t" in table_lines[0]:
        header = _split_columns_tabs(table_lines[0])
        rows = [_split_columns_tabs(line) for line in table_lines[1:]]
        return header, rows

    header = _split_columns_spaces(table_lines[0])
    rows = [_split_columns_spaces(line) for line in table_lines[1:]]
    return header, rows


def _split_columns_tabs(line: str) -> list[str]:
    return [col.strip() for col in line.split("\t")]


def _split_columns_spaces(line: str) -> list[str]:
    """Fallback for a table whose columns are aligned with spaces instead of tabs
    (e.g. after a copy/paste converted them). Columns are separated by 2+
    spaces; single spaces stay inside values like "Storage Volume 01"."""
    return [col.strip() for col in re.split(r"\s{2,}", line.strip())]


def _column_key(name: str) -> str:
    """Column names compared case- and spacing-insensitively: real PT exports
    write e.g. "NAME" / "TIME REFERENCE" where docs show "Name" / "Time Reference"."""
    return " ".join(name.split()).upper()


def _rows_as_dicts(header: list[str], rows: list[list[str]]) -> list[dict[str, str]]:
    keys = [_column_key(col) for col in header]
    return [dict(zip(keys, row)) for row in rows]


@dataclass(frozen=True)
class _Timebase:
    frame_rate: float
    drop_frame: bool
    sample_rate: int


def _parse_timecode_format(timecode_format: str) -> tuple[float, bool]:
    """'29.97 Drop Frame' -> (29.97, True); '60 Frame' -> (60.0, False)."""
    match = re.search(r"\d+(?:\.\d+)?", timecode_format)
    rate = float(match.group()) if match else 25.0
    lowered = timecode_format.lower()
    drop = "drop" in lowered and "non" not in lowered
    return rate, drop


_MIN_SEC_RE = re.compile(r"^(\d+):(\d+(?:\.\d+)?)$")


def _time_to_seconds(value: str, tb: _Timebase) -> float:
    """A clip/marker time in whichever format the export used: timecode,
    samples (exact -- the recommended export setting), or Min:Secs."""
    value = value.strip()
    if _TIMECODE_RE.match(value):
        return timecode_to_seconds(value, tb.frame_rate, tb.drop_frame or None)
    if value.isdigit():
        return int(value) / tb.sample_rate
    min_sec = _MIN_SEC_RE.match(value)
    if min_sec:
        return int(min_sec.group(1)) * 60 + float(min_sec.group(2))
    raise ValueError(
        f"Can't read time {value!r}. In Pro Tools' Export Session Info dialog, set "
        "Time Format to Samples (most accurate) or Timecode."
    )


def _marker_position(location: str | None, time_reference: str | None, units: str, tb: _Timebase) -> float:
    """Marker position in seconds, on the same timeline as clips.

    LOCATION is in the session's main time format; when that's timecode it's
    used as-is, consistent with clip START TIME (which includes the session
    start offset, e.g. 01:00:00:00). Otherwise fall back to TIME REFERENCE when
    its UNITS are samples (bars|beats markers report ticks, which can't be
    converted without the tempo map).
    """
    if location and (_TIMECODE_RE.match(location) or location.isdigit() or _MIN_SEC_RE.match(location)):
        return _time_to_seconds(location, tb)
    if time_reference and time_reference.isdigit() and units.strip().lower() in ("", "samples"):
        return int(time_reference) / tb.sample_rate
    raise ValueError(
        f"Can't read marker position: LOCATION={location!r}, TIME REFERENCE={time_reference!r} {units}. "
        "Export with the main counter set to Timecode or Samples."
    )


def _append_clips(track: PTTrack, header: list[str], rows: list[list[str]], tb: _Timebase, title: str) -> None:
    for row in _rows_as_dicts(header, rows):
        clip_name = row.get("CLIP NAME")
        start = row.get("START TIME")
        end = row.get("END TIME")
        if clip_name is None or start is None or end is None:
            raise ValueError(f"Unrecognized {title} clip columns for track {track.name!r}: {header}")
        start_seconds = _time_to_seconds(start, tb)
        end_seconds = _time_to_seconds(end, tb)
        track.clips.append(
            PTClip(
                name=clip_name,
                start_seconds=start_seconds,
                length_seconds=end_seconds - start_seconds,
                source_filename=row.get("SOURCE FILE") or clip_name,
                track_name=track.name,
                muted=row.get("STATE", "").strip().lower() == "muted",
            )
        )


def _first_column(line: str) -> str:
    return re.split(r"\t|\s{2,}", line.strip(), maxsplit=1)[0].upper()


def _parse_track_listing(body: list[str], tracks: dict[str, PTTrack], tb: _Timebase) -> None:
    current: PTTrack | None = None
    i = 0
    while i < len(body):
        stripped = body[i].strip()
        name_match = _TRACK_NAME_LINE_RE.match(stripped)
        if name_match:
            name = name_match.group(1).strip()
            current = tracks.setdefault(name, PTTrack(name=name))
        elif current is not None and _first_column(stripped) == "CHANNEL":
            header, rows = _parse_tsv_block(body[i:])  # stops at the blank line after the table
            _append_clips(current, header, rows, tb, _TRACK_LISTING_HEADER)
            i += 1 + len(rows)
            continue
        elif current is not None:
            meta = _TRACK_META_RE.match(stripped)
            if meta and meta.group(1).strip() == "STATE":
                # e.g. "Muted", "Inactive Hidden" -- word match so "Unmuted" doesn't count.
                current.muted = "muted" in meta.group(2).lower().split()
        i += 1


def parse_session_info_text(text: str) -> PTSession:
    lines = [line.rstrip("\n") for line in text.splitlines()]

    header_meta = _parse_header_meta(lines)
    session_name = header_meta.get("SESSION NAME", "Untitled Session")
    sample_rate = int(float(header_meta.get("SAMPLE RATE", "48000").split()[0]))
    frame_rate, drop_frame = _parse_timecode_format(header_meta.get("TIMECODE FORMAT", "25 Frame"))
    tb = _Timebase(frame_rate, drop_frame, sample_rate)

    files: list[PTFile] = []
    markers: list[PTMarker] = []
    tracks: dict[str, PTTrack] = {}
    clip_sources: dict[str, str] = {}  # clip name -> source filename
    current_track_name = ""

    # Single sequential pass: split into (section_title, body) blocks on PT's
    # letter-spaced headers, but ALSO watch for "TRACK NAME:" metadata lines
    # (plain, not letter-spaced) wherever they appear, since those aren't
    # themselves section headers -- they precede a track's clips block.
    section_title: str | None = None
    section_body: list[str] = []
    section_track_name = current_track_name
    # (title, body, track_name_active_when_this_section_started) -- captured per
    # section at scan time, since each track has its own identically-titled
    # "CLIPS IN TRACK" section and we must not resolve them all against
    # whatever track name happens to be current when the whole file is done.
    pending_sections: list[tuple[str, list[str], str]] = []

    for line in lines:
        stripped = line.strip()
        if _SECTION_HEADER_RE.match(stripped):
            if section_title is not None:
                pending_sections.append((section_title, section_body, section_track_name))
            section_title = _normalize_header(line)
            section_body = []
            section_track_name = current_track_name
            continue
        if section_title is not None:
            section_body.append(line)
        track_name_match = _TRACK_NAME_LINE_RE.match(stripped)
        if track_name_match:
            current_track_name = track_name_match.group(1).strip()
            tracks.setdefault(current_track_name, PTTrack(name=current_track_name))
    if section_title is not None:
        pending_sections.append((section_title, section_body, section_track_name))

    for title, body, track_name_for_section in pending_sections:
        if title in _FILES_HEADERS:
            header, rows = _parse_tsv_block(body)
            for row in _rows_as_dicts(header, rows):
                filename = row.get("FILENAME") or row.get("FILE NAME")
                if not filename:
                    raise ValueError(f"Unrecognized {title} columns: {header}")
                files.append(PTFile(filename=filename, path=row.get("LOCATION", "")))

        elif title == _MARKERS_HEADER:
            header, rows = _parse_tsv_block(body)
            for row in _rows_as_dicts(header, rows):
                name = row.get("NAME")
                location = row.get("LOCATION")
                time_reference = row.get("TIME REFERENCE")
                if name is None or (location is None and time_reference is None):
                    raise ValueError(f"Unrecognized {_MARKERS_HEADER} columns: {header}")
                markers.append(
                    PTMarker(
                        name=name,
                        position_seconds=_marker_position(
                            location, time_reference, row.get("UNITS", ""), tb
                        ),
                        comment=row.get("COMMENTS", ""),
                    )
                )

        elif title == _CLIPS_HEADER:
            track_name = track_name_for_section or "Unnamed Track"
            track = tracks.setdefault(track_name, PTTrack(name=track_name))
            header, rows = _parse_tsv_block(body)
            _append_clips(track, header, rows, tb, _CLIPS_HEADER)

        elif title == _TRACK_LISTING_HEADER:
            _parse_track_listing(body, tracks, tb)

        elif title in _CLIP_SOURCES_HEADERS:
            header, rows = _parse_tsv_block(body)
            for row in _rows_as_dicts(header, rows):
                clip_name, source = row.get("CLIP NAME"), row.get("SOURCE FILE")
                if clip_name and source:
                    clip_sources[clip_name] = source

    # Clip rows only name the clip; which file it plays comes from the
    # "ONLINE CLIPS IN SESSION" table.
    for track in tracks.values():
        for clip in track.clips:
            if clip.source_filename == clip.name and clip.name in clip_sources:
                clip.source_filename = clip_sources[clip.name]

    return PTSession(
        name=session_name,
        sample_rate=sample_rate,
        frame_rate=frame_rate,
        tracks=list(tracks.values()),
        markers=markers,
        files=files,
    )
