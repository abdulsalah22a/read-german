#!/usr/bin/env bash
# Build the site, generate any missing word audio, and publish to GitHub Pages.
# Usage: ./scripts/publish.sh "Tag 4"
#
# Order matters: audio.py writes assets/audio/_timings.json, and build.py embeds
# each word's start/end offsets from it. New words on a new day only get offsets
# in the audio step, so audio must run before build.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1   # keine .pyc-Dateien im Repo
python3 scripts/audio.py
python3 scripts/build.py
python3 scripts/deploy.py "${1:-Neue Texte}"
