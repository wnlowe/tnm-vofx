#!/bin/bash
# Build the tnm-vofx macOS app on this Mac, starting from a bare machine.
#
#   bash scripts/build_macos.sh            (from a copy of the repo)
#   bash build_macos.sh                    (anywhere else: clones the repo into ~/tnm-vofx)
#
# Installs what's missing:
#   - Xcode Command Line Tools (git, clang). macOS shows a dialog: click Install
#     and this script waits for it to finish.
#   - uv, which installs the pinned Python and all dependencies (no Homebrew needed).
# Then does what the CI build does (.github/workflows/build.yml) and leaves
#   dist/tnm-vofx.app  and  dist/tnm-vofx-macos-<arch>.zip
#
# Works on Apple Silicon and Intel Macs; builds for the Mac it runs on. The app
# runs on macOS 13 and later, whatever macOS this Mac has.
# Uses macOS's own bash 3.2, so no newer bash features.
set -euo pipefail

REPO_URL="https://github.com/wnlowe/tnm-vofx.git"
CLONE_DIR="$HOME/tnm-vofx"

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
fail() { printf '\n\033[31mError: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || fail "This script is for macOS."
case "$(uname -m)" in
  arm64) TARGET=macos-arm64; UV_TARGET=aarch64-apple-darwin ;;
  x86_64) TARGET=macos-x86_64; UV_TARGET=x86_64-apple-darwin ;;
  *) fail "Unsupported Mac architecture: $(uname -m)" ;;
esac
# Running under Rosetta would build an Intel app on an Apple Silicon Mac.
if [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = "1" ]; then
  fail "This Terminal is running under Rosetta. Open a native Terminal and run the script again."
fi

# --- Xcode Command Line Tools: git and clang --------------------------------
step "Xcode Command Line Tools"
if xcode-select -p >/dev/null 2>&1 && /usr/bin/xcrun --find clang >/dev/null 2>&1; then
  echo "Already installed at $(xcode-select -p)"
else
  echo "Not installed. A macOS dialog will appear: click Install (it takes a few minutes)."
  xcode-select --install >/dev/null 2>&1 || true
  until xcode-select -p >/dev/null 2>&1 && /usr/bin/xcrun --find clang >/dev/null 2>&1; do
    sleep 10
  done
  echo "Installed."
fi

# --- The repo ---------------------------------------------------------------
step "Source code"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$SCRIPT_DIR/../pyproject.toml" ] && grep -q '^name = "tnm-vofx"' "$SCRIPT_DIR/../pyproject.toml"; then
  REPO="$(cd "$SCRIPT_DIR/.." && pwd)"
  echo "Using this copy: $REPO"
elif [ -d "$CLONE_DIR/.git" ]; then
  REPO="$CLONE_DIR"
  echo "Updating $REPO"
  git -C "$REPO" pull --ff-only
else
  echo "Cloning into $CLONE_DIR. The repo is private: when asked, sign in with your GitHub"
  echo "username and a personal access token (Settings > Developer settings > Tokens) as the password."
  git clone "$REPO_URL" "$CLONE_DIR"
  REPO="$CLONE_DIR"
fi
cd "$REPO"

# --- uv, Python and dependencies --------------------------------------------
step "uv"
export PATH="$HOME/.local/bin:$PATH"
if command -v uv >/dev/null 2>&1; then
  echo "Already installed: $(uv --version)"
else
  curl -LsSf https://astral.sh/uv/install.sh | sh
  command -v uv >/dev/null 2>&1 || fail "uv didn't install. See the messages above."
fi

# Never use a python.org/Homebrew/system Python: the Reaper runtime is a copy of
# this Python, and only uv-managed (python-build-standalone) builds still work
# after being copied somewhere else.
export UV_PYTHON_PREFERENCE=only-managed

# Oldest macOS the app runs on (same as CI). Left alone, uv picks packages built
# for THIS Mac's macOS (e.g. numpy's macOS 14 build), and the app would then
# quit on launch on older Macs. --reinstall: an earlier run may have installed those.
export MACOSX_DEPLOYMENT_TARGET=13.0

step "Python and dependencies (for macOS $MACOSX_DEPLOYMENT_TARGET and later)"
uv sync --group build --python-platform "$UV_TARGET" --reinstall
# From here on, use exactly what's installed; don't let `uv run` re-resolve for this Mac.
export UV_NO_SYNC=1

# --- Python runtime for Reaper (same as CI) ---------------------------------
# Reaper can't load the Python inside the app bundle, so the app ships a
# standalone copy of the same Python with reapy installed, which Set up Reaper
# extracts and points Reaper at.
step "Python runtime for Reaper"
BASE=$(uv run python -c "import sys; print(sys.base_prefix)")
echo "Copying Python from $BASE"
rm -rf build/reaper-python build/reaper-python.tar.gz
mkdir -p build
cp -R "$BASE" build/reaper-python
rm -f build/reaper-python/lib/python3*/EXTERNALLY-MANAGED
rm -rf build/reaper-python/lib/python3*/test

uv pip freeze | grep -iE '^(python-reapy|psutil|typing-extensions)==' > build/reaper-python-reqs.txt
grep -qi '^python-reapy==' build/reaper-python-reqs.txt || fail "python-reapy is missing from the environment."
RT_PY=build/reaper-python/bin/python3
SITE=$("$RT_PY" -c "import sysconfig; print(sysconfig.get_path('purelib'))")
case "$SITE" in "$PWD"/build/reaper-python/*) ;; *) fail "The copied Python reports site-packages outside the copy: $SITE";; esac
uv pip install --python "$RT_PY" --target "$SITE" --python-platform "$UV_TARGET" -r build/reaper-python-reqs.txt
"$RT_PY" -I -c "import importlib.util as u; print('reapy at', u.find_spec('reapy').origin)"

# Bridge local-only and on a free port (see reaper_setup.patch_bundled_reapy).
uv run python -c "from pathlib import Path; from tnm_vofx.reaper_setup import patch_bundled_reapy; patch_bundled_reapy(Path('build/reaper-python'))"
COPYFILE_DISABLE=1 tar -czf build/reaper-python.tar.gz -C build reaper-python
ls -lh build/reaper-python.tar.gz

step "Checking Reaper can load the runtime"
CHECK_DIR=$(mktemp -d)
tar -xzf build/reaper-python.tar.gz -C "$CHECK_DIR"
LIB=$(find "$CHECK_DIR/reaper-python/lib" -maxdepth 1 -name 'libpython3*.dylib' | head -1)
[ -n "$LIB" ] || fail "No libpython in the runtime."
clang -o "$CHECK_DIR/embed_check" .github/scripts/embed_check.c
EXPECTED_PREFIX="$CHECK_DIR/reaper-python" EXPECTED_MACHINE="$(uname -m)" "$CHECK_DIR/embed_check" "$LIB" "
import os, sys, platform, importlib.util
norm = lambda p: os.path.normcase(os.path.realpath(p))
assert norm(sys.prefix) == norm(os.environ['EXPECTED_PREFIX']), 'embedded Python resolved the wrong prefix: ' + sys.prefix
assert platform.machine() == os.environ['EXPECTED_MACHINE'], 'runtime is the wrong architecture: ' + platform.machine()
assert importlib.util.find_spec('reapy'), 'reapy not importable'
print('Runtime OK:', sys.version.split()[0], platform.machine())
"
rm -rf "$CHECK_DIR"

# --- The app ----------------------------------------------------------------
step "Building tnm-vofx.app"
uv run pyinstaller \
  --name tnm-vofx \
  --windowed \
  --noconfirm \
  --clean \
  --paths src \
  --add-data "src/tnm_vofx/theming/assets:tnm_vofx/theming/assets" \
  --add-data "reaper_scripts:reaper_scripts" \
  --add-data "build/reaper-python.tar.gz:reaper_python" \
  src/tnm_vofx/app_tray.py

step "Checking every part runs on macOS $MACOSX_DEPLOYMENT_TARGET"
uv run python .github/scripts/check_macos_minimum.py dist/tnm-vofx.app "$MACOSX_DEPLOYMENT_TARGET"   || fail "Part of the app needs a newer macOS than $MACOSX_DEPLOYMENT_TARGET (listed above)."

step "Checking the app starts"
if curl -sf -m 2 http://127.0.0.1:8765/health >/dev/null 2>&1; then
  echo "Skipped: another tnm-vofx is already running on this Mac (port 8765). Quit it to run this check."
else
  "dist/tnm-vofx.app/Contents/MacOS/tnm-vofx" &
  APP_PID=$!
  ok=0
  for _ in $(seq 30); do
    if curl -sf -m 1 http://127.0.0.1:8765/health >/dev/null 2>&1; then ok=1; break; fi
    sleep 1
  done
  kill "$APP_PID" 2>/dev/null || true
  [ "$ok" = 1 ] || fail "The app didn't start. Its log: ~/Library/Application Support/tnm-vofx/logs/"
  echo "The app starts and answers."
fi

step "Zipping"
ZIP="tnm-vofx-$TARGET.zip"
(cd dist && rm -f "$ZIP" && ditto -c -k --sequesterRsrc --keepParent tnm-vofx.app "$ZIP")

printf '\n\033[32mDone.\033[0m\n'
echo "  App: $REPO/dist/tnm-vofx.app"
echo "  Zip: $REPO/dist/$ZIP"
echo "Move tnm-vofx.app to Applications, open it, then (with Reaper closed) choose"
echo "Set up Reaper... from its menu-bar icon."
