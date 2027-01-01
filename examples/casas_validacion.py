"""Preparar un ensayo ciego con una secuencia completa fuera de la caché del generador."""
import argparse
from collections import Counter
import json
from pathlib import Path


from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.imagery import Imagery, PROVIDERS
from mapgen.osm import QUERY
from mapgen.photos import PANORAMAX_URL, search_panoramax, thin
from mapgen.terrain import fetch_heightfield


def prepare(folder, lat, lon, radius):
    folder.mkdir(parents=True, exist_ok=True)
    proj = Projection(lat, lon)
    s, w = proj.to_geo(-radius, -radius)
    n, e = proj.to_geo(radius, radius)
    fetch = Fetcher(folder / "train")
    raw = Fetcher(folder / "raw")
    south, west = proj.to_geo(-radius-20, -radius-20)
    north, east = proj.to_geo(radius+20, radius+20)
    url = f"https://api.openstreetmap.org/api/0.6/map.json?bbox={west:.6f},{south:.6f},{east:.6f},{north:.6f}"
    elements = json.loads(raw.get(url))["elements"]
    nodes = {f["id"]: {k: f[k] for k in ("lat", "lon")} for f in elements if f["type"] == "node"}
    ways = []
    for f in elements:
        tags = {k: v for k, v in f.get("tags", {}).items() if not k.startswith(("addr:", "contact:", "name", "phone"))}
        if tags and f["type"] == "way":
            ways.append(dict(type="way", id=f["id"], tags=tags, geometry=[nodes[i] for i in f["nodes"]]))
        if f["type"] == "node" and ("entrance" in tags or tags.get("natural") == "tree"):
            ways.append(dict(type="node", id=f["id"], tags=tags, **nodes[f["id"]]))
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}",
                         lat=f"{(s+n)/2:.6f}", lon=f"{(w+e)/2:.6f}")
    (folder / "ways.json").write_text(json.dumps({"elements": ways}))
    fetch._write_cache("overpass:" + query, json.dumps({"elements": ways}).encode())
    step = radius * 2 / 35
    fetch_heightfield(fetch, proj, -radius, -radius, 36, 36, step, step)
    imagery = Imagery(fetch, proj, **PROVIDERS["esri"])
    margin = radius + 25
    imagery.crop(-margin, -margin, margin, margin, imagery.pick_zoom(.7))
    url = PANORAMAX_URL.format(w=w, s=s, e=e, n=n, limit=1000)
    items = json.loads(raw.get(url))["features"]
    counts = Counter(i["collection"] for i in items)
    if len(counts) < 2:
        raise ValueError("Se requieren dos secuencias como mínimo")
    held = counts.most_common(1)[0][0]
    print("Reserva", held, counts[held])
    for cache, test in [(fetch, False), (Fetcher(folder / "test"), True)]:
        subset = [i for i in items if (i["collection"] == held) == test]
        cache._write_cache(url, json.dumps({"features": subset}).encode())
        views = thin(search_panoramax(cache, proj, s, w, n, e), cell=4 if test else 12)
        assets = {i["id"]: i["assets"] for i in subset}
        links = [assets[p.id]["sd"]["href"] for p in views if "sd" in assets[p.id]]
        if not test:
            links.extend(p.image_url for p in views)
        print(len(links), sum(bool(x) for x in cache.get_many(links, skip_errors=True)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("lat", type=float)
    parser.add_argument("lon", type=float)
    parser.add_argument("--radius", default=70, type=int)
    prepare(**vars(parser.parse_args()))
