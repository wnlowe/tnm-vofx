"""Headless CLI for the PT -> RPP converter. No Qt/FastAPI/reapy imports here
(keep this module graph clean so it never needs the GUI stack installed)."""

from pathlib import Path

import typer

from tnm_vofx.ptrpp.audio_resolver import AudioResolver
from tnm_vofx.ptrpp.media_copy import copy_media, plan_media_copy
from tnm_vofx.ptrpp.pt_parser import parse_session_info_text
from tnm_vofx.ptrpp.rpp_writer import write_rpp
from tnm_vofx.ptrpp.source_offsets import assign_source_offsets

app = typer.Typer(add_completion=False)


@app.command()
def convert(
    session_info_txt: Path = typer.Argument(..., help='Pro Tools "Session Info as Text" export'),
    out_rpp: Path = typer.Argument(..., help="Output .rpp path"),
    audio_dir: Path = typer.Option(
        ..., "--audio-dir", exists=True, file_okay=False, help="Folder containing the session's audio files"
    ),
    template: Path = typer.Option(
        None, "--template", help="Optional Reaper project to start from; its own tracks and settings are kept"
    ),
):

    text = session_info_txt.read_text(encoding="utf-8")
    session = parse_session_info_text(text)

    resolver = AudioResolver(audio_dir, rpp_dir=out_rpp.parent)
    report = assign_source_offsets(session, resolver.find)

    plan = plan_media_copy(session, resolver.find, out_rpp)
    current = [""]

    def show_progress(done: int, total: int, name: str) -> None:
        if name != current[0]:
            current[0] = name
            typer.echo(f"Copying {name} ({done * 100 // max(total, 1)}%)")

    copy_media(plan, show_progress)
    write_rpp(session, out_rpp, template_path=template, resolve_audio=plan.resolve)

    typer.echo(f"Wrote {out_rpp} ({len(session.tracks)} tracks, {len(session.markers)} markers)")
    typer.echo(f"Audio is in {plan.media_dir} ({len(plan.copies)} file(s) copied, {plan.reused} already there)")
    if report.missing_files:
        typer.secho(
            f"{len(report.missing_files)} audio file(s) not found; {len(report.missing_clips)} clip(s) "
            'were placed as empty "MISSING: ..." items:',
            fg=typer.colors.YELLOW,
        )
        for name in report.missing_files:
            typer.echo(f"  - {name}")
    if report.estimated_clips:
        typer.secho(
            f"{len(report.estimated_clips)} clip(s) had no timestamp in their audio file; their start "
            "point in the file was estimated from the timeline.",
            fg=typer.colors.YELLOW,
        )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
