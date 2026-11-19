#!/usr/bin/env bash
# Turnkey setup for macOS/Linux: installs `uv` if missing, then lets uv install
# the pinned Python version and all project dependencies. No separate Python
# install is needed -- uv manages its own Python toolchain.
set -euo pipefail

if ! command -v uv >/dev/null 2>&1; then
    echo "uv not found -- installing..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "uv installation did not put 'uv' on PATH. Open a new terminal and re-run this script." >&2
    exit 1
fi

echo "uv found: $(uv --version)"

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

echo "Installing Python (if needed) and project dependencies..."
uv sync

cat <<'EOF'

Done. Next steps:
  1. uv run python scripts/setup_reaper.py    (configures Reaper + registers the trigger action)
  2. Restart Reaper
  3. In Reaper: Actions > Show action list..., search 'tnm_trigger_region_tool', assign a shortcut
  4. uv run tnm-vofx    (starts the background app)
EOF
