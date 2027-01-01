"""Convert a local OSM XML extract to a flat Godot replay with synthetic demand."""
import bz2
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from mapgen import roadgraph, traffic
from mapgen.geo import Projection
from mapgen.rules import DEFAULT_RULES
from mapgen.terrain import flat_heightfield


def replay(source, country, side):
    with bz2.open(source) as stream:
        root = ET.parse(stream)
    b = root.find("bounds")
    south, west, north, east = (float(b.get(k)) for k in ("minlat", "minlon", "maxlat", "maxlon"))
    proj = Projection((north + south) / 2, (west + east) / 2)
    x, y = proj.to_local(north, east)
    nodes = {}
    elements = []
    for obj in root.iterfind("node"):
        point = dict(lat=float(obj.get("lat")), lon=float(obj.get("lon")))
        nodes[int(obj.get("id"))] = point
        elements.append(dict(type="node", id=int(obj.get("id")), **point,
                             tags={tag.get("k"): tag.get("v") for tag in obj.findall("tag")}))
    for obj in root.iterfind("way"):
        ids = [int(nd.get("ref")) for nd in obj.findall("nd")]
        if all(i in nodes for i in ids):
            elements.append(dict(type="way", id=int(obj.get("id")), nodes=ids,
                                 geometry=[nodes[i] for i in ids],
                                 tags={tag.get("k"): tag.get("v") for tag in obj.findall("tag")}))
    rules = dict(DEFAULT_RULES, driving_side=side, traffic=dict(DEFAULT_RULES["traffic"], scale=4))
    hf = flat_heightfield(-x, -y, 101, 101, x / 50, y / 50)
    graph = roadgraph.build({"elements": elements}, proj, (-x, -y, x, y), hf, rules, country)
    rows = traffic.plan(graph, rules)
    for r in rows:
        r.update(position=[r["x"], r["z"], -r["y"]], length=traffic.SIZES[r["kind"]][0],
                 model=traffic.model_key(r["kind"], r["colour"]))
    print(len(graph["edges"]), "edges,", len(rows), "vehicles")
    return {"graph": graph, "furniture": {"traffic": rows}}


if __name__ == "__main__":
    Path(sys.argv[4]).write_text(json.dumps(replay(*sys.argv[1:4])))
