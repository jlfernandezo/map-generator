"""Unblinded test using the actual OSM node references, separate from evaluate.py."""

import json
from pathlib import Path
from mapgen import osm, temple_access, temples
from mapgen.geo import Projection

root = Path(__file__).parent
mapped = json.loads((root / "mapped.json").read_text())
for sample in json.loads((root / "samples.json").read_text()):
    way = sample["elements"][0]
    key = str(way["id"])
    if key not in mapped:
        continue
    way["nodes"] = mapped[key]["nodes"]
    sample["elements"].extend(mapped[key]["entries"])
    proj = Projection(*sample["center"])
    poly = osm.parse_osm(sample, proj)[0].geom.simplify(0.15)
    rules = temple_access.node_rules(sample)
    tags = rules.get("way/" + key, {})
    found = temple_access.bind_nodes(tags, proj, temples.faces(poly, None, None), [])
    print(sample["area"], key, len(found), [r.way for r in found])
