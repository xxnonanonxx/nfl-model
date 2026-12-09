#!/usr/bin/env bash
# Upload a dist/ build to the statguru-data release: new files first, manifest last, then prune files
# that neither the new nor the previous manifest names (the app may still be mid-download of those).
set -euo pipefail
TAG=statguru-data
cd "$(dirname "$0")/.."
prev=$(gh release download "$TAG" -p manifest.json -O - 2>/dev/null || echo '{"files":[]}')
have=$(gh release view "$TAG" --json assets -q '.assets[].name')
for f in dist/*.db.gz; do
  grep -qxF "$(basename "$f")" <<<"$have" || gh release upload "$TAG" "$f"
done
gh release upload "$TAG" dist/manifest.json --clobber
keep=$( (jq -r '.files[].name' dist/manifest.json; jq -r '.files[].name' <<<"$prev"; echo manifest.json) | sort -u)
for a in $have; do
  grep -qxF "$a" <<<"$keep" || gh release delete-asset "$TAG" "$a" -y
done
