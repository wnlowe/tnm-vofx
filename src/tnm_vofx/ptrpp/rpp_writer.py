"""Builds a .rpp project from a PTSession by cloning real Reaper-saved chunks.

Needs a `template_path` -- a .rpp file YOU saved from your actual Reaper build,
containing at least one TRACK with one ITEM referencing a WAVE file, and one
plain (non-region) MARKER. The writer locates those exemplar chunks/lines and
clones+mutates them per PT clip/marker, rather than hand-authoring the chunk
syntax -- this ties correctness to what your Reaper version actually writes.

Only plain markers are produced here, not regions: regions are created live
inside a running Reaper by the region-naming tool (region_tool/reaper_actions.py)
via reapy, not written as raw RPP text, so this module doesn't need to solve the
(materially trickier, under-documented) region-pair line format at all.

A DEFAULT_TEMPLATE is bundled as a fallback so the tool works without a template
on hand, but it is NOT verified against a real Reaper save -- swap in your own
template as soon as you have one. See docs on this in the project README.
"""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

import rpp as rpp_lib

from tnm_vofx.ptrpp.models import PTSession
from tnm_vofx.ptrpp.rpp_chunks import (
    Element,
    clone,
    dump,
    get_line,
    load_template,
    set_line,
)

logger = logging.getLogger("tnm_vofx.ptrpp.rpp_writer")

_GUID_RE = re.compile(r"\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}")

# NOT verified against a real Reaper save -- best-effort from documented/
# community-known RPP structure. Replace with your own template.rpp ASAP.
DEFAULT_TEMPLATE = """<REAPER_PROJECT 0.1 "7.0/win64" 0
  RIPPLE 0
  SAMPLERATE 48000 0 0
  <TRACK {00000000-0000-0000-0000-000000000001}
    NAME "Track 1"
    VOLPAN 1 0 -1 -1 1
    MUTESOLO 0 0 0
    <ITEM
      POSITION 0
      LENGTH 1
      NAME "item"
      FADEIN 1 0 0 1 0 0 0
      FADEOUT 1 0 0 1 0 0 0
      SOFFS 0
      IGUID {00000000-0000-0000-0000-000000000002}
      <SOURCE WAVE
        FILE "placeholder.wav"
      >
    >
  >
  MARKER 1 0 "marker" 0 0 1 B 0
>"""


def _generate_guid() -> str:
    return "{" + str(uuid.uuid4()).upper() + "}"


def _regenerate_guids(element: Element) -> None:
    """Replace every GUID-shaped token in this element (and nested chunks) with a fresh one.

    Avoids duplicate GUIDs across cloned items/tracks, which Reaper relies on
    for item/track identity (grouping, lane assignment, etc.).
    """
    element.attrib = [_generate_guid() if _GUID_RE.fullmatch(tok) else tok for tok in element.attrib]
    for child in element.children:
        if isinstance(child, list):
            for i, tok in enumerate(child):
                if _GUID_RE.fullmatch(tok):
                    child[i] = _generate_guid()
        elif isinstance(child, Element):
            _regenerate_guids(child)


def _find_exemplars(template: Element) -> tuple[Element, Element, Element, list]:
    track = template.find("TRACK")
    if track is None:
        raise ValueError("Template has no TRACK chunk to clone")
    item = track.find("ITEM")
    if item is None:
        raise ValueError("Template TRACK has no ITEM chunk to clone")
    source = item.find("SOURCE")
    if source is None:
        raise ValueError("Template ITEM has no SOURCE chunk to clone")
    marker = get_line(template, "MARKER")
    if marker is None:
        raise ValueError("Template has no MARKER line to clone")
    return track, item, source, marker


def build_rpp(
    session: PTSession,
    *,
    template_path: str | Path | None = None,
    resolve_audio=lambda filename: filename,
) -> str:
    template = load_template(template_path) if template_path else rpp_lib.loads(DEFAULT_TEMPLATE)
    exemplar_track, exemplar_item, exemplar_source, exemplar_marker = _find_exemplars(template)

    root = Element(tag="REAPER_PROJECT", attrib=list(template.attrib), children=[])
    for child in template.children:
        if isinstance(child, Element) and child.tag == "TRACK":
            continue
        if isinstance(child, list) and child and child[0] == "MARKER":
            continue
        root.children.append(child)

    for pt_track in session.tracks:
        track = clone(exemplar_track)
        _regenerate_guids(track)
        set_line(track, "NAME", pt_track.name)
        track.children = [c for c in track.children if not (isinstance(c, Element) and c.tag == "ITEM")]

        for pt_clip in pt_track.clips:
            item = clone(exemplar_item)
            _regenerate_guids(item)
            set_line(item, "POSITION", round(pt_clip.start_seconds, 6))
            set_line(item, "LENGTH", round(pt_clip.length_seconds, 6))
            set_line(item, "NAME", pt_clip.name)
            set_line(item, "SOFFS", round(pt_clip.source_offset_seconds, 6))

            source = item.find("SOURCE")
            if source is None:
                source = clone(exemplar_source)
                item.children.append(source)
            set_line(source, "FILE", resolve_audio(pt_clip.source_filename))

            track.children.append(item)

        root.children.append(track)

    for index, pt_marker in enumerate(session.markers, start=1):
        marker = list(exemplar_marker)
        marker[1] = str(index)
        marker[2] = str(round(pt_marker.position_seconds, 6))
        marker[3] = pt_marker.name
        root.children.append(marker)

    return dump(root)


def write_rpp(session: PTSession, out_path: str | Path, **kwargs) -> None:
    text = build_rpp(session, **kwargs)
    Path(out_path).write_text(text, encoding="utf-8")
    logger.info("Wrote %s (%d tracks, %d markers)", out_path, len(session.tracks), len(session.markers))
