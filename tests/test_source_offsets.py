"""Clip start points inside their audio files, using the trimmed real PT export."""

import struct
from pathlib import Path

import pytest
import rpp

from tnm_vofx.ptrpp.audio_resolver import AudioResolver
from tnm_vofx.ptrpp.pt_parser import parse_session_info_text
from tnm_vofx.ptrpp.rpp_writer import build_rpp
from tnm_vofx.ptrpp.source_offsets import assign_source_offsets, read_wav_timing

REAL_FIXTURE = Path(__file__).parent / "fixtures" / "real_session_info_ANON_spaces.txt"
RATE = 100  # tiny sample rate keeps test files small; offsets are in seconds either way
PREFIX = "000000_PRJ_ ActorName01_"


def write_wav(path: Path, duration_s: float, bwf_start_s: float | None, rate: int = RATE) -> Path:
    """Mono 8-bit WAV, optionally with a bext chunk stamping its timeline start."""
    data = b"\x80" * int(duration_s * rate)
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate, 1, 8)
    chunks = b"fmt " + struct.pack("<I", len(fmt)) + fmt
    if bwf_start_s is not None:
        bext = bytearray(602)
        struct.pack_into("<Q", bext, 338, round(bwf_start_s * rate))
        chunks += b"bext" + struct.pack("<I", len(bext)) + bytes(bext)
    chunks += b"data" + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) % 2 else b"")
    path.write_bytes(b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks)
    return path


def tc60(h, m, s, f):
    return h * 3600 + m * 60 + s + f / 60


def test_read_wav_timing(tmp_path):
    timing = read_wav_timing(write_wav(tmp_path / "a.wav", 12.5, 81.8))
    assert timing.sample_rate == RATE
    assert timing.duration_seconds == pytest.approx(12.5)
    assert timing.start_seconds == pytest.approx(81.8)
    assert read_wav_timing(write_wav(tmp_path / "b.wav", 1, None)).start_seconds is None
    (tmp_path / "junk.wav").write_bytes(b"not a wav")
    assert read_wav_timing(tmp_path / "junk.wav") is None


@pytest.fixture
def audio_dir(tmp_path):
    d = tmp_path / "Audio Files"
    d.mkdir()
    # Each file starts where its full-length clip sits in the session.
    write_wav(d / f"{PREFIX}4060_01.wav", 230, tc60(0, 1, 21, 48))
    write_wav(d / f"{PREFIX}4060_02.wav", 45, tc60(0, 5, 8, 6))
    write_wav(d / f"{PREFIX}4061_01.wav", 230, tc60(0, 1, 21, 48))
    write_wav(d / f"{PREFIX}Zoom RECORD_01.wav", 230, tc60(0, 1, 21, 48))
    return d


def _converted(audio_dir):
    session = parse_session_info_text(REAL_FIXTURE.read_text(encoding="utf-8"))
    resolver = AudioResolver(audio_dir)
    report = assign_source_offsets(session, resolver.find)
    return session, report, resolver


def _clip(session, track, name):
    return next(c for t in session.tracks if t.name == track for c in t.clips if c.name == f"{PREFIX}{name}")


def test_select_clips_start_inside_their_file(audio_dir):
    session, report, _ = _converted(audio_dir)
    assert report.missing_clips == [] and report.estimated_clips == []

    full = _clip(session, "000000_PRJ_ ActorName01_4060", "4060_01")
    assert full.source_offset_seconds == pytest.approx(0, abs=1e-6)

    select = _clip(session, "SELECTS", "4060_01-02")
    assert select.source_offset_seconds == pytest.approx(tc60(0, 4, 33, 38) - tc60(0, 1, 21, 48))
    select2 = _clip(session, "SELECTS", "4060_02-02")
    assert select2.source_offset_seconds == pytest.approx(tc60(0, 5, 22, 40) - tc60(0, 5, 8, 6))


def test_head_trimmed_full_clip_gets_offset_from_timestamp(audio_dir):
    # File actually starts 2 s before its clip: the clip was trimmed at the head.
    write_wav(audio_dir / f"{PREFIX}4060_02.wav", 47, tc60(0, 5, 8, 6) - 2)
    session, _, _ = _converted(audio_dir)
    assert _clip(session, "000000_PRJ_ ActorName01_4060", "4060_02").source_offset_seconds == pytest.approx(2.0)


def test_missing_file_becomes_empty_missing_item(audio_dir):
    (audio_dir / f"{PREFIX}Zoom RECORD_01.wav").unlink()
    session, report, resolver = _converted(audio_dir)
    assert report.missing_files == [f"{PREFIX}Zoom RECORD_01.wav"]
    assert report.missing_clips == [f"{PREFIX}Zoom RECORD: {PREFIX}Zoom RECORD_01"]

    project = rpp.loads(build_rpp(session, resolve_audio=resolver.resolve))
    zoom_track = next(t for t in project.findall("TRACK") if t.find("NAME")[1] == f"{PREFIX}Zoom RECORD")
    item = zoom_track.find("ITEM")
    assert item.find("NAME")[1] == f"MISSING: {PREFIX}Zoom RECORD_01"
    assert item.find("SOURCE") is None  # empty item
    assert float(item.find("POSITION")[1]) == pytest.approx(tc60(0, 1, 21, 48))
    assert float(item.find("LENGTH")[1]) > 0


def test_file_without_timestamp_is_estimated_from_timeline(audio_dir):
    write_wav(audio_dir / f"{PREFIX}4060_01.wav", 230, None)
    session, report, _ = _converted(audio_dir)
    select = _clip(session, "SELECTS", "4060_01-02")
    # Earliest clip from that file is the full-length one at 00:01:21:48.
    assert select.source_offset_seconds == pytest.approx(tc60(0, 4, 33, 38) - tc60(0, 1, 21, 48))
    assert f"SELECTS: {PREFIX}4060_01-02" in report.estimated_clips


def test_timestamp_that_does_not_fit_falls_back_to_estimate(audio_dir):
    # A timestamp putting the clip past the end of the file can't be right.
    write_wav(audio_dir / f"{PREFIX}4060_02.wav", 45, 0.0)
    session, report, _ = _converted(audio_dir)
    assert _clip(session, "SELECTS", "4060_02-02").source_offset_seconds == pytest.approx(
        tc60(0, 5, 22, 40) - tc60(0, 5, 8, 6)
    )
    assert f"SELECTS: {PREFIX}4060_02-02" in report.estimated_clips


def test_offsets_written_to_rpp(audio_dir):
    session, _, resolver = _converted(audio_dir)
    project = rpp.loads(build_rpp(session, resolve_audio=resolver.resolve))
    selects = next(t for t in project.findall("TRACK") if t.find("NAME")[1] == "SELECTS")
    first = selects.findall("ITEM")[0]
    assert float(first.find("SOFFS")[1]) == pytest.approx(tc60(0, 4, 33, 38) - tc60(0, 1, 21, 48), abs=1e-5)
    assert first.find("SOURCE").find("FILE")[1].endswith(f"{PREFIX}4060_01.wav")
