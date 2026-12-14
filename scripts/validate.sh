#!/bin/sh
# End-to-end check of a BootLens checkout: tests, then every CLI surface.
# Usage: sh scripts/validate.sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
export PYTHONPATH="$root/src"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

echo "== unit tests"
python3 -m unittest discover -s tests -t . 2>&1 | tail -3

echo
echo "== a clean image exits 0"
python3 -m bootlens audit samples/rpi5-clean/rpi5.build --fail-on warning -f json -o "$tmp/clean.json"
python3 - "$tmp/clean.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
print("score", data["assessment"]["score"], "errors", data["assessment"]["errors"])
assert data["assessment"]["errors"] == 0
PY

echo
echo "== the broken image exits 1"
if python3 -m bootlens audit samples/field-bug/telemetry.build --fail-on error -f sarif -o "$tmp/bug.sarif"; then
  echo "expected a non-zero exit" >&2
  exit 1
else
  echo "exit 1 as expected"
fi

echo
echo "== reports render"
python3 -m bootlens audit samples/field-bug/telemetry.build -f html -o "$tmp/report.html" --fail-on none
python3 -m bootlens graph samples/field-bug/telemetry.build -f svg -o "$tmp/boot.svg"
python3 -m bootlens graph samples/field-bug/telemetry.build -f dot -o "$tmp/boot.dot"
grep -q '<svg' "$tmp/report.html"
grep -q 'digraph bootlens' "$tmp/boot.dot"
echo "html $(wc -c < "$tmp/report.html") bytes, svg $(wc -c < "$tmp/boot.svg") bytes"

echo
echo "== scan"
python3 -m bootlens scan samples || true

echo
echo "== fix improves the broken image"
cp samples/field-bug/telemetry.build "$tmp/bug.build"
python3 -m bootlens fix "$tmp/bug.build" --check && { echo "expected fixes to be available" >&2; exit 1; } || true
python3 -m bootlens fix "$tmp/bug.build" --write >/dev/null
before=$(python3 -m bootlens audit "$tmp/bug.build" -f json --fail-on none | python3 -c 'import json,sys;print(json.load(sys.stdin)["assessment"]["score"])')
python3 - <<PY
assert $before == 71, $before
print("score after automatic fixes:", $before)
PY

echo
echo "== all good"
