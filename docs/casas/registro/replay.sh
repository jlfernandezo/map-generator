#!/usr/bin/env bash
# Run from a disposable checkout of #41 at 6f8383d. Supply absolute paths.
set -euo pipefail
src=${1:?path to PR 28 checkout}
d=${2:?new working directory}
mkdir -p "$d"
test ! -e mapgen/casas_registro.py
cp "$src/mapgen/casas_registro.py" mapgen/
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
python examples/citymodel/replay.py "$d" delft zurich
python examples/citymodel/validate.py "$d" >"$d/control.json"
for layer in pand verblijfsobject; do
    url="https://api.pdok.nl/kadaster/bag/ogc/v2/collections/$layer/items?bbox=4.355,52.0095,4.36,52.0127&f=json&limit=1000"
    i=1
    file="$d/$layer.json"
    while [[ -n "$url" ]]; do
        [[ "$url" == https://api.pdok.nl/* ]]
        curl -fLsS "$url" -o "$file"
        url=$(python -c 'import json,sys;print(next((x["href"] for x in json.load(open(sys.argv[1]))["links"] if x["rel"]=="next"),""))' "$file")
        i=$((i+1))
        file="$d/$layer.$i.json"
    done
done
for layer in dsm dtm; do
    curl -fLsS "https://service.pdok.nl/rws/ahn/wcs/v1_0?service=WCS&version=1.0.0&request=GetCoverage&coverage=${layer}_05m&crs=EPSG:28992&bbox=84232,447396,84382,447546&width=300&height=300&format=GEOTIFF" -o "$d/$layer.tif"
done
for item in 'delft bag 52.0111 4.3575' 'zurich gwr 47.3735 8.5415'; do
    read -r name provider lat lon <<< "$item"
    python "$src/examples/casas_registro.py" "$d" "$name" "$provider"
    python -m mapgen generate "$lat" "$lon" -r 85 --cache-dir "$d/city-cache" --offline --no-photos --flat --no-ml-buildings --no-download-textures --ground tiled --quiet -o "$d/${name}selected.glb" --city-model "$d/$name-residential-source.json"
    python "$src/examples/casas_registro_control.py" "$d" "$name" >"$d/$name.csv"
done
