"""Same neighbourhood crop for both revisions, using OSM XML instead of live Overpass."""

import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import xml.etree.ElementTree as ET

import requests

from mapgen import cli
from mapgen.fetch import Fetcher

SITES = {
    "chile": (-33.430073, -70.62296825, "-70.6253,-33.4317,-70.6211,-33.4283"),
    "berlin": (52.51022715, 13.24388555, "13.242,52.509,13.246,52.512"),
    "marseille": (43.2613235, 5.39627595, "5.394,43.259,5.398,43.263"),
}


def extract(path, bbox):
    if not path.exists():
        response = requests.get(
            "https://api.openstreetmap.org/api/0.6/map?bbox=" + bbox,
            timeout=60,
            headers={"User-Agent": "Mapgen-residential/1.0 (github.com/jlfernandezo/map-generator)"},
        )
        response.raise_for_status()
        path.write_bytes(response.content)
    root = ET.parse(path)
    nodes, ways, elements = {}, {}, []
    for item in root.getroot():
        if item.tag not in ("node", "way", "relation"):
            continue
        key = int(item.get("id"))
        tags = {t.get("k"): t.get("v") for t in item.findall("tag")}
        record = dict(id=key, type=item.tag, tags=tags)
        if item.tag == "node":
            nodes[key] = {k: float(item.get(k)) for k in ("lat", "lon")}
            record.update(nodes[key])
        elif item.tag == "way":
            record["nodes"] = [int(n.get("ref")) for n in item.findall("nd")]
            record["geometry"] = ways[key] = [nodes[i] for i in record["nodes"]]
        else:
            members = [
                dict(type="way", role=m.get("role"), ref=int(m.get("ref")))
                for m in item.findall("member")
                if m.get("type") == "way"
            ]
            if tags.get("type") != "multipolygon" or not all(m["ref"] in ways for m in members):
                continue
            record["members"] = [dict(m, geometry=ways[m["ref"]]) for m in members]
        if tags:
            elements.append(record)
    return json.dumps({"elements": elements}).encode()


def generate(folder, label, city):
    folder.mkdir(parents=True, exist_ok=True)
    lat, lon, bbox = SITES[city]
    data = extract(folder / city, bbox)
    crop = json.loads(data)
    country = {"chile": "CL", "marseille": "FR", "berlin": "DE"}[city]
    crop["elements"].append({"type": "area", "tags": {"ISO3166-1": country}})
    data = json.dumps(crop).encode()
    args = [
        "generate",
        str(lat),
        str(lon),
        "-r",
        "125",
        "--resolution",
        ".35",
        "--texture-size",
        "512",
        "--no-landmarks",
        "--no-photos",
        "--no-ml-buildings",
        "--parked-cars",
        "--pedestrians",
        "--no-download-textures",
        "--no-clouds",
        "--no-haze",
        "--rules",
        str(Path(__file__).with_name("residential.json")),
        "-o",
        str(folder / f"{city}-{label}.glb"),
    ]
    get = Fetcher.get

    def restricted(self, url, **kw):
        if "/terrarium/" in url:
            return get(self, url, **kw)
        return get(Fetcher(offline=True), url, **kw)

    def query(self, urls, form, **kwargs):
        return data if "is_in(" in form["data"] else b'{"elements":[]}'

    with tempfile.TemporaryDirectory() as temp:
        if label == "before":
            # Compare the new annex identification with #32's original OSM interpretation.
            rules = json.loads(Path(args[-3]).read_bytes())
            rules["tags"] = {k: v for k, v in rules["tags"].items() if not v.get("mapgen:residential_annex")}
            path = Path(temp) / "prior.json"
            path.write_text(json.dumps(rules))
            args[-3] = str(path)
        with patch.object(Fetcher, "post_form", query), patch.object(Fetcher, "get", restricted):
            if cli.main(args):
                raise RuntimeError(city)


if __name__ == "__main__":
    for name in sys.argv[3:] or SITES:
        generate(Path(sys.argv[1]), sys.argv[2], name)
