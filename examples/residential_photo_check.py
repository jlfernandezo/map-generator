"""Compare two disjoint sets of mapped street photographs without storing images in the model."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

from mapgen import layers, photos
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import parse_osm
from mapgen.residential_context import whole
from residential_benchmark import AREAS
from residential_sites import extract


def compare(folder, name):
    bbox = AREAS[name]
    w, s, e, n = map(float, bbox.split(","))
    proj = Projection((s + n) / 2, (w + e) / 2)
    raw = json.loads(extract(folder / name, bbox))
    buildings = layers.filter_building_parts(parse_osm(raw, proj))
    polys = [f.geom for f in buildings]
    heights = [layers.building_heights(f.tags, f.osm_id, f.geom.area)[0] for f in buildings]
    fetcher = Fetcher(timeout=15)
    views = photos.thin(photos.search_panoramax(fetcher, proj, s, w, n, e), limit=60)
    results = []
    for group in (views[::2], views[1::2]):
        with patch.object(photos, "search_panoramax", return_value=group):
            found, used, notes = photos.colours_from_photos(fetcher, proj, (s, w, n, e), polys, heights)
        results.append({i: row for i, row in found.items() if whole(buildings[i]) and heights[i] >= 9})
    a, b = results
    pairs = [(a[i], b[i]) for i in a.keys() & b.keys()]
    colour = [
        np.abs(left["colour"] ** (1 / 2.2) - right["colour"] ** (1 / 2.2)).mean() * 255
        for left, right in pairs
        if left.get("colour") is not None and right.get("colour") is not None
    ]
    print(
        name,
        dict(
            views=len(views),
            groups=[len(a), len(b)],
            paired=len(pairs),
            colours=len(colour),
            median_rgb_mae=round(float(np.median(colour)), 1) if colour else None,
        ),
        flush=True,
    )


if __name__ == "__main__":
    for city in sys.argv[2:]:
        compare(Path(sys.argv[1]), city)
