"""python examples/residential_measure.py OSM_DIR LOCAL_PHOTO_DIR OUTPUT_RULES"""

import json
from pathlib import Path
import sys

from residential_sites import extract, SITES
from mapgen.residential_observations import observe

if __name__ == "__main__":
    folder, images, dest = map(Path, sys.argv[1:])
    here = Path(__file__).parent
    rules = json.loads((here / "residential.json").read_bytes())
    ways = {
        f'way/{el["id"]}': el
        for name, (_, _, bbox) in SITES.items()
        for el in json.loads(extract(folder / name, bbox))["elements"]
        if el["type"] == "way"
    }
    for spec in json.loads((here / "residential_sources.json").read_bytes()):
        key = spec["osm"]
        rules["tags"][key].update(observe(ways[key], spec, images / spec["file"]))
    dest.write_text(json.dumps(rules, indent=2) + "\n")
