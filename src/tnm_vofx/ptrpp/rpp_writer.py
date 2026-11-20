"""Builds a .rpp project from a PTSession.

The optional template is simply the project to start from: everything in it
(project settings, its own tracks, markers, routing...) is kept as-is, and the
converted Pro Tools tracks are added after its tracks, with the PT markers
added after its markers. Without a template, the result starts from an empty
project and Reaper fills in its own defaults when it opens the file.

New tracks, items and markers are written as plain, minimal Reaper chunks --
nothing is copied from the template, so a template doesn't need any
particular content.

Only plain markers are produced here, not regions: regions are created live
inside a running Reaper by the region-naming tool (region_tool/reaper_actions.py).
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

import rpp as rpp_lib

from tnm_vofx.ptrpp.models import PTClip, PTSession
from tnm_vofx.ptrpp.rpp_chunks import Element, dump, load_template

logger = logging.getLogger("tnm_vofx.ptrpp.rpp_writer")

EMPTY_PROJECT = '<REAPER_PROJECT 0.1 "7.0" 0\n>'

# Reaper's <SOURCE type> by file extension; anything else is read as WAVE
# (which also covers BWF/AIFF in Reaper).
_SOURCE_TYPES = {".mp3": "MP3", ".flac": "FLAC", ".ogg": "VORBIS", ".opus": "OPUS"}


def _guid() -> str:
    return "{" + str(uuid.uuid4()).upper() + "}"


def _number(value: float) -> str:
    return repr(round(value, 6))


def _new_item(clip: PTClip, resolve_audio) -> Element:
    lines: list = [
        ["POSITION", _number(clip.start_seconds)],
        ["LENGTH", _number(clip.length_seconds)],
    ]
    if clip.source_missing:
        # An ITEM with no SOURCE is an empty item in Reaper: it keeps the clip's
        # place and length visible so the user can see what's missing.
        lines += [["SOFFS", "0"], ["NAME", f"MISSING: {clip.name}"], ["IGUID", _guid()]]
        return Element(tag="ITEM", attrib=[], children=lines)

    lines += [["SOFFS", _number(clip.source_offset_seconds)], ["NAME", clip.name], ["IGUID", _guid()]]
    source_type = _SOURCE_TYPES.get(Path(clip.source_filename).suffix.lower(), "WAVE")
    source = Element(tag="SOURCE", attrib=[source_type], children=[["FILE", resolve_audio(clip.source_filename)]])
    return Element(tag="ITEM", attrib=[], children=[*lines, source])


def _is_marker_line(child) -> bool:
    return isinstance(child, list) and bool(child) and child[0] == "MARKER"


def build_rpp(
    session: PTSession,
    *,
    template_path: str | Path | None = None,
    resolve_audio=lambda filename: filename,
) -> str:
    root = load_template(template_path) if template_path else rpp_lib.loads(EMPTY_PROJECT)

    # Markers: numbered after the template's own, inserted after its last marker
    # (or before the first track) -- where Reaper itself keeps them.
    existing_numbers = [int(c[1]) for c in root.children if _is_marker_line(c) and c[1].isdigit()]
    next_number = max(existing_numbers, default=0) + 1
    new_markers = [
        ["MARKER", str(next_number + i), _number(marker.position_seconds), marker.name, "0"]
        for i, marker in enumerate(session.markers)
    ]
    marker_indexes = [i for i, c in enumerate(root.children) if _is_marker_line(c)]
    track_indexes = [i for i, c in enumerate(root.children) if isinstance(c, Element) and c.tag == "TRACK"]
    if marker_indexes:
        insert_at = marker_indexes[-1] + 1
    elif track_indexes:
        insert_at = track_indexes[0]
    else:
        insert_at = len(root.children)
    root.children[insert_at:insert_at] = new_markers

    # Tracks: new ones after the template's own.
    for pt_track in session.tracks:
        items = [_new_item(clip, resolve_audio) for clip in pt_track.clips]
        root.children.append(Element(tag="TRACK", attrib=[_guid()], children=[["NAME", pt_track.name], *items]))

    return dump(root)


def write_rpp(session: PTSession, out_path: str | Path, **kwargs) -> None:
    text = build_rpp(session, **kwargs)
    Path(out_path).write_text(text, encoding="utf-8")
    logger.info("Wrote %s (%d tracks, %d markers)", out_path, len(session.tracks), len(session.markers))
