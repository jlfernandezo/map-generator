#!/usr/bin/env bash
# Desde la raíz de la revisión a evaluar. La caché se puede compartir entre revisiones.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$1
cache=$2
shift 2
mkdir -p "$out"
generate_site() {
    local name=$1 lat=$2 lon=$3 radius=$4
    shift 4
    python -m mapgen generate "$lat" "$lon" -r "$radius" --cache-dir "$cache/$name" \
        --no-photos --no-ml-buildings --no-download-textures --texture-size 512 \
        --no-clouds --no-haze --parked-cars --pedestrians --no-power-lines --no-rails \
        --no-graph --no-places --terrain-step 5 --rules "${RULES:-$here/rules.json}" \
        -o "$out/$name.glb" "$@"
}
generate_site marina -33.00885 -71.5467 175 "$@"
generate_site america 44.85615 -93.242 205 "$@"
generate_site alexa 52.5207 13.4152 185 "$@"
