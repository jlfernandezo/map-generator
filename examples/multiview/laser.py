"""Independent 3DBAG/AHN diagnostic. No mesh import or changes to the scene.

Adapted attributes, © 3D geoinformation research group and 3DGI, CC BY 4.0.
https://3dbag.nl/ | https://creativecommons.org/licenses/by/4.0/
"""
import argparse
import json
import math
from pathlib import Path

from mapgen.fetch import Fetcher


def extract(document):
    """Read one complete API page, with an explicit no-data path."""
    if document["numberMatched"] != len(document["features"]):
        raise ValueError("Partial page: request a smaller bounding box")
    rows = []
    for feature in document["features"]:
        buildings = [o for o in feature["CityObjects"].values() if o["type"] == "Building"]
        row = dict(id=feature["id"], support="no_verified_height")
        rows.append(row)
        if len(buildings) != 1:
            continue
        attrs = buildings[0]["attributes"]
        source = attrs.get("b3_pw_bron") or ""
        if (not source.startswith("ahn") or attrs.get("b3_kwaliteitsindicator") is not True
                or attrs.get("b3_pw_onvoldoende") is not False or attrs.get("b3_extrusie") != "standard"
                or attrs.get("b3_val3dity_lod22") not in ("[]", [])):
            continue
        ground, roof = attrs.get("b3_h_maaiveld"), attrs.get("b3_h_dak_50p")
        if not all(isinstance(z, (int, float)) and math.isfinite(z) for z in [ground, roof]) or roof <= ground:
            continue
        row.update(support=source, median_roof_above_ground_m=round(roof - ground, 2))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bbox", help="xmin,ymin,xmax,ymax in Dutch RD New metres")
    parser.add_argument("cache")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bbox = ",".join(str(int(x)) for x in args.bbox.split(","))
    url = "https://api.3dbag.nl/collections/pand/items?bbox=" + bbox + "&limit=30"
    raw = Fetcher(args.cache).get(url)
    result = dict(url=url, bytes=len(raw), attribution="3DBAG © 3D geoinformation research group and 3DGI",
                  license="https://creativecommons.org/licenses/by/4.0/", change="Roof median minus ground",
                  buildings=extract(json.loads(raw)))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
