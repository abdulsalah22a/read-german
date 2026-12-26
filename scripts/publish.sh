#!/usr/bin/env bash
# Build the site, generate any missing word audio and dictionary entries, and
# publish to GitHub Pages. Usage: ./scripts/publish.sh "Tag 4"
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/build.py
python3 scripts/dict.py
python3 scripts/audio.py
python3 scripts/deploy.py "${1:-Neue Texte}"
