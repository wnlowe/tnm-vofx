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

**Using the packaged macOS app instead?** Quit Reaper, then choose **Set up
Reaper...** from the tray menu. The app ships its own Python runtime with reapy
for Reaper to load (extracted to `~/Library/Application Support/tnm-vofx/`), so
nothing else needs installing.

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
search `tnm_trigger_region_tool`, and bind it to a toolbar button or shortcut.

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
uv run tnm-vofx-ptrpp SESSION_INFO.txt OUT.rpp --audio-dir ./audio --template ./template.rpp
```

`SESSION_INFO.txt` is Pro Tools' **File > Export > Session Info as Text** export
(include File List, Clips List, and Markers).

`--template` should be a `.rpp` file **you saved from your own Reaper build**,
containing at least one track with one audio item and one marker. The converter
clones that real structure per PT clip/marker rather than hand-authoring Reaper's
chunk format. Without `--template`, a bundled fallback is used -- it has **not**
been verified against a real Reaper save and should only be used to sanity-check
the pipeline, not for production conversions.

## Status / what's unverified

- `pt_parser.py` is built from documented/community-known structure of the PT
  text export and tested only against a hand-authored synthetic fixture
  (`tests/fixtures/sample_session_info_SYNTHETIC.txt`) -- **not yet validated
  against a real Pro Tools export.** Expect to adjust column-name aliases
  and/or the section-detection logic once a real sample is available.
- `DEFAULT_TEMPLATE` in `rpp_writer.py` is a best-effort fallback, not verified
  against a real Reaper save. Always pass `--template` with your own `.rpp` for
  anything beyond a smoke test.
- `region_tool/*` (the live Reaper region-naming tool) has been verified against
  reapy 0.10.0's actual installed API (not just its docs) and the Lua-trigger ->
  FastAPI -> Qt-dialog plumbing has been smoke-tested end-to-end offscreen, but
  has not yet been exercised against a real running Reaper instance.
