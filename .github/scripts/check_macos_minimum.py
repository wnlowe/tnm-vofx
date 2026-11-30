"""Fail if any binary in a macOS build needs a newer macOS than we support.

    python check_macos_minimum.py <app bundle, folder or .zip> <oldest macOS, e.g. 13.0>

Reads each Mach-O file's declared minimum macOS (LC_BUILD_VERSION, or
LC_VERSION_MIN_MACOSX on old binaries), including inside universal binaries
and .tar.gz archives (the bundled Reaper runtime). A library built for a newer
macOS than the user's can fail to load, and the app then quits on launch
without a word: PySide6 6.12 needs macOS 14.4 and crashed on 13.6.
"""

import io
import struct
import sys
import tarfile
import zipfile
from pathlib import Path

LC_VERSION_MIN_MACOSX = 0x24
LC_BUILD_VERSION = 0x32
MH_MAGIC_64 = 0xFEEDFACF
FAT_MAGIC_LE = 0xBEBAFECA  # CA FE BA BE read little-endian: a universal binary


def minimum_macos(data: bytes) -> tuple[int, int] | None:
    """The minimum macOS a Mach-O file declares (the highest of a universal binary's slices); None if not Mach-O."""
    if len(data) < 32:
        return None
    magic = struct.unpack_from("<I", data)[0]
    if magic == FAT_MAGIC_LE:
        count = struct.unpack_from(">I", data, 4)[0]
        found = []
        for index in range(min(count, 16)):
            _cputype, _subtype, offset, size, _align = struct.unpack_from(">IIIII", data, 8 + 20 * index)
            version = minimum_macos(data[offset : offset + size])
            if version:
                found.append(version)
        return max(found) if found else None
    if magic != MH_MAGIC_64:
        return None
    command_count = struct.unpack_from("<I", data, 16)[0]
    offset = 32
    for _ in range(command_count):
        command, size = struct.unpack_from("<II", data, offset)
        if command == LC_BUILD_VERSION:
            packed = struct.unpack_from("<I", data, offset + 12)[0]
            return packed >> 16, (packed >> 8) & 0xFF
        if command == LC_VERSION_MIN_MACOSX:
            packed = struct.unpack_from("<I", data, offset + 8)[0]
            return packed >> 16, (packed >> 8) & 0xFF
        offset += size
    return None


def _files(target: Path):
    """(name, bytes) for every file in a folder/bundle or .zip, opening .tar.gz archives too."""

    def expand(name: str, data: bytes):
        if name.endswith(".tar.gz"):
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                for member in archive.getmembers():
                    if member.isfile() and member.size >= 4096:
                        yield f"{name}!{member.name}", archive.extractfile(member).read()
        else:
            yield name, data

    if target.is_dir():
        for path in sorted(target.rglob("*")):
            if path.is_file() and not path.is_symlink() and path.stat().st_size >= 4096:
                yield from expand(str(path.relative_to(target)), path.read_bytes())
    else:
        with zipfile.ZipFile(target) as archive:
            for info in archive.infolist():
                if not info.is_dir() and info.file_size >= 4096:
                    yield from expand(info.filename, archive.read(info))


def main() -> int:
    target, oldest = Path(sys.argv[1]), tuple(int(part) for part in sys.argv[2].split(".")[:2])
    checked = 0
    too_new = []
    for name, data in _files(target):
        version = minimum_macos(data)
        if version is None:
            continue
        checked += 1
        if version > oldest:
            too_new.append((version, name))
    if not checked:
        print(f"No macOS binaries found in {target}")
        return 1
    if too_new:
        print(f"{len(too_new)} of {checked} binaries need newer than macOS {sys.argv[2]}:")
        for (major, minor), name in sorted(too_new, reverse=True)[:60]:
            print(f"  macOS {major}.{minor}: {name}")
        return 1
    print(f"All {checked} binaries run on macOS {sys.argv[2]} or later.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
