#!/bin/sh
# Fill the submission placeholders once the repository and the video exist.
#
#   sh scripts/set_repo_url.sh https://github.com/yourname/bootlens https://youtu.be/XXXXXXXX
#
# Rewrites <this repository>, <owner>/bootlens and the YouTube placeholder in
# README.md, DEVPOST_SUBMISSION.md and DEMO_SCRIPT_AND_SLIDES.md.
set -eu

if [ $# -lt 1 ]; then
  echo "usage: sh scripts/set_repo_url.sh REPO_URL [YOUTUBE_URL]" >&2
  exit 2
fi

repo=$1
video=${2:-https://youtu.be/<id>}
owner=$(printf '%s' "$repo" | sed -n 's#.*/\([^/]*\)/[^/]*$#\1#p')
name=$(printf '%s' "$repo" | sed -n 's#.*/##p')

if [ -z "$owner" ] || [ -z "$name" ]; then
  echo "not a repository URL: $repo" >&2
  exit 2
fi

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"

for file in README.md DEVPOST_SUBMISSION.md DEMO_SCRIPT_AND_SLIDES.md docs/TUTORIAL.md; do
  [ -f "$file" ] || continue
  sed -i.bak \
    -e "s|<this repository>|$repo|g" \
    -e "s|<owner>/$name|$owner/$name|g" \
    -e "s|<repository>|$repo|g" \
    -e "s|https://youtu.be/<id>|$video|g" \
    "$file"
  rm -f "$file.bak"
done

echo "repository: $repo"
echo "video:      $video"
echo "remaining placeholders:"
grep -rn "<owner>\|<this repository>\|<id>" README.md DEVPOST_SUBMISSION.md DEMO_SCRIPT_AND_SLIDES.md docs/TUTORIAL.md || echo "  none"
