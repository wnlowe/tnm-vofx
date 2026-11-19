"""Tests against a SYNTHETIC fixture built from documented PT export structure.

This fixture is hand-authored, NOT captured from a real Pro Tools export. It
verifies the parser's logic is internally consistent; it does NOT prove the
parser matches real Pro Tools output. Replace/extend with a real sample ASAP.
"""

from pathlib import Path

import pytest

from tnm_vofx.ptrpp.pt_parser import parse_session_info_text, timecode_to_seconds

FIXTURE = Path(__file__).parent / "fixtures" / "sample_session_info_SYNTHETIC.txt"


def test_timecode_to_seconds():
    assert timecode_to_seconds("01:00:00:00", 25.0) == pytest.approx(3600.0)
    assert timecode_to_seconds("00:00:01:00", 25.0) == pytest.approx(1.0)
    assert timecode_to_seconds("00:00:00:12", 25.0) == pytest.approx(0.48)


def test_parses_session_meta():
    session = parse_session_info_text(FIXTURE.read_text(encoding="utf-8"))
    assert session.name == "Test Game VO Session"
    assert session.sample_rate == 48000
    assert session.frame_rate == 25.0


def test_parses_files():
    session = parse_session_info_text(FIXTURE.read_text(encoding="utf-8"))
    filenames = {f.filename for f in session.files}
    assert filenames == {"Hero_Line_01.wav", "Hero_Line_02.wav", "Villain_Line_01.wav"}


def test_parses_markers_relative_to_session_start():
    session = parse_session_info_text(FIXTURE.read_text(encoding="utf-8"))
    assert len(session.markers) == 2
    assert session.markers[0].name == "Scene Start"
    assert session.markers[0].position_seconds == pytest.approx(3600.0)
    assert session.markers[1].name == "Scene End"
    assert session.markers[1].position_seconds == pytest.approx(3610.0)


def test_parses_tracks_and_clips_with_correct_track_association():
    session = parse_session_info_text(FIXTURE.read_text(encoding="utf-8"))
    by_name = {t.name: t for t in session.tracks}
    assert set(by_name) == {"VO_Hero", "VO_Villain"}

    hero_clips = by_name["VO_Hero"].clips
    assert [c.name for c in hero_clips] == ["Hero_Line_01", "Hero_Line_02"]
    assert hero_clips[0].start_seconds == pytest.approx(3601.0)
    assert hero_clips[0].length_seconds == pytest.approx(2.48)
    assert hero_clips[0].source_filename == "Hero_Line_01.wav"

    villain_clips = by_name["VO_Villain"].clips
    assert [c.name for c in villain_clips] == ["Villain_Line_01"]
    assert villain_clips[0].start_seconds == pytest.approx(3600.0)
