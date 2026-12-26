#!/usr/bin/env bash
# Rebuild the site, generate any missing word audio, and publish to GitHub Pages.
# Usage: ./scripts/publish.sh "Tag 4"
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/build.py
python3 scripts/audio.py
git add -A
if git diff --cached --quiet; then
  echo "nothing to publish"
else
  git commit -m "${1:-Neue Texte}"
  git push origin main
  echo "published"
fi
