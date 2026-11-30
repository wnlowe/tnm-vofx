"""One-time per-machine setup: configures Reaper for reapy AND registers the
tnm-vofx Lua trigger script as a Reaper action, so there's nothing left to do
manually in Reaper's Action List.

The packaged app does the same thing from its tray menu (Set up Reaper...);
this script is for running from a source checkout.

For a standard (non-portable) Reaper install, the resource folder is found
automatically.

For a PORTABLE Reaper install, there's no fixed install location to look in,
so detection instead requires a currently running Reaper process:
    - Exactly one Reaper process must be running when this script is run
      (zero or multiple instances -> can't tell which one you mean).
    - If that's inconvenient, pass --resource-path pointing directly at that
      install's folder (the folder containing reaper.exe / reaper.app / reaper
      on a portable install is also its resource folder) to skip detection.

Restart Reaper after this completes. Then in Reaper: Actions > Show action
list..., search "tnm_trigger", and assign a toolbar button or keyboard
shortcut to each action (tnm_trigger_region_tool, tnm_trigger_breathing_tool).
"""

import typer
from reapy.config.resource_path import get_resource_path

from tnm_vofx.reaper_setup import ReaperSetupError, configure_reaper

app = typer.Typer(add_completion=False)


@app.command()
def main(
    resource_path: str = typer.Option(
        None,
        "--resource-path",
        help="Reaper resource folder to configure directly, skipping auto-detection. "
        "Required for a portable install if you don't want to rely on process detection.",
    ),
):
    if resource_path:
        resolved_path = resource_path
    else:
        typer.echo(
            "Looking for Reaper... (if this is a portable install, make sure "
            "exactly one Reaper process is currently running)"
        )
        try:
            resolved_path = get_resource_path(detect_portable_install=True)
        except RuntimeError as exc:
            typer.secho(f"Auto-detection failed: {exc}", fg=typer.colors.RED)
            typer.echo(
                "If you're running a portable Reaper, either make sure exactly one "
                "instance is running and try again, or re-run this with "
                "--resource-path pointing at that install's folder."
            )
            raise typer.Exit(code=1) from exc
        if resolved_path is None:
            typer.secho("Couldn't find a Reaper resource folder.", fg=typer.colors.RED)
            raise typer.Exit(code=1)

    typer.echo(f"Configuring Reaper resource folder: {resolved_path}")
    try:
        result = configure_reaper(resolved_path)
    except (ReaperSetupError, FileNotFoundError) as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(code=1) from exc

    typer.echo(f"Reaper will load Python from: {result.python_library}")
    for label, action_id in result.trigger_action_ids.items():
        typer.secho(f"Registered {label} action ({action_id})", fg=typer.colors.GREEN)
    typer.echo(
        'In Reaper: Actions > Show action list..., search "tnm_trigger", '
        "and assign a toolbar button or keyboard shortcut to each action."
    )
    typer.secho(
        "Done. Start Reaper for these changes to take effect. (If Reaper was open "
        "while this ran, it may overwrite them when it quits -- re-run with it closed.)",
        fg=typer.colors.GREEN,
    )


if __name__ == "__main__":
    app()
