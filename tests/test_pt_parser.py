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


def test_parses_markers_with_real_pt_uppercase_columns():
    # Column set from a real Pro Tools export (values padded with spaces, as PT writes them).
    text = (
        "SESSION NAME:\tReal\n"
        "SAMPLE RATE:\t48000.000000\n"
        "TIMECODE FORMAT:\t24 Frame\n"
        "\n"
        "M A R K E R S   L I S T I N G\n"
        "#   \tLOCATION     \tTIME REFERENCE    \tUNITS    \tNAME     \tTRACK NAME   \tTRACK TYPE   \tCOMMENTS\n"
        "1   \t01:00:00:00  \t0                 \tSamples  \tStart    \tMarkers      \tRuler        \t\n"
        "2   \t01:00:01:12  \t72000             \tSamples  \tLine 2   \tMarkers      \tRuler        \tnote\n"
    )
    session = parse_session_info_text(text)
    assert [m.name for m in session.markers] == ["Start", "Line 2"]
    assert session.markers[0].position_seconds == pytest.approx(3600.0)
    assert session.markers[1].position_seconds == pytest.approx(3601.5)
    assert session.markers[1].comment == "note"


def test_marker_falls_back_to_sample_time_reference_when_location_is_bars_beats():
    text = (
        "SAMPLE RATE:\t48000\n"
        "\n"
        "M A R K E R S   L I S T I N G\n"
        "#\tLOCATION\tTIME REFERENCE\tUNITS\tNAME\tCOMMENTS\n"
        "1\t3| 1| 000\t96000\tSamples\tBar 3\t\n"
    )
    assert parse_session_info_text(text).markers[0].position_seconds == pytest.approx(2.0)


def test_drop_frame_and_subframe_timecode():
    assert timecode_to_seconds("00:00:01;15", 30) == pytest.approx(1.5)
    assert timecode_to_seconds("00:00:01:15.40", 30) == pytest.approx(1.5)


_REAL_FILES_SECTION = """SESSION NAME:\t000000_PRJ_ ActorName01_CharacterName01_REC
SAMPLE RATE:\t96000.000000
BIT DEPTH:\t24-bit
SESSION START TIMECODE:\t00:00:00:00
TIMECODE FORMAT:\t60 Frame
# OF AUDIO TRACKS:\t6


O N L I N E  F I L E S  I N  S E S S I O N
Filename                                      \tLocation
000000_PRJ_ ActorName01_4060_01.wav           \tStorage Volume 01:Source:000000_PRJ_ ActorName01_CharacterName01_REC:Audio Files:
000000_PRJ_ ActorName01_Zoom RECORD_01.wav    \tStorage Volume 01:Source:000000_PRJ_ ActorName01_CharacterName01_REC:Audio Files:
"""


@pytest.mark.parametrize("separator", ["\t", "spaces"])
def test_parses_real_online_files_section(separator):
    # From a real export (names anonymized). Also parsed with tabs replaced by
    # spaces, which is what a copy/paste of the export can turn them into.
    text = _REAL_FILES_SECTION if separator == "\t" else _REAL_FILES_SECTION.replace("\t", "    ")
    session = parse_session_info_text(text)
    assert session.name == "000000_PRJ_ ActorName01_CharacterName01_REC"
    assert session.sample_rate == 96000
    assert session.frame_rate == 60
    assert [f.filename for f in session.files] == [
        "000000_PRJ_ ActorName01_4060_01.wav",
        "000000_PRJ_ ActorName01_Zoom RECORD_01.wav",
    ]
    assert session.files[1].path.startswith("Storage Volume 01:Source:")


# --- trimmed real export (anonymized), as pasted: space-aligned -------------

REAL_FIXTURE = Path(__file__).parent / "fixtures" / "real_session_info_ANON_spaces.txt"


def _real_session():
    return parse_session_info_text(REAL_FIXTURE.read_text(encoding="utf-8"))


def test_real_export_tracks_including_empty_and_muted():
    session = _real_session()
    assert [(t.name, len(t.clips), t.muted) for t in session.tracks] == [
        ("000000_PRJ_ ActorName01_4060", 2, False),
        ("SELECTS", 2, False),
        ("ALTS", 0, False),
        ("000000_PRJ_ ActorName01_4061", 1, True),
        ("000000_PRJ_ ActorName01_Zoom RECORD", 1, False),
    ]


def test_real_export_clip_timing_and_source_files():
    tracks = {t.name: t for t in _real_session().tracks}
    first = tracks["000000_PRJ_ ActorName01_4060"].clips[0]
    assert first.name == "000000_PRJ_ ActorName01_4060_01"
    assert first.start_seconds == pytest.approx(81 + 48 / 60)  # 00:01:21:48 at 60 fps
    assert first.length_seconds == pytest.approx((5 * 60 + 8 + 3 / 60) - (81 + 48 / 60))
    assert first.source_filename == "000000_PRJ_ ActorName01_4060_01.wav"

    select = tracks["SELECTS"].clips[0]
    assert select.name == "000000_PRJ_ ActorName01_4060_01-02"
    assert select.source_filename == "000000_PRJ_ ActorName01_4060_01.wav"  # via ONLINE CLIPS

    zoom = tracks["000000_PRJ_ ActorName01_Zoom RECORD"].clips[0]
    assert zoom.source_filename == "000000_PRJ_ ActorName01_Zoom RECORD_01.wav"


def _as_tab_separated(text: str) -> str:
    """Emulate PT's real output: tab-separated columns (the paste had spaces)."""
    import re

    from tnm_vofx.ptrpp.pt_parser import _SECTION_HEADER_RE

    out = []
    for line in text.splitlines():
        meta = re.match(r"^([A-Z#][A-Z #\-]*):\s*(.*)$", line)
        if _SECTION_HEADER_RE.match(line.strip()):
            out.append(line)
        elif meta and not line.startswith("CHANNEL"):
            out.append(f"{meta.group(1)}:\t{meta.group(2)}")
        else:
            out.append(re.sub(r"(?<=\S) {2,}(?=\S)", "\t", line))
    # The double space inside this marker name must stay a double space with tabs.
    return "\n".join(out).replace("BULLET HIT-REACT\tARMOR HEAVY", "BULLET HIT-REACT  ARMOR HEAVY")


def test_real_export_markers():
    markers = parse_session_info_text(_as_tab_separated(REAL_FIXTURE.read_text(encoding="utf-8"))).markers
    assert [m.name for m in markers] == [
        "SPOPKEN",
        "PROJECTED",
        "BULLET HIT-REACT  ARMOR HEAVY",  # double space inside the name survives with tabs
        "GUARDIAN CRTR BREATHING_PAIN/EFFORT",
        "CHOKED",
    ]
    assert markers[0].position_seconds == pytest.approx(2 + 10 / 60)
    assert markers[2].position_seconds == pytest.approx(3600 + 8 * 60 + 4 + 40 / 60)


def test_real_export_with_tabs_parses_the_same_as_spaces():
    spaced = _real_session()
    tabbed = parse_session_info_text(_as_tab_separated(REAL_FIXTURE.read_text(encoding="utf-8")))
    summary = lambda s: [(t.name, t.muted, [(c.name, c.source_filename) for c in t.clips]) for t in s.tracks]
    assert summary(tabbed) == summary(spaced)
    assert len(tabbed.markers) == len(spaced.markers) == 5


# --- frame-rate math ----------------------------------------------------------


def test_fractional_rates_run_slower_than_clock():
    # 29.97 non-drop: one hour of timecode = 108000 frames = 3603.6 real seconds.
    assert timecode_to_seconds("01:00:00:00", 29.97, drop_frame=False) == pytest.approx(3603.6)
    # 23.976: 24 frames per timecode second, each timecode second is 1.001 s.
    assert timecode_to_seconds("00:00:10:00", 23.976) == pytest.approx(10.01)
    # 59.94 non-drop.
    assert timecode_to_seconds("00:01:00:00", 59.94, drop_frame=False) == pytest.approx(60.06)


def test_drop_frame_tracks_clock_time():
    # Drop-frame skips frame labels so the timecode stays at clock time.
    assert timecode_to_seconds("01:00:00;00", 29.97) == pytest.approx(3600.0, abs=0.004)
    assert timecode_to_seconds("00:10:00;00", 29.97) == pytest.approx(600.0, abs=0.001)
    # First label after a dropped pair: 00:01:00;02 is frame 1800.
    assert timecode_to_seconds("00:01:00;02", 29.97) == pytest.approx(1800 * 1001 / 30000)
    assert timecode_to_seconds("01:00:00:00", 59.94, drop_frame=True) == pytest.approx(3600.0, abs=0.004)


def test_integer_rates_unchanged():
    assert timecode_to_seconds("00:01:21:48", 60) == pytest.approx(81.8)
    assert timecode_to_seconds("01:00:00:00", 25) == pytest.approx(3600.0)


def _session_with_clip(fmt_line: str, start: str, end: str):
    text = (
        "SAMPLE RATE:\t48000\n"
        f"TIMECODE FORMAT:\t{fmt_line}\n\n"
        "T R A C K  L I S T I N G\n"
        "TRACK NAME:\tVO\n"
        "STATE:\t\n"
        "CHANNEL\tEVENT\tCLIP NAME\tSTART TIME\tEND TIME\tDURATION\tSTATE\n"
        f"1\t1\tclip\t{start}\t{end}\t0\tUnmuted\n"
    )
    return parse_session_info_text(text).tracks[0].clips[0]


def test_drop_frame_session_header_applies_to_clips():
    clip = _session_with_clip("29.97 Drop Frame", "01:00:00:00", "01:00:01:00")
    assert clip.start_seconds == pytest.approx(3600.0, abs=0.004)


def test_clip_times_exported_in_samples_are_exact():
    clip = _session_with_clip("60 Frame", "48000", "96024")
    assert clip.start_seconds == pytest.approx(1.0)
    assert clip.length_seconds == pytest.approx(1.0005)


def test_clip_times_in_min_secs():
    clip = _session_with_clip("25 Frame", "1:21.500", "1:23.000")
    assert clip.start_seconds == pytest.approx(81.5)


def test_unreadable_time_format_explains_how_to_export():
    with pytest.raises(ValueError, match="Time Format to Samples"):
        _session_with_clip("25 Frame", "3| 1| 000", "4| 1| 000")
