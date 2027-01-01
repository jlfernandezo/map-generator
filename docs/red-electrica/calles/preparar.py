"""Prepara una caché de demostración aislada con la API de mapa, sin depender de Overpass."""
import argparse
import json
from pathlib import Path

import requests

from comparar import CASES
from mapgen import footprints, osm, terrain
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.imagery import Imagery, PROVIDERS


def prepare(cache):
    # La respuesta simplificada no debe mezclarse con consultas completas de otro proyecto.
    cache.mkdir(parents=True, exist_ok=False)
    fetch = Fetcher(str(cache))
    source = PROVIDERS["esri"]
    for case, (lat, lon, country) in CASES.items():
        proj = Projection(lat, lon)
        s, w = proj.to_geo(-76, -76)
        n, e = proj.to_geo(76, 76)
        params = {a: f"{b:.6f}" for a, b in dict(s=s, w=w, n=n, e=e, lat=lat, lon=lon).items()}
        url = f"https://api.openstreetmap.org/api/0.6/map.json?bbox={w:.7f},{s:.7f},{e:.7f},{n:.7f}"
        raw = requests.get(url, timeout=30, headers={"User-Agent": "map-generator/PowerViews (github.com/jlfernandezo/map-generator)"})
        raw.raise_for_status()
        elements = raw.json()["elements"]
        nodes = {a["id"]: {b: a[b] for b in ("lat", "lon")} for a in elements if a["type"] == "node"}
        output = [{"type": "area", "id": 1, "tags": {"ISO3166-1": country}}]
        for a in elements:
            if a["type"] == "way":
                a["geometry"] = [nodes[j] for j in a["nodes"]]
            if a.get("tags") and a["type"] in ("node", "way"):
                output.append(a)
        for tmpl in [osm.QUERY, osm.POWER_QUERY, osm.STREET_ITEMS_QUERY]:
            fetch._write_cache("overpass:" + tmpl.format(**params), json.dumps({"elements": output}).encode())
        terrain.fetch_heightfield(fetch, proj, -76, -76, 39, 39, 4, 4)
        imagery = Imagery(fetch, proj, source["url"], source["max_zoom"])
        imagery.crop(-100, -100, 100, 100, imagery.pick_zoom(0.7), 222)
        _, warnings = footprints.fetch_buildings(fetch, (s, w, n, e))
        print(case, len(output), warnings, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Directorio nuevo y exclusivo para estos ejemplos")
    prepare(parser.parse_args().cache)
