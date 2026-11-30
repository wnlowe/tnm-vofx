# tnm-vofx

VO/FX Reaper tooling: a Pro Tools -> Reaper session converter, and a region-naming
tool triggered from inside Reaper.

## Setup

No separate Python install needed -- `uv` manages its own Python toolchain.

**Windows** (PowerShell):
```
.\scripts\bootstrap.ps1
```

**macOS/Linux**:
```
./scripts/bootstrap.sh
```

Either installs `uv` if it isn't already on your PATH, then installs the pinned
Python version and every project dependency via `uv sync`. If you already have
`uv`, you can skip straight to `uv sync`.

**Using a packaged build instead?** Each GitHub release has a macOS Apple
Silicon, a macOS Intel, and a Windows build. Quit Reaper, then choose **Set up
Reaper...** from the tray menu. The app ships its own Python runtime with reapy
for Reaper to load (extracted to `~/Library/Application Support/tnm-vofx/` on
macOS, `%APPDATA%\tnm-vofx\` on Windows), so nothing else needs installing.

From source, one-time per machine, configure Reaper (bridges reapy for the tray app,
and registers the Lua trigger script as a Reaper action -- no manual "Load
ReaScript..." needed):

```
uv run python scripts/setup_reaper.py
```

For a **portable** Reaper install, this needs exactly one Reaper process
running so it can auto-detect the install folder; pass `--resource-path`
instead to point at it directly (works with Reaper open or closed). Run
`uv run python scripts/setup_reaper.py --help` for details.

Restart Reaper afterward, then in Reaper: **Actions > Show action list...**,
search `tnm_trigger`, and bind each action to a toolbar button or shortcut:
`tnm_trigger_region_tool` (Name Regions) and `tnm_trigger_breathing_tool` (Breathing).

## Running

```
uv run tnm-vofx
```

Starts the persistent tray app (FastAPI server + reapy connection + the region
dialog). Leave it running; Reaper's Lua action wakes its dialog over HTTP.

Right-click the tray icon for **Configure Spreadsheet...** (column mapping,
per Reaper project) and **Pro Tools -> Reaper Converter...**.

## PT -> RPP conversion (headless)

```
uv run tnm-vofx-ptrpp SESSION_INFO.txt OUT.rpp --audio-dir ./audio [--template ./start.rpp]
```

`SESSION_INFO.txt` is Pro Tools' **File > Export > Session Info as Text** export
(include File List, Clips List, and Markers). Set **Time Format** to **Samples**
for exact clip edges; Timecode also works but rounds edges to the nearest frame.

`--audio-dir` (required) is the folder holding the session's audio files. Each
clip's start point inside its file comes from the timestamp Pro Tools writes
into recorded WAVs; a clip whose file isn't found is placed as an empty item
named `MISSING: <clip name>`.

The audio the session uses is copied into a `Media` folder next to the new .rpp,
and the project refers to it there (relative paths), so the folder is
self-contained like a project Reaper creates. Originals aren't changed. Files
already in `Media` with the same name and size are reused; a different file
with the same name is kept and the new one is copied as `<name>_2.wav`.

`--template` (optional) is a Reaper project to start from: its settings, tracks
and markers are kept, and the converted tracks and markers are added after them.

## Status / what's unverified

- `pt_parser.py` is tested against a trimmed, anonymized real Pro Tools export
  (`tests/fixtures/real_session_info_ANON_spaces.txt`) as well as a synthetic one.
- Converted projects haven't yet been opened in a real Reaper to confirm the
  written tracks, items and markers load as expected.
- `region_tool/*` (the live Reaper region-naming tool) has been verified against
  reapy 0.10.0's actual installed API (not just its docs) and the Lua-trigger ->
  FastAPI -> Qt-dialog plumbing has been smoke-tested end-to-end offscreen, but
  has not yet been exercised against a real running Reaper instance.
