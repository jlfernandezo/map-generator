"""Build occupied streets from OSM API XML, with cached Terrarium elevation."""
import sys
import xml.etree.ElementTree as ET

from shapely.geometry import Point
from pathlib import Path
from unittest.mock import patch

from corridor_review import CASES, extract
from mapgen import scene, terrain, streets
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import Feature, STREET_ITEMS


def context(xml, country, projection):
    data = extract(xml, country)
    # API /map includes untagged member ways of multipolygon buildings.
    root = ET.parse(xml)
    # Complete only member geometry. Do not import unrelated streets or
    # remote points of interest returned by /relation/{id}/full.
    for extra in xml.parent.glob(xml.name + "-*.osm"):
        members = ET.parse(extra)
        for kind in ("node", "way"):
            root.getroot().extend(members.findall(kind))
    nodes = {n.get("id"): dict(lat=float(n.get("lat")), lon=float(n.get("lon"))) for n in root.findall("node")}
    ways = {w.get("id"): [nodes[nd.get("ref")] for nd in w.findall("nd")] for w in root.findall("way")}
    for rel in root.findall("relation"):
        tags = {t.get("k"): t.get("v") for t in rel.findall("tag")}
        if tags.get("type") != "multipolygon":
            continue
        members = [dict(type="way", role=m.get("role"), geometry=ways.get(m.get("ref")))
                   for m in rel.findall("member") if m.get("type") == "way"]
        if members and all(m["geometry"] for m in members):
            data["elements"].append(dict(type="relation", id=int(rel.get("id")), tags=tags, members=members))
    signs, items = [], []
    for row in data["elements"]:
        if row["type"] != "node":
            continue
        tags = row["tags"]
        position = Point(*projection.to_local(row["lat"], row["lon"]))
        if "traffic_sign" in tags:
            signs.append(Feature("traffic_sign", position, tags, row["id"]))
        if tags.get("amenity") in STREET_ITEMS:
            items.append((tags["amenity"], position, tags))
    return data, signs, items


def build(source, output, case, radius=125):
    name, lat, lon, country = case
    output.mkdir(parents=True, exist_ok=True)
    cache = source / "elevation"
    n = round(radius * 2 / 4)
    step = 2 * radius / n
    hf = terrain.fetch_heightfield(Fetcher(cache), Projection(lat, lon), -radius, -radius,
                                   n + 1, n + 1, step, step)
    assert not hf.missing_tiles
    data, signs, items = context(source / name, country, Projection(lat, lon))
    opts = scene.Options(lat, lon, radius=radius, output=str(output / (name + ".glb")),
                         cache_dir=str(cache), offline=True, photos=False, landmarks=False,
                         parked_cars=True, traffic=True, pedestrians=True, visual="high",
                         texture_size=256, download_textures=False)
    def measure(*args, **kwargs):
        st = streets.build_streets(*args, **kwargs)
        print(name, {k: m.triangle_count for k, m in st.meshes.items() if not m.empty})
        return st
    with (patch.object(scene, "fetch_osm", return_value=data),
          patch.object(scene.road_signage, "fetch_signs", return_value=signs),
          patch.object(scene, "fetch_street_items", return_value=items),
          patch.object(scene, "build_streets", measure)):
        meta = scene.generate(opts)
    print(name, {k: meta["stats"].get(k) for k in ("triangles", "buildings", "trees", "roads", "furniture")}, meta["terrain"]["max_y"])


if __name__ == "__main__":
    for item in CASES:
        if not sys.argv[3:] or item[0] in sys.argv[3:]:
            build(Path(sys.argv[1]), Path(sys.argv[2]), item)
