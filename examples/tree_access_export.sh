#!/usr/bin/env bash
set -eu
# From a map-generator checkout with mapgen installed. First prepare shared inputs once
# as described in docs/tree-access-59.md. Always use the identical cached OSM and inventories.
inputs=$1
out=$2
mkdir -p "$out"
generate() {
  key=$1
  country=$2
  shift 2
  mapgen generate "$@" --tiles 400 --cache-dir "$inputs/$country" --offline --flat \
    --no-photos --no-ml-buildings --instancing --no-download-textures --texture-size 256 \
    ${TRAFFIC_FLAG:-} --no-clouds --no-haze -o "$out/$key" --quiet > "$out/$key.log"
}
generate cl cl -33.4375 -70.6505 -r 105
generate fr fr 48.8565 2.3505 -r 105
generate frcsv fr 48.8565 2.3505 -r 105 --tree-inventory "$inputs/trees.csv"
generate SG SG 1.29051 103.8538 -r 105
generate SGcsv SG 1.29051 103.8538 -r 105 --tree-inventory "$inputs/SG.csv"
generate AU AU -37.812 144.974 -r 165
generate AUcsv AU -37.812 144.974 -r 165 --tree-inventory "$inputs/AU.csv"
