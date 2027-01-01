#!/usr/bin/env bash
# At the patched checkout. Absolute paths. Requires a display for Forward+.
set -eu
inputs=$1
before=$2
after=$3
render() {
  "${GODOT:-godot}" --path docs/godot --resolution 640x360 --audio-driver Dummy \
    --rendering-method forward_plus --script "../../examples/$1.gd" -- "${@:2}"
}
for key in SGcsv AUcsv SG AU cl fr frcsv; do
  dir=$after/$key
  render check_trees "$dir"/*.glb >"$dir/godot.log"
  python examples/check_trees.py "$dir"
  python examples/check_surfaces.py "$inputs/mel.xml" "$dir"
  python examples/centreline.py "$dir"
  python examples/check_tree_access.py "$before/$key" "$dir"
done
render tree_access_views "$before" "$after"
