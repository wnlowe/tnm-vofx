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


TEMPLATE = """<REAPER_PROJECT 0.1 "7.27/macOS-arm64" 1732000000
  SAMPLERATE 96000 0 0
  MARKER 1 0 "Template Start" 0 0 1 B {11111111-1111-1111-1111-111111111111} 0
  MARKER 4 10 "Template Later" 0 0 1 B {33333333-3333-3333-3333-333333333333} 0
  <TRACK {22222222-2222-2222-2222-222222222222}
    NAME "Ref Track"
    <FXCHAIN
      SHOW 0
    >
    <ITEM
      POSITION 0
      LENGTH 1
      NAME "template item"
    >
  >
>
"""


def _with_template(tmp_path):
    path = tmp_path / "template.rpp"
    path.write_text(TEMPLATE, encoding="utf-8")
    return rpp.loads(build_rpp(make_session(), template_path=path))


def test_template_tracks_and_markers_are_kept(tmp_path):
    tree = _with_template(tmp_path)
    tracks = tree.findall("TRACK")
    assert [t.find("NAME")[1] for t in tracks] == ["Ref Track", "VO_Hero"]  # new tracks after template's
    assert tracks[0].find("FXCHAIN") is not None
    assert tracks[0].find("ITEM").find("NAME")[1] == "template item"
    assert tree.find("SAMPLERATE")[1] == "96000"


def test_new_tracks_are_fresh_not_copies_of_the_template(tmp_path):
    new_track = _with_template(tmp_path).findall("TRACK")[1]
    assert new_track.find("FXCHAIN") is None
    assert [i.find("NAME")[1] for i in new_track.findall("ITEM")] == ["Line 1", "Line 2"]
    assert new_track.attrib[0] != "{22222222-2222-2222-2222-222222222222}"


def test_new_markers_numbered_after_template_markers(tmp_path):
    tree = _with_template(tmp_path)
    markers = [c for c in tree if isinstance(c, list) and c and c[0] == "MARKER"]
    assert [(m[1], m[3]) for m in markers] == [("1", "Template Start"), ("4", "Template Later"), ("5", "Start")]
    # All markers stay before the tracks, where Reaper keeps them.
    children = list(tree)
    first_track = next(i for i, c in enumerate(children) if getattr(c, "tag", None) == "TRACK")
    assert all(children.index(m) < first_track for m in markers)


def test_missing_clip_is_an_empty_item():
    session = make_session()
    session.tracks[0].clips[1].source_missing = True
    items = rpp.loads(build_rpp(session)).find("TRACK").findall("ITEM")
    assert items[1].find("NAME")[1] == "MISSING: Line 2"
    assert items[1].find("SOURCE") is None
    assert items[0].find("SOURCE") is not None
