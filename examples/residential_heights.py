"""Compare external polygon heights to the height subset of residential_benchmark."""

import json
from pathlib import Path
import sys
import numpy as np
import requests
from residential_benchmark import (
    AREAS,
    extract,
    dimensions,
    whole,
    parse_osm,
    Projection,
    Neighbours,
    layers,
)
from mapgen.residential_survey import match_heights, buildings


def compare(folder, sources):
    sources.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    errors = []
    for city, bbox in AREAS.items():
        w, s, e, n = map(float, bbox.split(","))
        proj = Projection((s + n) / 2, (w + e) / 2)
        raw = json.loads(extract(folder / city, bbox))
        targets, _ = buildings(raw, proj)
        path = sources / (city + ".geojson")
        matched = {}
        if city in ("nyc", "paris") and not path.exists():
            if city == "nyc":
                response = requests.get(
                    "https://data.cityofnewyork.us/resource/5zhs-2jue.geojson",
                    params={
                        "$where": "within_box(the_geom,40.780,-73.975,40.769,-73.960)",
                        "$limit": 5000,
                    },
                    timeout=60,
                )
            else:
                response = requests.get(
                    "https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=BDTOPO_V3:batiment&OUTPUTFORMAT=application/json&SRSNAME=CRS:84&BBOX="
                    + bbox
                    + ",CRS:84&COUNT=10000",
                    timeout=60,
                )
            response.raise_for_status()
            path.write_bytes(response.content)
        if city in ("nyc", "paris"):
            field, unit = {"nyc": ("height_roof", 0.3048), "paris": ("hauteur", 1.0)}[
                city
            ]
            matched = match_heights(
                targets, json.loads(path.read_bytes()), proj, field, unit
            )
        known = {targets[k].osm_id: m["height"] for k, m in matched.items()}
        fs = [
            f
            for f in parse_osm(raw, proj)
            if whole(f) and (dimensions(f.tags)[1] or 0) >= 3
        ]
        start = len(errors)
        for f in fs:
            h, levels = dimensions(f.tags)
            if not h:
                continue
            local = Neighbours([b for b in fs if b.osm_id != f.osm_id]).estimate(
                f.geom, levels
            )
            old = local["height"] if local else levels * layers.LEVEL_HEIGHT + 0.6
            new = known.get(f.osm_id)
            errors.append((abs(old - h), abs(new - h) if new else np.nan))
        print(
            city,
            len(known),
            len(errors) - start,
            sum(np.isfinite(b) for _, b in errors[start:]),
        )
    a = np.asarray(errors)
    valid = a[np.isfinite(a[:, 1])]
    print(
        len(a), len(valid), a[:, 0].mean(), valid.mean(axis=0), np.median(valid, axis=0)
    )


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
