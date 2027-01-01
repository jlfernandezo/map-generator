"""No per-building inputs. CLI uses live Panoramax, a cached OSM crop and no rule file."""

import json
from pathlib import Path
import sys
from unittest.mock import patch
from mapgen import cli
from mapgen.geo import Projection
from mapgen.osm import parse_osm
from mapgen.residential_context import whole, dimensions
from shapely.geometry import Point
from mapgen.fetch import Fetcher
from residential_benchmark import AREAS
from residential_sites import extract


def unseen(folder, name):
    bbox = AREAS[name]
    west, south, east, north = map(float, bbox.split(","))
    proj = Projection((south + north) * 0.5, (east + west) * 0.5)
    fs = parse_osm(json.loads(extract(folder / name, bbox)), proj)
    buildings = [f for f in fs if whole(f) and (dimensions(f.tags)[1] or 0) >= 3]
    point = min(buildings, key=lambda f: f.geom.centroid.distance(Point(0, 0))).geom.centroid
    lat, lon = proj.to_geo(point.x, point.y)
    s, w = proj.to_geo(point.x - 165, point.y - 165)
    n, e = proj.to_geo(point.x + 165, point.y + 165)
    data = extract(folder / (name + ".xml"), f"{w:.7f},{s:.7f},{e:.7f},{n:.7f}")
    path = folder / (name + ".glb")
    args = [
        "generate",
        str(lat),
        str(lon),
        "-r",
        "155",
        "--no-landmarks",
        "--no-ml-buildings",
        "--no-download-textures",
        "--no-clouds",
        "--resolution",
        "1",
        "--max-photos",
        "32",
        "--texture-size",
        "512",
        "-o",
        str(path),
    ]
    get = Fetcher.get

    def public(self, url, **kw):
        if "panoramax" in url or "/terrarium/" in url:
            return get(self, url, **kw)
        return get(Fetcher(offline=True), url, **kw)

    def query(self, urls, form, **kw):
        return data if "is_in(" in form["data"] else b'{"elements":[]}'

    with patch.object(Fetcher, "get", public), patch.object(Fetcher, "post_form", query):
        if cli.main(args):
            raise RuntimeError(name)
    stats = json.loads(path.with_suffix(".json").read_bytes())["stats"]
    rows = stats.get("residential_evidence", [])
    print(
        name,
        len(rows),
        stats["photos"],
        sum(bool(row.get("street_views")) for row in rows),
        sum(row["height_source"] == "neighbours" for row in rows),
        flush=True,
    )


if __name__ == "__main__":
    for name in sys.argv[2:]:
        unseen(Path(sys.argv[1]), name)
