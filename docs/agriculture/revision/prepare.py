"""Prepare one QA case from an osmium .seq and the public sources in metrics.json."""

import json
import subprocess
import sys
from pathlib import Path

qa = Path(__file__).resolve().parent
code = sys.argv[1]
config = qa / "verification/cases.json" if "--verification" in sys.argv else qa / "metrics.json"
case = json.loads(config.read_text())[code]
if "url" in case:
    subprocess.run(["curl", "--retry", "2", "-fsSL", case["url"], "-o", code + ".jpg"], check=True)
    data = {
        "type": "FeatureCollection",
        "source": "OpenStreetMap",
        "license": "ODbL-1.0",
        "features": [],
        "ortho": case["photo"],
    }
    if code in ("or", "po", "pd", "nl"):
        bbox = "4.29,52.001,4.31,52.015" if code == "nl" else "4.35,51.77,4.38,51.8"
        url = (
            "https://api.pdok.nl/rvo/gewaspercelen/ogc/v1/collections/brpgewas/items?bbox=" + bbox + "&f=json&limit=100"
        )
        plots = json.loads(subprocess.check_output(["curl", "-fsSL", url]))
        data.update(source="RVO BRP via PDOK", license="PDM-1.0")
        for f in plots["features"]:
            attrs = f["properties"]
            crop = attrs["gewas"]
            tags = {"crop": crop, "year": attrs["jaar"]}
            if code == "nl" and attrs["category"] in ("Bouwland", "Grasland"):
                tags["landuse"] = "meadow" if attrs["category"] == "Grasland" else "farmland"
            elif code != "nl" and attrs["category"] == "Bouwland" and crop.startswith("Peren."):
                tags.update(landuse="orchard")
            elif code != "nl" and attrs["category"] == "Bouwland" and crop.startswith("Aardappelen"):
                tags.update(landuse="farmland", rows="yes")
            else:
                continue
            f["properties"] = tags
            data["features"].append(f)
    Path(code + ".json").write_text(json.dumps(data))
Path(code + ".pos").write_text(" ".join(map(str, case["point"])))
subprocess.run(
    [sys.executable, str(qa.parent / "cache.py"), code, *map(str, case["point"]), str(case["radius"])], check=True
)
