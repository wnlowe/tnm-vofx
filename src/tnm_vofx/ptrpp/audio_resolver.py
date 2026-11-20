"""Resolves PT 'File List' filenames to real paths on disk under a user-supplied folder.

Matches by filename only (case-insensitive) -- PT's own recorded path is almost
never valid on the machine doing the conversion, so we search instead of trusting it.
"""

import logging
from pathlib import Path

logger = logging.getLogger("tnm_vofx.ptrpp.audio_resolver")


class AudioResolver:
    def __init__(self, audio_dir: str | Path | None, rpp_dir: str | Path | None = None):
        self.audio_dir = Path(audio_dir) if audio_dir else None
        self.rpp_dir = Path(rpp_dir) if rpp_dir else None
        self._index: dict[str, Path] = {}
        self.unresolved: list[str] = []
        if self.audio_dir and self.audio_dir.is_dir():
            for path in self.audio_dir.rglob("*"):
                if path.is_file():
                    self._index.setdefault(path.name.lower(), path)

    def find(self, filename: str) -> Path | None:
        """The file on disk for a PT filename, or None (doesn't record it as unresolved)."""
        return self._index.get(Path(filename).name.lower())

    def resolve(self, filename: str) -> str:
        match = self.find(filename)
        if match is None:
            self.unresolved.append(filename)
            logger.warning("Could not resolve source file: %s", filename)
            return filename

        if self.rpp_dir:
            try:
                return str(match.relative_to(self.rpp_dir)).replace("\\", "/")
            except ValueError:
                pass
        return str(match).replace("\\", "/")
