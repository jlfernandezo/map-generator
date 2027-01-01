"""Comparación reproducible con pequeños recortes de OSM. Ejecutar desde la raíz."""
import json
from pathlib import Path
import subprocess
import sys

import requests

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.imagery import Imagery, PROVIDERS
from mapgen.photos import search_panoramax, thin
from mapgen.casas_evidence import match_addresses
from mapgen.terrain import fetch_heightfield
from mapgen.osm import QUERY

# Nombre, centro de descarga, centro de la vista (latitud, longitud).
CASES = [
    ("nunoa", -33.45, -70.59, -33.448561, -70.588462),
    ("anfield", 53.427, -2.957, 53.426, -2.955292),
    ("sydney", -33.888, 151.215, -33.88705, 151.21325),
]
RADIUS = 55


def prepare(folder, name, y, x, lat, lon):
    # © OpenStreetMap contributors, ODbL. No se conservan usuarios ni direcciones.
    path = folder / (name + ".json")
    if not path.exists():
        bbox = f"{x-.003:.5f},{y-.002:.5f},{x+.003:.5f},{y+.002:.5f}"
        response = requests.get("https://api.openstreetmap.org/api/0.6/map.json",
                                params={"bbox": bbox}, timeout=60, headers={"User-Agent": "mapgen/casas-example"})
        response.raise_for_status()
        elements = response.json()["elements"]
        nodes = {f["id"]: {k: f[k] for k in ("lat", "lon")} for f in elements if f["type"] == "node"}
        ways = []
        refs = json.loads(Path(__file__).with_name("casas_fuentes.json").read_text())
        links = []
        for f in elements:
            tags = {k: v for k, v in f.get("tags", {}).items()
                    if k.startswith(("building", "roof:", "barrier", "highway", "service", "footway", "height", "lanes", "sidewalk", "parking", "oneway", "landuse", "garden", "leisure", "place", "surface", "width", "natural", "cycleway", "amenity", "shop"))}
            if f["type"] == "way" and any(k in tags for k in ("building", "highway", "barrier", "landuse", "leisure", "place", "natural")):
                way = dict(type="way", id=f["id"], tags=tags, geometry=[nodes[i] for i in f["nodes"]])
                ways.append(way)
                links.append({**way, "tags": f["tags"]})
            if f["type"] == "node" and tags.get("natural") == "tree":
                ways.append(dict(type="node", id=f["id"], tags=tags, **nodes[f["id"]]))
        (folder / (name + "-rules.json")).write_text(json.dumps({"tags": match_addresses(links, refs)}))
        path.write_text(json.dumps({"elements": ways}))
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-RADIUS, -RADIUS)
    n, e = proj.to_geo(RADIUS, RADIUS)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                         lat=f"{(s+n)/2:.6f}", lon=f"{(w+e)/2:.6f}")
    # Caché exclusiva del ensayo para no contaminar consultas de mapas completos.
    cache = folder / "cache"
    Fetcher(cache)._write_cache("overpass:" + query, path.read_bytes())
    step = RADIUS * 2 / 28
    fetch_heightfield(Fetcher(cache), proj, -RADIUS, -RADIUS, 29, 29, step, step)
    if not (folder / (name + ".ready")).exists():
        fetch = Fetcher(cache)
        imagery = Imagery(fetch, proj, **PROVIDERS["esri"])
        imagery.pick_zoom(.3)
        imagery.crop(-80, -80, 80, 80, imagery.pick_zoom(.7))
        photos = thin(search_panoramax(fetch, proj, s, w, n, e))
        fetch.get_many([p.image_url for p in photos], skip_errors=True)
        (folder / (name + ".ready")).touch()
    return cache


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for case in CASES:
        name, _, _, lat, lon = case
        cache = prepare(root, *case)
        subprocess.run([sys.executable, "-m", "mapgen", "generate", str(lat), str(lon), "-r", str(RADIUS),
                        "--offline", "--cache-dir", str(cache), "--parked-cars", "--no-download-textures",
                        "--no-ml-buildings", "--no-landmarks", "--pedestrians",
                        "--rules", str(root / (name + "-rules.json")), "--texture-size", "256", "-o", str(root / sys.argv[2] / (name + ".glb"))], check=True)
