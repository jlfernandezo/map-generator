"""Real CLI review. Use a shared input directory for both revisions. OSM & Paris ODbL."""
import csv
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode
from urllib.request import urlopen
import xml.etree.ElementTree as ET

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY


def download(path, url):
    if not path.exists():
        with urlopen(url, timeout=90) as resp:
            path.write_bytes(resp.read())
    return path


def census(folder):
    url = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/les-arbres/records?"
    path = folder / "trees.csv"
    with path.open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow("id lat lon genus species height circumference source license".split())
        for offset in range(0, 300, 100):
            query = urlencode(dict(where="within_distance(geo_point_2d,geom'POINT(2.3505 48.8565)',180m)",
                                   limit=100, offset=offset, order_by="idbase"))
            for row in json.loads(download(folder / f"paris{offset}", url + query).read_bytes())["results"]:
                p = row["geo_point_2d"]
                genus = row["genre"] or ""
                epithet = row["espece"] or ""
                species = f"{genus} {epithet}" if epithet and epithet not in ("sp.", "spp.") else ""
                writer.writerow([row["idbase"], p["lat"], p["lon"], genus, species, row["hauteurenm"],
                                 f"{row['circonferenceencm'] or 0} cm", "Ville de Paris, Les arbres", "ODbL-1.0"])
    return path


def run(folder, out, country, lat, lon, bbox, extra, radius=105, snapshot=None):
    root = ET.parse(download(folder / ((snapshot or country) + ".xml"), "https://api.openstreetmap.org/api/0.6/map?bbox=" + bbox))
    points = {p.get("id"): dict(lat=float(p.get("lat")), lon=float(p.get("lon"))) for p in root.findall("node")}
    elements = [dict(type="area", tags={"ISO3166-1": country.upper()})]
    for item in root.getroot():
        tags = {t.get("k"): t.get("v") for t in item.findall("tag")}
        if not tags or item.tag not in ("way", "node"):
            continue
        coords = points[item.get("id")] if item.tag == "node" else dict(geometry=[points[n.get("ref")] for n in item.findall("nd")])
        elements.append(dict(type=item.tag, id=int(item.get("id")), tags=tags, **coords))
    projection = Projection(lat, lon)

    s, w = projection.to_geo(-radius, -radius)
    n, e = projection.to_geo(radius, radius)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}", lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    cache = folder / country
    Fetcher(cache)._write_cache("overpass:" + query, json.dumps({"elements": elements}).encode())
    subprocess.run(["mapgen", "generate", str(lat), str(lon), "-r", str(radius), "--cache-dir", str(cache),
                    "--offline", "--flat", "--no-photos", "--no-ml-buildings", "--instancing",
                    "--no-download-textures", "--texture-size", "256", "--no-clouds", "--no-haze",
                    "-o", str(out / (country + ".glb")), "--quiet", *extra], check=True)


if __name__ == "__main__":
    folder, out = map(Path, sys.argv[1:3])
    for path in (folder, out):
        path.mkdir(parents=True, exist_ok=True)
    run(folder, out, "cl", -33.4375, -70.6505, "-70.652,-33.439,-70.649,-33.436", [])
    run(folder, out, "sg", 1.2915, 103.8515, "103.85,1.29,103.853,1.293", [])
    run(folder, out, "fr", 48.8565, 2.3505, "2.349,48.855,2.352,48.858",
        ["--tree-inventory", str(census(folder))] if "--inventory" in sys.argv else [])
