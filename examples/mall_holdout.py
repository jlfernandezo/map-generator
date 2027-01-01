"""Contrastar franjas con una panorámica excluida por la selección original, sin exportar píxeles."""
import io
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
from shapely import STRtree

from mapgen import photos
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import fetch_osm, parse_osm


def evaluate(model, cache, key):
    meta = json.loads(Path(model).read_text())
    proj = Projection(meta["origin"]["lat"], meta["origin"]["lon"])
    r = meta["size_m"] / 2
    bounds = (*proj.to_geo(-r, -r), *proj.to_geo(r, r))
    fetcher = Fetcher(Path(cache))
    catalog = photos.search_panoramax(fetcher, proj, *bounds)
    selected = {ph.id for ph in photos.thin(catalog, limit=100)}
    if key in selected or key in {row["id"] for row in meta["photos"]}:
        raise ValueError("La imagen forma parte de la generación")
    cam = next(ph for ph in catalog if ph.id == key)
    img = np.asarray(Image.open(io.BytesIO(fetcher.get(cam.image_url))).convert("RGB"))
    shells = [f for f in parse_osm(fetch_osm(fetcher, *bounds), proj) if f.kind == "building"]
    polys = [f.geom for f in shells]
    samples = {}
    bands = meta["stats"]["mall_observations"]

    def visit(index, camera, hit, z, rgb):
        for n, row in enumerate(bands):
            if shells[index].osm_id != row["osm_id"]:
                continue
            delta = np.array(hit) - row["xy"]
            out = np.array(row["normal"])
            if abs(delta @ out) > .15 or np.linalg.norm(delta) > row["width"] / 2:
                continue
            pixels = rgb[(z >= row["bottom"]) & (z < row["top"])]
            keep = pixels[photos._useful(pixels)]
            if len(keep) >= 6:
                samples.setdefault(n, []).append(np.median(keep, axis=0))

    # Altura máxima de muestreo, limitada después al intervalo visto en la generación.
    photos.sample_photo(cam, img, polys, [21.] * len(polys), STRtree(polys), {}, visit)
    differences = [abs(np.median(values, axis=0) - bands[n]["rgb"]).mean() for n, values in samples.items()]
    print(key, len(samples), "franjas", "MAE RGB", round(float(np.mean(differences)), 1) if differences else None)


if __name__ == "__main__":
    for photo_id in sys.argv[3:]:
        evaluate(sys.argv[1], sys.argv[2], photo_id)
