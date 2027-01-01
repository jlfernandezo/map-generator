"""Run mapgen generate against isolated public OSM ways, without live Overpass."""
import json
from pathlib import Path
import sys
from unittest.mock import patch
import xml.etree.ElementTree as ET

import requests

from mapgen import cli
from mapgen.fetch import Fetcher

CASES = {"chile": 25107317, "berlin": 8080757, "marseille": 5051212}


def read_way(way_id):
    response = requests.get(f"https://api.openstreetmap.org/api/0.6/way/{way_id}/full", timeout=40,
                            headers={"User-Agent": "Mapgen-residential/1.0 (github.com/jlfernandezo/map-generator)"})
    response.raise_for_status()
    root = ET.fromstring(response.content)
    way = root.find("way")
    nodes = {n.get("id"): {k: float(n.get(k)) for k in ("lat", "lon")} for n in root.findall("node")}
    return {"elements": [{"type": "way", "id": way_id, "version": way.get("version"),
                          "tags": {t.get("k"): t.get("v") for t in way.findall("tag")},
                          "geometry": [nodes[n.get("ref")] for n in way.findall("nd")]}]}


def generate(folder, label, city, way_id):
    folder.mkdir(parents=True, exist_ok=True)
    source = folder / (city + ".json")
    if not source.exists():
        source.write_text(json.dumps(read_way(way_id)))
    way = json.loads(source.read_bytes())["elements"][0]
    assert way["id"] == way_id
    coords = []
    for key in ("lat", "lon"):
        values = [n[key] for n in way["geometry"]]
        coords.append(str((min(values) + max(values)) / 2))
    output = folder / f"{city}-{label}.glb"
    args = ["generate", *coords, "-r", "95", "--flat", "--resolution", "2", "--offline", "--quiet",
            "--no-landmarks", "--no-photos", "--no-ml-buildings", "--no-roads", "--no-trees", "--no-urban-details",
            "--no-download-textures", "--no-clouds", "--no-haze", "-o", str(output)]
    if label != "before":
        args.extend(["--rules", str(Path(__file__).with_name("residential.json"))])
    with patch.object(Fetcher, "post_form", return_value=source.read_bytes()):
        if cli.main(args):
            raise RuntimeError(city)


if __name__ == "__main__":
    for name, identifier in CASES.items():
        generate(Path(sys.argv[1]), sys.argv[2], name, identifier)
