#!/usr/bin/env bash
# Paths to trusted checkouts of the base, water PR and PBR PR, then a new output folder.
set -euo pipefail
qa="$(cd "$(dirname "$0")" && pwd)"
base="$(realpath "$1")"
water="$(realpath "$2")"
pbr="$(realpath "$3")"
mkdir -p "$(dirname "$4")"
mkdir "$4"
out="$(realpath "$4")"

build() {
    local site="$1" tree="$2" dir="$out/$(git -C "$2" rev-parse --short=7 HEAD)-$1"
    PYTHONPATH="$tree" python "$qa/city.py" "$site" "$dir" > "$dir.log"
    local plan="$out/$site.json"
    if [[ "$tree" == "$base" ]]; then
        python "$qa/replay.py" "$site" "$dir/track.csv" > "$plan"
    fi
    for pass in first repeat; do
        python "$qa/run.py" render "$dir/$pass" --glb "$dir/map.glb" \
            --plan "$plan" --addon "$tree/docs/godot/addons/mapgen"
    done
}

for site in val scl; do
    candidate="$water"
    if [[ "$site" == scl ]]; then candidate="$pbr"; fi
    build "$site" "$base"
    build "$site" "$candidate"
    python "$qa/audit.py" "$out/$(git -C "$base" rev-parse --short=7 HEAD)-$site" \
        "$out/$(git -C "$candidate" rev-parse --short=7 HEAD)-$site"
done
