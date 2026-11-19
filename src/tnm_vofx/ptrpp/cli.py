"""Headless CLI for the PT -> RPP converter. No Qt/FastAPI/reapy imports here
(keep this module graph clean so it never needs the GUI stack installed)."""

from pathlib import Path

import typer

from tnm_vofx.ptrpp.audio_resolver import AudioResolver
from tnm_vofx.ptrpp.pt_parser import parse_session_info_text
from tnm_vofx.ptrpp.rpp_writer import write_rpp

app = typer.Typer(add_completion=False)


@app.command()
def convert(
    session_info_txt: Path = typer.Argument(..., help='Pro Tools "Session Info as Text" export'),
    out_rpp: Path = typer.Argument(..., help="Output .rpp path"),
    audio_dir: Path = typer.Option(None, "--audio-dir", help="Folder to search for referenced source audio"),
    template: Path = typer.Option(
        None, "--template", help="A real Reaper-saved .rpp to clone chunk structure from (strongly recommended)"
    ),
):
    if not template:
        typer.secho(
            "Warning: no --template given, using the bundled best-effort fallback template "
            "(not verified against a real Reaper save). Pass --template with a real .rpp for reliable output.",
            fg=typer.colors.YELLOW,
        )

    text = session_info_txt.read_text(encoding="utf-8")
    session = parse_session_info_text(text)

    resolver = AudioResolver(audio_dir, rpp_dir=out_rpp.parent)
    write_rpp(session, out_rpp, template_path=template, resolve_audio=resolver.resolve)

    typer.echo(f"Wrote {out_rpp} ({len(session.tracks)} tracks, {len(session.markers)} markers)")
    if resolver.unresolved:
        typer.secho(f"{len(resolver.unresolved)} source file(s) could not be resolved:", fg=typer.colors.YELLOW)
        for name in resolver.unresolved:
            typer.echo(f"  - {name}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
