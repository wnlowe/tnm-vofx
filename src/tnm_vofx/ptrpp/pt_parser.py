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

from tnm_vofx.ptrpp.models import PTClip, PTFile, PTMarker, PTSession, PTTrack

_SECTION_HEADER_RE = re.compile(r"^(?:[A-Z0-9#]\s+){2,}[A-Z0-9#]$")
_TIMECODE_RE = re.compile(r"^(\d+):(\d+):(\d+):(\d+)$")
_TRACK_NAME_LINE_RE = re.compile(r"^TRACK\s*NAME\s*:?\s*\t?\s*(.+)$", re.IGNORECASE)

_FILES_HEADER = "FILES IN SESSION"
_CLIPS_HEADER = "CLIPS IN TRACK"
_MARKERS_HEADER = "MARKERS LISTING"


def timecode_to_seconds(timecode: str, frame_rate: float) -> float:
    match = _TIMECODE_RE.match(timecode.strip())
    if not match:
        raise ValueError(f"Unrecognized timecode format: {timecode!r}")
    hours, minutes, seconds, frames = (int(g) for g in match.groups())
    return hours * 3600 + minutes * 60 + seconds + frames / frame_rate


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
    header = [col.strip() for col in table_lines[0].split("\t")]
    rows = [[col.strip() for col in line.split("\t")] for line in table_lines[1:]]
    return header, rows


def _rows_as_dicts(header: list[str], rows: list[list[str]]) -> list[dict[str, str]]:
    return [dict(zip(header, row)) for row in rows]


def _parse_frame_rate(timecode_format: str) -> float:
    if "29.97" in timecode_format:
        return 29.97
    if "23.976" in timecode_format:
        return 23.976
    match = re.search(r"[\d.]+", timecode_format)
    return float(match.group()) if match else 25.0


def parse_session_info_text(text: str) -> PTSession:
    lines = [line.rstrip("\n") for line in text.splitlines()]

    header_meta = _parse_header_meta(lines)
    session_name = header_meta.get("SESSION NAME", "Untitled Session")
    sample_rate = int(float(header_meta.get("SAMPLE RATE", "48000").split()[0]))
    frame_rate = _parse_frame_rate(header_meta.get("TIMECODE FORMAT", "25 Frame"))

    files: list[PTFile] = []
    markers: list[PTMarker] = []
    tracks: dict[str, PTTrack] = {}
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
        if title == _FILES_HEADER:
            header, rows = _parse_tsv_block(body)
            for row in _rows_as_dicts(header, rows):
                filename = row.get("Filename") or row.get("File Name")
                if not filename:
                    raise ValueError(f"Unrecognized {_FILES_HEADER} columns: {header}")
                files.append(PTFile(filename=filename, path=row.get("Location", "")))

        elif title == _MARKERS_HEADER:
            header, rows = _parse_tsv_block(body)
            for row in _rows_as_dicts(header, rows):
                name = row.get("Name")
                location = row.get("Location") or row.get("Time Reference")
                if name is None or location is None:
                    raise ValueError(f"Unrecognized {_MARKERS_HEADER} columns: {header}")
                if _TIMECODE_RE.match(location):
                    position = timecode_to_seconds(location, frame_rate)
                else:
                    position = float(location) / sample_rate
                markers.append(PTMarker(name=name, position_seconds=position, comment=row.get("Comments", "")))

        elif title == _CLIPS_HEADER:
            track_name = track_name_for_section or "Unnamed Track"
            track = tracks.setdefault(track_name, PTTrack(name=track_name))
            header, rows = _parse_tsv_block(body)
            for row in _rows_as_dicts(header, rows):
                clip_name = row.get("Clip Name")
                start = row.get("Start Time")
                end = row.get("End Time")
                if clip_name is None or start is None or end is None:
                    raise ValueError(f"Unrecognized {_CLIPS_HEADER} columns: {header}")
                start_seconds = timecode_to_seconds(start, frame_rate)
                end_seconds = timecode_to_seconds(end, frame_rate)
                track.clips.append(
                    PTClip(
                        name=clip_name,
                        start_seconds=start_seconds,
                        length_seconds=end_seconds - start_seconds,
                        source_filename=row.get("Source File", clip_name),
                        track_name=track_name,
                    )
                )

    return PTSession(
        name=session_name,
        sample_rate=sample_rate,
        frame_rate=frame_rate,
        tracks=list(tracks.values()),
        markers=markers,
        files=files,
    )
