#Requires -Version 5.1
# Turnkey setup for Windows: installs `uv` if missing, then lets uv install the
# pinned Python version and all project dependencies. No separate Python
# install is needed -- uv manages its own Python toolchain.

$ErrorActionPreference = "Stop"

function Test-CommandExists($name) {
    return [bool](Get-Command $name -ErrorAction SilentlyContinue)
}

if (-not (Test-CommandExists "uv")) {
    Write-Host "uv not found -- installing..."
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    # The installer updates PATH for new shells; refresh it for this session too.
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

if (-not (Test-CommandExists "uv")) {
    Write-Error "uv installation did not put 'uv' on PATH. Open a new terminal and re-run this script."
    exit 1
}

Write-Host "uv found: $(uv --version)"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    Write-Host "Installing Python (if needed) and project dependencies..."
    uv sync
}
finally {
    Pop-Location
}

Write-Host ""
Write-Host "Done. Next steps:"
Write-Host "  1. uv run python scripts\setup_reaper.py    (configures Reaper + registers the trigger action)"
Write-Host "  2. Restart Reaper"
Write-Host "  3. In Reaper: Actions > Show action list..., search 'tnm_trigger_region_tool', assign a shortcut"
Write-Host "  4. uv run tnm-vofx    (starts the background app)"
