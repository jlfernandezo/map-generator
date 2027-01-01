"""Normalize a Dutch BRP sample for the optional CLI input. Only for the QA case."""

import json
from pathlib import Path

d = json.loads(Path("brp").read_text())
fs = []
for f in d["features"]:
    t = f["properties"]
    if t["category"] not in ["Grasland", "Bouwland"]:
        continue
    f["properties"] = {
        "landuse": "meadow" if t["category"] == "Grasland" else "farmland",
        "crop": t["gewas"],
        "year": t["jaar"],
    }
    fs.append(f)
Path("nl.json").write_text(
    json.dumps(
        {
            "type": "FeatureCollection",
            "features": fs,
            "source": "RVO BRP via PDOK",
            "license": "PDM-1.0",
            "ortho": {
                "file": "nl.jpg",
                "bbox": [4.30215, 52.00536, 4.30685, 52.00824],
                "source": "Beeldmateriaal.nl via PDOK 2025",
                "license": "CC-BY-4.0",
            },
        }
    )
)
