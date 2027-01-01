#!/usr/bin/env bash
# Prueba la entrada habitual sin --rules, imágenes locales ni IDs de edificios.
set -eu
out=$1
cache=$2
shift 2
mkdir -p "$out"
site() {
    local name=$1 lat=$2 lon=$3 radius=$4
    shift 4
    python -m mapgen generate "$lat" "$lon" -r "$radius" --cache-dir "$cache/$name" \
        --max-photos 100 --no-ml-buildings --no-download-textures --texture-size 512 \
        --no-clouds --no-haze --parked-cars --pedestrians --no-power-lines --no-graph \
        --no-places --terrain-step 5 -o "$out/$name.glb" "$@"
}
site lille 50.63758 3.07283 155 "$@"
site paris 48.83064 2.35504 155 "$@"
site bordeaux 44.8389 -0.5859 150 "$@"
