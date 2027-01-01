#!/usr/bin/env bash
# Run in the checkout under test, with a display available for Forward+.
set -euo pipefail
root=$(git rev-parse --show-toplevel)
review=$root/examples/terrain_review
base=8b62802285bc1a4457cd28a30e82587586cc3946
source_dir=$(realpath "${1:?OSM XML directory}")
mkdir -p "${2:?New output directory}"
result=$(realpath "$2")
work=$(mktemp -d)
echo "Temporary source and cache: $work"
mkdir "$work/before" "$work/after" "$result/before" "$result/after"
git -C "$root" archive "$base" | tar -xC "$work/before"
git -C "$root" archive "$base" | tar -xC "$work/after"
git -C "$root" diff c0a1646435fb3512a4e8a44e204f35c8d63f5713 HEAD -- mapgen | (cd "$work/after" && git apply -)
cd "$work"
PYTHONPATH="$work/before:$root/examples" python "$review/prepare.py" "$source_dir" "$work/cache"

generate() {
    local build=$1 place=$2 level=$3 path
    path=$result/$build/$place$level
    shift 3
    PYTHONPATH="$work/$build" python -m mapgen generate "$@" --visual "$level" --ground catalog \
        --no-download-textures --no-photos --no-ml-buildings --no-landmarks --no-clouds --no-haze \
        --cache-dir "$work/cache" --offline -o "$path.glb" >"$path.log" 2>&1
    "${GODOT:-godot}" --path "$review" --rendering-method forward_plus --audio-driver Dummy \
        --script render.gd -- "$path.glb" "$place" >"$path.vk" 2>&1
}
for build in before after; do
    for level in low high ultra; do
        generate "$build" val "$level" -33.029 -71.628 -r 550
        generate "$build" lon "$level" 51.5035 -0.1245 -r 125
    done
done
python "$review/measure.py" "$result/before" "$result/after"
