"""Intermediate representation the PT parser produces and the RPP writer consumes.

Deliberately decoupled from pandas/the PT export's own column layout so the RPP
writer never needs to know anything about Pro Tools' text format.
"""

from dataclasses import dataclass, field


@dataclass
class PTFile:
    filename: str
    path: str = ""  # path as PT recorded it; may not exist on this machine


@dataclass
class PTClip:
    name: str
    start_seconds: float
    length_seconds: float
    source_filename: str
    source_offset_seconds: float = 0.0
    track_name: str = ""


@dataclass
class PTMarker:
    name: str
    position_seconds: float
    comment: str = ""


@dataclass
class PTTrack:
    name: str
    clips: list[PTClip] = field(default_factory=list)


@dataclass
class PTSession:
    name: str
    sample_rate: int
    frame_rate: float  # frames per second, for timecode -> seconds conversion
    tracks: list[PTTrack] = field(default_factory=list)
    markers: list[PTMarker] = field(default_factory=list)
    files: list[PTFile] = field(default_factory=list)
