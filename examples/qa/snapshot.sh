#!/usr/bin/env bash
# Capture one trusted checkout once. Supply the same reference plan for all other builds.
set -euo pipefail
qa="$(cd "$(dirname "$0")" && pwd)"
tree="$(realpath "$1")"
sha=$2
site=$3
out="$(realpath -m "$4")"
if [[ "$(git -C "$tree" rev-parse HEAD)" != "$sha" && "$(git -C "$tree" write-tree)" != "$sha" ]]; then
    echo "Checkout or staged tree does not match $sha" >&2
    exit 2
fi
git -C "$tree" diff --quiet
if [[ "$(git -C "$tree" rev-parse HEAD)" == "$sha" ]]; then git -C "$tree" diff --cached --quiet; fi
if [[ -n "$(git -C "$tree" ls-files --others --exclude-standard -- mapgen docs/godot/addons/mapgen)" ]]; then
    echo 'Untracked generator or addon files' >&2
    exit 2
fi
PYTHONPATH="$tree" python "$qa/city.py" "$site" "$out"
printf '%s\n' "$sha" > "$out/revision"
if [[ -n "${5:-}" ]]; then
    plan=$5
else
    plan="$out/route.json"
    python "$qa/replay.py" "$site" "$out/track.csv" > "$plan"
fi
python "$qa/run.py" render "$out/first" --plan "$plan" --glb "$out/map.glb" \
    --addon "$tree/docs/godot/addons/mapgen"
