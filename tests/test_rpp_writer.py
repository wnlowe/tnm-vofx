import rpp

from tnm_vofx.ptrpp.models import PTClip, PTMarker, PTSession, PTTrack
from tnm_vofx.ptrpp.rpp_writer import build_rpp


def make_session():
    return PTSession(
        name="Test",
        sample_rate=48000,
        frame_rate=25.0,
        tracks=[
            PTTrack(
                name="VO_Hero",
                clips=[
                    PTClip(name="Line 1", start_seconds=1.0, length_seconds=2.0, source_filename="a.wav"),
                    PTClip(name="Line 2", start_seconds=5.0, length_seconds=1.0, source_filename="b.wav"),
                ],
            ),
        ],
        markers=[PTMarker(name="Start", position_seconds=0.0)],
    )


def test_output_parses_back_cleanly():
    text = build_rpp(make_session())
    tree = rpp.loads(text)
    assert tree.tag == "REAPER_PROJECT"


def test_tracks_and_items_and_markers_present():
    tree = rpp.loads(build_rpp(make_session()))
    tracks = [c for c in tree if hasattr(c, "tag") and c.tag == "TRACK"]
    assert len(tracks) == 1
    items = [c for c in tracks[0] if hasattr(c, "tag") and c.tag == "ITEM"]
    assert len(items) == 2
    markers = [c for c in tree if isinstance(c, list) and c and c[0] == "MARKER"]
    assert len(markers) == 1
    assert markers[0][3] == "Start"


def test_item_fields_mapped_correctly():
    tree = rpp.loads(build_rpp(make_session()))
    track = tree.find("TRACK")
    item = track.find("ITEM")
    from tnm_vofx.ptrpp.rpp_chunks import get_line

    assert get_line(item, "POSITION")[1] == "1.0"
    assert get_line(item, "LENGTH")[1] == "2.0"
    assert get_line(item, "NAME")[1] == "Line 1"


def test_item_guids_are_unique_across_clips():
    tree = rpp.loads(build_rpp(make_session()))
    from tnm_vofx.ptrpp.rpp_chunks import get_line

    track = tree.find("TRACK")
    items = [c for c in track if hasattr(c, "tag") and c.tag == "ITEM"]
    guids = [get_line(item, "IGUID")[1] for item in items]
    assert len(guids) == len(set(guids))


def test_audio_resolver_applied_to_source_file():
    text = build_rpp(make_session(), resolve_audio=lambda fn: f"resolved/{fn}")
    assert "resolved/a.wav" in text
    assert "resolved/b.wav" in text


def test_names_with_spaces_are_quoted():
    session = make_session()
    session.tracks[0].clips[0].name = "Name With Spaces"
    text = build_rpp(session)
    assert '"Name With Spaces"' in text
