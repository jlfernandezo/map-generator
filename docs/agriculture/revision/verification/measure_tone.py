"""Median sRGB on the same inset OSM masks, 100 m radius, north up."""

import json
from pathlib import Path

import numpy as np
import shapely as sh
from PIL import Image

from mapgen.agriculture import greenhouse
from mapgen.geo import Projection
from mapgen.osm import parse_osm


def measure(src):
    proj = Projection(*map(float, Path(src + ".pos").read_text().split()))
    data = next(p.read_bytes() for p in Path(src + "-cache").glob("*/*") if p.read_bytes().startswith(b"{"))
    masks = {}
    for f in parse_osm(json.loads(data), proj):
        if not greenhouse(f):
            continue
        inner = sh.box(-100, -100, 100, 100).intersection(f.geom).buffer(-6)
        if inner.area > 50:
            masks[f.osm_id] = inner
    results = {}
    for name, file in [("photo", ".jpg"), ("before", "revair.png"), ("after", "finalair.png")]:
        image = np.asarray(Image.open(src + file).convert("RGB"))
        h, w = image.shape[:2]
        y, x = np.mgrid[:h, :w]
        # Misma escala en ambos renders. El margen absorbe el paralaje de la cubierta.
        scale = 200 / h if name == "photo" else 2 * 173.5 * np.tan(np.pi / 6) / h
        for ref, mask in masks.items():
            valid = sh.contains_xy(mask, (x + 0.5 - w / 2) * scale, (h / 2 - y - 0.5) * scale)
            values = image[valid]
            results.setdefault(ref, {})[name] = np.median(values, axis=0).round().astype(int).tolist()
    return results


print(json.dumps({s: measure(s) for s in ["gl", "gx"]}, indent=2))
