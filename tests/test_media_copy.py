"""The converter copies the session's audio into a Media folder next to the .rpp."""

from pathlib import Path

import pytest
import rpp

from tnm_vofx.ptrpp.audio_resolver import AudioResolver
from tnm_vofx.ptrpp.media_copy import CopyCancelled, copy_media, plan_media_copy
from tnm_vofx.ptrpp.models import PTClip, PTSession, PTTrack
from tnm_vofx.ptrpp.rpp_writer import build_rpp


def clip(name, filename, missing=False):
    return PTClip(
        name=name,
        start_seconds=0.0,
        length_seconds=1.0,
        source_filename=filename,
        source_missing=missing,
    )


@pytest.fixture
def setup(tmp_path):
    audio = tmp_path / "PT Session" / "Audio Files"
    (audio / "sub").mkdir(parents=True)
    (audio / "a.wav").write_bytes(b"A" * 3000)
    (audio / "sub" / "b.wav").write_bytes(b"B" * 10)
    (audio / "unused.wav").write_bytes(b"U")
    session = PTSession(
        name="S",
        sample_rate=48000,
        frame_rate=24.0,
        tracks=[
            PTTrack(
                name="T1",
                clips=[clip("a1", "a.wav"), clip("a2", "A.WAV"), clip("b", "b.wav")],
            ),
            PTTrack(name="T2", clips=[clip("gone", "gone.wav", missing=True)]),
        ],
    )
    out = tmp_path / "Reaper" / "Show.rpp"
    out.parent.mkdir()
    return session, AudioResolver(audio), out, audio


def test_copies_only_used_files_once_and_rpp_points_at_media(setup):
    session, resolver, out, audio = setup
    plan = plan_media_copy(session, resolver.find, out)
    copy_media(plan)

    media = out.parent / "Media"
    assert sorted(p.name for p in media.iterdir()) == ["a.wav", "b.wav"]
    assert (media / "a.wav").read_bytes() == b"A" * 3000
    assert (audio / "a.wav").exists()  # originals left in place

    tree = rpp.loads(build_rpp(session, resolve_audio=plan.resolve))
    files = [line[1] for line in _walk(tree) if isinstance(line, list) and line and line[0] == "FILE"]
    assert files == [
        "Media/a.wav",
        "Media/a.wav",
        "Media/b.wav",
    ]  # missing clip has no source


def test_reconverting_reuses_files_already_there(setup):
    session, resolver, out, _ = setup
    copy_media(plan_media_copy(session, resolver.find, out))
    again = plan_media_copy(session, resolver.find, out)
    assert again.copies == []
    assert again.reused == 2
    assert again.resolve("a.wav") == "Media/a.wav"


def test_a_different_file_with_the_same_name_is_kept_and_renamed(setup):
    session, resolver, out, _ = setup
    media = out.parent / "Media"
    media.mkdir()
    (media / "a.wav").write_bytes(b"something else")
    plan = plan_media_copy(session, resolver.find, out)
    copy_media(plan)
    assert (media / "a.wav").read_bytes() == b"something else"
    assert (media / "a_2.wav").read_bytes() == b"A" * 3000
    assert plan.resolve("a.wav") == "Media/a_2.wav"


def test_progress_reports_bytes(setup):
    session, resolver, out, _ = setup
    seen = []
    copy_media(
        plan_media_copy(session, resolver.find, out),
        lambda d, t, n: seen.append((d, t, n)),
    )
    assert seen[-1][0] == seen[-1][1] == 3010
    assert {name for _, _, name in seen} == {"a.wav", "b.wav"}


def test_cancel_leaves_no_partial_file(setup):
    session, resolver, out, _ = setup
    plan = plan_media_copy(session, resolver.find, out)
    with pytest.raises(CopyCancelled):
        copy_media(plan, is_cancelled=lambda: True)
    assert list((out.parent / "Media").iterdir()) == []


def test_media_folder_already_holding_the_originals(tmp_path):
    """Audio folder picked *is* the Media folder next to the .rpp: nothing to copy."""
    media = tmp_path / "Media"
    media.mkdir()
    (media / "a.wav").write_bytes(b"A")
    session = PTSession(
        name="S",
        sample_rate=48000,
        frame_rate=24.0,
        tracks=[PTTrack("T", [clip("a", "a.wav")])],
    )
    plan = plan_media_copy(session, AudioResolver(media).find, tmp_path / "Show.rpp")
    assert plan.copies == []
    assert plan.resolve("a.wav") == "Media/a.wav"


def _walk(element):
    for child in element.children:
        yield child
        if hasattr(child, "children"):
            yield from _walk(child)


def test_converter_window_copies_then_writes(setup, qtbot, monkeypatch):
    from tnm_vofx.ptrpp.gui import converter_window as module

    session, _resolver, out, audio = setup
    monkeypatch.setattr(module, "parse_session_info_text", lambda text: session)
    export = out.parent / "export.txt"
    export.write_text("x", encoding="utf-8")

    window = module.ConverterWindow()
    qtbot.addWidget(window)
    window.session_field.setText(str(export))
    window.audio_dir_field.setText(str(audio))
    window.out_field.setText(str(out))
    window._on_convert()
    qtbot.waitUntil(lambda: out.exists(), timeout=5000)

    assert (out.parent / "Media" / "a.wav").exists()
    assert "Media/a.wav" in out.read_text(encoding="utf-8")
    assert "2 file(s) copied" in window.status_label.text()
    assert window.convert_button.isEnabled()
    assert not Path(str(out) + ".partial").exists()
