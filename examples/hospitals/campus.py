"""Replay public OSM map API extracts with terrain through the actual generate command."""

import json
import sys
from pathlib import Path

from mapgen import cli, extras, osm, terrain
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

CASES = {
    "santiago": ("CL", "-70.657,-33.423,-70.649,-33.417", 225),
    "london": ("GB", "-0.121,51.496,-0.115,51.501", 145),
    "berlin": ("DE", "13.373,52.523,13.382,52.529", 148),
}


def extract(data, country):
    nodes = {e["id"]: e for e in data["elements"] if e["type"] == "node"}
    ways = {e["id"]: e for e in data["elements"] if e["type"] == "way"}
    result = [{"type": "area", "tags": {"ISO3166-1": country}}]
    public = []

    def geometry(way):
        return [{k: nodes[n][k] for k in ("lat", "lon")} for n in way["nodes"]]

    for obj in data["elements"]:
        tags = obj.get("tags", {})
        if not tags or tags.get("indoor") or tags.get("location") == "underground":
            continue
        entry = {key: obj[key] for key in ("type", "id", "tags")}
        if obj["type"] == "node":
            entry.update(lat=obj["lat"], lon=obj["lon"])
            if tags.get("entrance") == "main" and tags.get("access") in (None, "yes", "public"):
                public.append(entry)
            if (
                not extras.detail_kind(tags)
                and not osm._classify(tags, True)
                and tags.get("amenity") not in osm.STREET_ITEMS
            ):
                continue
        elif obj["type"] == "way":
            if not extras.detail_kind(tags) and not osm._classify(tags, False):
                continue
            entry["geometry"] = geometry(obj)
        elif tags.get("type") == "multipolygon" and osm._classify(tags, False):
            members = [m for m in obj["members"] if m["type"] == "way"]
            if not all(m["ref"] in ways for m in members):
                continue
            entry["members"] = [dict(m, geometry=geometry(ways[m["ref"]])) for m in members]
        else:
            continue
        result.append(entry)
    return result, public


def run(root, city):
    country, bbox, radius = CASES[city]
    file = Path(__file__).with_name(city + ".osm.json")
    obj = json.loads(file.read_text())["elements"][0]
    points = [p for m in obj.get("members", [obj]) for p in m["geometry"]]
    lat, lon = [(max(v) + min(v)) / 2 for v in ([p[k] for p in points] for k in ("lat", "lon"))]
    proj = Projection(lat, lon)
    dest = root / city
    cache = root.parent / "source" / city
    cache.mkdir(exist_ok=True, parents=True)
    dest.mkdir(exist_ok=True, parents=True)
    fetch = Fetcher(cache)
    raw = cache / "map.json"
    if not raw.exists():
        raw.write_bytes(fetch.get("https://api.openstreetmap.org/api/0.6/map.json?bbox=" + bbox))
    elements, public = extract(json.loads(raw.read_bytes()), country)
    s, w = proj.to_geo(-radius, -radius)
    n, e = proj.to_geo(radius, radius)
    fmt = dict(
        s=f"{s:.6f}",
        w=f"{w:.6f}",
        n=f"{n:.6f}",
        e=f"{e:.6f}",
        lat=f"{(s+n)/2:.6f}",
        lon=f"{(w+e)/2:.6f}",
    )
    for template, rows in [
        (osm.QUERY, elements),
        (osm.STREET_ITEMS_QUERY, elements),
        (extras.DETAILS_QUERY, elements),
    ]:
        fetch._write_cache("overpass:" + template.format(**fmt), json.dumps({"elements": rows}).encode())
    engine = Path(osm.__file__).parent
    if (engine / "hospital_campus.py").exists():
        from mapgen import hospital_campus as hospitals

        fetch._write_cache(
            "overpass:" + hospitals.MAIN_QUERY.format(**fmt), json.dumps({"elements": public}).encode()
        )
    cells = round(2 * radius / 4)
    terrain.fetch_heightfield(
        fetch, proj, -radius, -radius, cells + 1, cells + 1, 2 * radius / cells, 2 * radius / cells
    )
    args = [
        "generate",
        str(lat),
        str(lon),
        "-r",
        str(radius),
        "-o",
        str(dest / "model.glb"),
        "--cache-dir",
        str(cache),
        "--offline",
        "--no-photos",
        "--no-landmarks",
        "--no-ml-buildings",
        "--no-download-textures",
        "--parked-cars",
        "--pedestrians",
        "--ground",
        "tiled",
        "--quiet",
    ]
    rules = dest / "survey.rules.json"
    folder = file.parent / "campus"
    rows = json.loads((folder / "survey.json").read_text())
    rows = [row for row in rows if row["object"] == f"{obj['type']}/{obj['id']}"]
    if (engine / "hospital_survey.py").exists():
        from PIL import Image
        from mapgen.hospital_survey import compile_rules

        images = {p.name: Image.open(p) for p in folder.glob("*.jpg") if not p.name.endswith("-pair.jpg")}
        compiled = compile_rules(rows, images)
    else:
        # Earlier revisions read only tag overrides. Keep these identical for the comparison.
        compiled = {
            "tags": {
                row["object"]: {
                    "mapgen:hospital_ref": "survey-" + row["object"].replace("/", "-"),
                    **row.get("tags", {}),
                }
                for row in rows
            }
        }
    rules.write_text(json.dumps(compiled))
    args.extend(["--rules", str(rules)])
    print("Engine", engine, "rules", rules, flush=True)
    if cli.main(args):
        raise SystemExit(1)


if __name__ == "__main__":
    for name in sys.argv[2:] or CASES:
        run(Path(sys.argv[1]).resolve(), name)
