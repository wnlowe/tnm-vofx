#!/usr/bin/env bash
# Add one platform's zip to this run's GitHub release, creating the release if
# this is the first build to finish. Each build job calls it as soon as its own
# build passes, so a slow runner (e.g. Apple Silicon queues) doesn't hold up the
# others; a failed build just leaves its zip out of the release.
#
# Usage: publish_release.sh <zip>   (needs GH_TOKEN, run from the repo root)
set -euo pipefail

ZIP=$1
# The build job's own Python (uv), which every runner has by this point.
VERSION=$(uv run python -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])")
# Tagged with the pyproject version plus the run number (e.g. v0.1.1-build.12) so tags never collide.
TAG="v${VERSION}-build.${GITHUB_RUN_NUMBER}"

NOTES="${RUNNER_TEMP:-/tmp}/release-notes.md"
cat > "$NOTES" <<EOF
tnm-vofx ${VERSION}, from commit ${GITHUB_SHA::7} on ${GITHUB_REF_NAME}.

Each download is added as soon as its build finishes, so one may appear a few minutes after the others.
If one never appears, that build failed: see the workflow run.

| Computer | Download |
| --- | --- |
| Mac with Apple Silicon (M1 or later) | \`tnm-vofx-macos-arm64.zip\` |
| Mac with an Intel processor | \`tnm-vofx-macos-x86_64.zip\` |
| Windows (64-bit) | \`tnm-vofx-windows-x64.zip\` |

**Mac:** needs macOS 13 (Ventura) or later. Unzip and move \`tnm-vofx.app\` to Applications. The app is unsigned:
right-click it and choose **Open** the first time.

**Windows install:** unzip the \`tnm-vofx\` folder somewhere permanent (e.g. your Documents)
and run \`tnm-vofx.exe\`. It's unsigned, so SmartScreen may warn: choose **More info > Run anyway**.

**First-time Reaper setup:** quit Reaper, then choose **Set up Reaper...** from the tnm-vofx
icon (menu bar on Mac, system tray on Windows).
EOF

if gh release view "$TAG" >/dev/null 2>&1; then
  echo "Release $TAG exists: adding $ZIP"
  gh release upload "$TAG" "$ZIP" --clobber
elif gh release create "$TAG" "$ZIP" \
    --target "$GITHUB_SHA" \
    --title "tnm-vofx ${VERSION} (build ${GITHUB_RUN_NUMBER})" \
    --notes-file "$NOTES" \
    --generate-notes; then
  echo "Created release $TAG with $ZIP"
else
  # Another build created it at the same moment: add to that one.
  echo "Creating $TAG failed (probably created by another build just now): adding $ZIP"
  sleep 5
  gh release upload "$TAG" "$ZIP" --clobber
fi
