"""Compile annotated, credited local reference photos into normal mapgen tag overrides.

No image pixels are copied to GLB. Ambiguous branches are skipped, including
multiple shops carrying the same brand near a camera.
"""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from shapely.geometry import Point, Polygon

from . import brands, supermarkets
from .geo import Projection


def match(osm, source):
    camera = source.get("camera")
    candidates = []
    for way in osm["elements"]:
        t = way.get("tags", {})
        if way["type"] != "way" or source["qid"] not in brands.qids_of(t, ("brand:wikidata",)):
            continue
        coords = way.get("geometry", [])
        if len(coords) < 4 or coords[0] != coords[-1] or not all(coords):
            continue
        first = coords[0]
        proj = Projection(first["lat"], first["lon"])
        poly = Polygon([proj.to_local(v["lat"], v["lon"]) for v in coords])
        if not poly.is_valid or not supermarkets.applies(t, poly.area):
            continue
        if camera and poly.distance(Point(proj.to_local(*camera))) > 65:
            continue
        if not camera and not (source.get("street") and source.get("number")):
            continue
        if any(
            source.get(k) and source[k] != t.get("addr:" + osm_key)
            for k, osm_key in (("street", "street"), ("number", "housenumber"))
        ):
            continue
        candidates.append((way, poly))
    return candidates[0] if len(candidates) == 1 else None


def extract(data, source, image):
    hit = match(data, source)
    if not hit or not all(source.get(k) for k in ("source", "author", "license")):
        return None
    way, poly = hit
    wall = supermarkets.facing_wall(poly.simplify(0.15), float(source["bearing"]))
    if not wall:
        return None
    length = wall[-1]
    # Estimate scale on the annotated plane using a known object or the mapped span.
    scale = (length if source.get("fit_reference") == "wall" else float(source["reference_m"])) / float(
        source["reference_px"]
    )
    if not 0 < scale < 1:
        raise ValueError("invalid photo scale")
    photo = ImageOps.exif_transpose(image).convert("RGB")
    props = dict(source.get("observed", {}))
    props["front"] = source["bearing"]
    props["source"] = source["source"]
    for name, (l, t, r, b) in source.get("samples", {}).items():
        if not (0 <= l < r <= photo.width and 0 <= t < b <= photo.height):
            raise ValueError("invalid photo sample")
        region = np.asarray(photo.crop((l, t, r, b))).reshape(-1, 3)
        rgb = np.median(region, axis=0).astype(int)
        props[name] = "#{:02x}{:02x}{:02x}".format(*tuple(rgb))
    for key in ("canopy", "gable", "lean", "lantern"):
        if key + "_px" in source:
            props[key] = round(scale * source[key + "_px"], 2)
    if "door_fraction" in source:
        props["door"] = source["door_fraction"]
    tags = {"mapgen:store:" + k: str(v) for k, v in props.items()}
    for k, tag in [("wall", "building:colour"), ("roof", "roof:colour")]:
        if k in props and not (way["tags"].get(tag) or way["tags"].get(tag.replace("colour", "color"))):
            tags[tag] = props[k]
    return "way/" + str(way["id"]), tags


def adjacent_deck(data, key):
    """Link a reviewed open deck only to an unambiguous adjoining garage."""
    store = next(w for w in data["elements"] if "way/" + str(w["id"]) == key and w["type"] == "way")
    first = store["geometry"][0]
    proj = Projection(first["lat"], first["lon"])

    def footprint(way):
        return Polygon([proj.to_local(g["lat"], g["lon"]) for g in way["geometry"]])

    poly = footprint(store)
    hits = []
    for w in data["elements"]:
        tags = w.get("tags", {})
        if w["type"] != "way" or tags.get("parking") != "multi-storey" or tags.get("building") != "parking":
            continue
        if len(w.get("geometry", ())) < 4 or not all(w["geometry"]):
            continue
        if poly.distance(footprint(w)) < 1.5:
            hits.append("way/" + str(w["id"]))
    return hits[0] if len(hits) == 1 else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("osm", type=Path, nargs="+")
    args = parser.parse_args()
    ways = {}
    for path in args.osm:
        raw = path.read_bytes()
        for w in json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)["elements"]:
            if w["type"] == "way":
                ways[w["id"]] = w
    tags = {}
    for source in json.loads(args.manifest.read_text()):
        with Image.open(args.manifest.parent / source["image"]) as photo:
            hit = extract({"elements": list(ways.values())}, source, photo)
        if hit:
            key, props = hit
            if key in tags:
                raise ValueError("Select one principal observation per branch")
            tags[key] = props
            if source.get("open_deck"):
                deck = adjacent_deck({"elements": list(ways.values())}, key)
                if deck:
                    tags[deck] = {"mapgen:store:deck": "yes"}
    print(json.dumps({"tags": tags}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
