"""Compact extracts from OSM /api/0.6/map XML. Run on local downloads only."""
import gzip
import json
import sys
from pathlib import Path
from xml.etree import ElementTree

from mapgen.osm import _classify

HERE = Path(__file__).parent


def convert(source, country):
    tree = ElementTree.parse(source)
    points = {e.get("id"): dict(lat=float(e.get("lat")), lon=float(e.get("lon"))) for e in tree.findall("node")}
    elements = [dict(type="area", id=0, tags={"ISO3166-1": country})]
    for e in tree.getroot():
        if e.tag not in ("node", "way"):
            continue
        tags = {t.get("k"): t.get("v") for t in e.findall("tag") if t.get("k") == "addr:street" or t.get("k").split(":")[0] in
                "name width height min_height building roof entrance highway lanes sidewalk bridge tunnel layer access oneway "
                "cycleway surface service junction crossing foot bicycle maxspeed parking turn public_transport barrier "
                "aeroway railway water waterway natural leaf_type leisure landuse place area amenity shop species".split()}
        if not (_classify(tags, e.tag == "node") or tags.get("entrance") or tags.get("aeroway") == "helipad"):
            continue
        if tags.get("railway") and tags.get("tunnel") == "yes":
            continue
        data = points[e.get("id")] if e.tag == "node" else {"geometry": [points[n.get("ref")] for n in e.findall("nd")]}
        elements.append(dict(type=e.tag, id=int(e.get("id")), tags=tags, **data))
    target = HERE / (country + ".json.gz")
    target.write_bytes(gzip.compress(json.dumps({"elements": elements}, separators=(",", ":")).encode(), mtime=0))


if __name__ == "__main__":
    convert(*sys.argv[1:])
