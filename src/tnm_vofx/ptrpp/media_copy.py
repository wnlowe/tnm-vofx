"""Copies a session's source audio into a "Media" folder next to the new .rpp.

Like a project Reaper creates itself, the converted session then carries its
own audio: the .rpp refers to "Media/<file>" (relative to the .rpp), so the
whole folder can be moved or archived as one. The originals are only read,
never moved or changed, so the Pro Tools session keeps working.

Converting again into the same place is quick: a file already in Media with
the same name and size is reused. A same-named file that differs is kept, and
the new one is copied as "<name>_2.wav" (then _3, ...).

Copies go to a temporary name first and are renamed when complete, so a
cancelled or failed copy never leaves a half-written file that looks finished.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from tnm_vofx.ptrpp.models import PTSession

logger = logging.getLogger("tnm_vofx.ptrpp.media_copy")

MEDIA_DIRNAME = "Media"
_CHUNK = 1024 * 1024


class CopyCancelled(Exception):
    """The user cancelled the copy."""


@dataclass
class MediaPlan:
    media_dir: Path
    # PT filename (lowercased) -> name of the file inside media_dir
    names: dict[str, str] = field(default_factory=dict)
    # (source, destination) pairs still to be copied
    copies: list[tuple[Path, Path]] = field(default_factory=list)
    reused: int = 0

    @property
    def total_bytes(self) -> int:
        return sum(source.stat().st_size for source, _ in self.copies)

    def resolve(self, filename: str) -> str:
        """The FILE path to write in the .rpp: relative to the .rpp, e.g. "Media/take.wav"."""
        return f"{self.media_dir.name}/{self.names[Path(filename).name.lower()]}"


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _destination_name(source: Path, media_dir: Path, taken: set[str]) -> tuple[str, bool]:
    """(name in media_dir, already there?) for `source`: reuse a same-size file, else the first free name."""
    size = source.stat().st_size
    n = 1
    while True:
        name = source.name if n == 1 else f"{source.stem}_{n}{source.suffix}"
        if name.lower() not in taken:
            existing = media_dir / name
            if not existing.exists():
                return name, False
            if existing.is_file() and (_same_file(existing, source) or existing.stat().st_size == size):
                return name, True
        n += 1


def plan_media_copy(session: PTSession, find_file: Callable[[str], Path | None], rpp_path: str | Path) -> MediaPlan:
    """Work out which source files go where in the Media folder next to `rpp_path`. Copies nothing."""
    plan = MediaPlan(media_dir=Path(rpp_path).parent / MEDIA_DIRNAME)
    taken: set[str] = set()
    for track in session.tracks:
        for clip in track.clips:
            key = Path(clip.source_filename).name.lower()
            if clip.source_missing or key in plan.names:
                continue
            source = find_file(clip.source_filename)
            if source is None:
                continue
            name, already_there = _destination_name(source, plan.media_dir, taken)
            taken.add(name.lower())
            plan.names[key] = name
            if already_there:
                plan.reused += 1
            else:
                plan.copies.append((source, plan.media_dir / name))
    return plan


def copy_media(
    plan: MediaPlan,
    progress: Callable[[int, int, str], None] | None = None,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Copy the planned files. progress(bytes_done, bytes_total, current_filename) is called as it goes.

    Raises CopyCancelled if is_cancelled() turns true; files already finished are kept.
    """
    plan.media_dir.mkdir(parents=True, exist_ok=True)
    total = plan.total_bytes
    done = 0
    for source, destination in plan.copies:
        partial = destination.with_name(destination.name + ".partial")
        try:
            with source.open("rb") as src, partial.open("wb") as dst:
                while chunk := src.read(_CHUNK):
                    if is_cancelled():
                        raise CopyCancelled
                    dst.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total, source.name)
            os.replace(partial, destination)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        try:
            os.utime(destination, (source.stat().st_atime, source.stat().st_mtime))
        except OSError:
            pass
    logger.info(
        "Copied %d file(s) into %s (%d already there)",
        len(plan.copies),
        plan.media_dir,
        plan.reused,
    )
