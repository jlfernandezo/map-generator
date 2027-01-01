#!/usr/bin/env bash
# Prueba la entrada habitual sin --rules, imágenes locales ni IDs de edificios.
set -eu
out=$1
cache=$2
shift 2
mkdir -p "$out"
site() {
    local name=$1 lat=$2 lon=$3
    shift 3
    python -m mapgen generate "$lat" "$lon" -r 155 --cache-dir "$cache/$name" \
        --max-photos 100 --no-ml-buildings --no-download-textures --texture-size 512 \
        --no-clouds --no-haze --parked-cars --pedestrians --no-power-lines --no-graph \
        --no-places --terrain-step 5 -o "$out/$name.glb" "$@"
}
site lille 50.63758 3.07283 "$@"
site paris 48.83064 2.35504 "$@"
