"""Rebuild paired GLBs with public data, reusing the same tagged OSM ways in each pair."""
import json
import re
import struct
import zipfile
import subprocess
import sys
import time
from pathlib import Path
from statistics import median

import numpy as np
import requests

from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import QUERY

SITES = {
    "bern": (46.9479341680948, 7.447827221670185, "Federal Office of Topography swisstopo",
             "https://data.geo.admin.ch/ch.swisstopo.swissbuildings3d_3_0/swissbuildings3d_3_0_2021_1166-42/"
             "swissbuildings3d_3_0_2021_1166-42_2056_5728.citygml.zip", ".gml"),
    "zurich": (47.3735, 8.5415, "Federal Office of Topography swisstopo",
               "https://data.geo.admin.ch/ch.swisstopo.swissbuildings3d_3_0/swissbuildings3d_3_0_2019_1091-41/"
               "swissbuildings3d_3_0_2019_1091-41_2056_5728.citygml.zip", ".gml"),
    "delft": (52.0111, 4.3575, "3DBAG © 3D geoinformation research group and 3DGI",
              "https://api.3dbag.nl/collections/pand/items?bbox=84257,447421,84357,447521&limit=100", ".city.json"),
    "augsburg": (48.367, 10.889, "Bayerische Vermessungsverwaltung",
                 "https://download1.bayernwolke.de/a/lod2/citygml/638_5358.gml", ".gml"),
}


def download(url):
    response = requests.get(url, timeout=180, headers={"User-Agent": "map-generator/LoD2-replay (github.com/jlfernandezo/map-generator)"})
    response.raise_for_status()
    return response.content


def inspect_glb(path, expected):
    # Flat terrain, non-interleaved float positions, Y up.
    with path.open("rb") as stream:
        magic, version, size, length, kind = struct.unpack("<4sIIII", stream.read(20))
        assert (magic, version, size, kind) == (b"glTF", 2, path.stat().st_size, 0x4E4F534A)
        doc = json.loads(stream.read(length))
        stream.read(8)
        data = stream.read()
    count = 0
    for mesh in doc["meshes"]:
        for part in mesh["primitives"]:
            if not doc["materials"][part["material"]]["name"].startswith("CityModel"):
                continue
            count += doc["accessors"][part["indices"]]["count"] // 3
            a = doc["accessors"][part["attributes"]["POSITION"]]
            v = doc["bufferViews"][a["bufferView"]]
            assert a["componentType"] == 5126 and v.get("byteStride", 12) == 12
            pos = np.frombuffer(data, "<f4", a["count"] * 3, v.get("byteOffset", 0) + a.get("byteOffset", 0))
            assert np.isfinite(pos).all() and pos[1::3].min() >= 0
    assert count == expected


def extract_sample(archive, model, lat, lon, *, radius=135):
    """Stream the Swiss fixture by whole XML members to avoid expanding 2.5 GB on disk."""
    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, 2056, always_xy=True).transform(lon, lat)
    end = b"</core:cityObjectMember>"
    start = b"<core:cityObjectMember>"
    with zipfile.ZipFile(archive) as z, z.open(next(k for k in z.namelist() if k.endswith(".gml"))) as f:
        buf = b""
        with model.open("wb") as out:
            while chunk := f.read(2**22):
                parts = (buf + chunk).split(end)
                buf = parts.pop()
                for part in parts:
                    if b"<core:CityModel " in part:
                        head, part = part.split(start)
                        out.write(head)
                        part = start + part
                    first = re.search(rb"<gml:posList>([0-9.]+) ([0-9.]+)", part)
                    if first and abs(float(first[1])-round(x)) < radius and abs(float(first[2])-round(y)) < radius:
                        out.write(part + end)
            out.write(b"</core:CityModel>")


def run(root, name, *, centre=None, terrain=None, paired=False):
    lat, lon, source, url, ext = SITES[name]
    if centre is not None:
        lat, lon = centre
    proj = Projection(lat, lon)
    model = root / (name + ext)
    if not model.exists():
        if url.endswith(".zip"):
            archive = root / (name + ".zip")
            if not archive.exists():
                archive.write_bytes(download(url))
            extract_sample(archive, model, lat, lon)
        else:
            model.write_bytes(download(url))
    manifest = root / (name + "-source.json")
    license_id = "LicenseRef-swisstopo-OGD" if name in ("zurich", "bern") else "CC-BY-4.0"
    spec = dict(file=model.name, source=source, license=license_id, url=url)
    if terrain:
        spec.update(vertical_crs=terrain["vertical_crs"], terrain=terrain)
    manifest.write_text(json.dumps(spec))
    path = root / (name + ".osm.json")
    if not path.exists():
        s, w = proj.to_geo(-140, -140)
        n, e = proj.to_geo(140, 140)
        data = json.loads(download(f"https://api.openstreetmap.org/api/0.6/map.json?bbox={w:.6f},{s:.6f},{e:.6f},{n:.6f}"))["elements"]
        nodes = {r["id"]: dict(lat=r["lat"], lon=r["lon"]) for r in data if r["type"] == "node"}
        rows = [dict(type="way", id=f["id"], tags=f["tags"], geometry=[nodes[i] for i in f["nodes"]])
                for f in data if f["type"] == "way" and "tags" in f]
        path.write_text(json.dumps(dict(lat=lat, lon=lon, elements=rows)))
    s, w = proj.to_geo(-85, -85)
    n, e = proj.to_geo(85, 85)
    query = QUERY.format(s=f"{s:.6f}", w=f"{w:.6f}", n=f"{n:.6f}", e=f"{e:.6f}", lat=f"{lat:.6f}", lon=f"{lon:.6f}")
    cache = root / "city-cache"
    Fetcher(cache)._write_cache("overpass:" + query, path.read_bytes())
    for suffix in (("before", "after", "strict") if paired else ("before", "after")):
        out = root / (name + suffix + ".glb")
        cmd = [sys.executable, "-m", "mapgen", "generate", str(lat), str(lon), "-r", "85", "--cache-dir", str(cache),
               "--offline", "--no-photos", "--flat", "--no-ml-buildings", "--no-download-textures", "--ground",
               "tiled", "--quiet", "-o", str(out)]
        if suffix == "strict":
            strict = root / (name + "-strict.json")
            strict.write_text(json.dumps(dict(spec, terrain=dict(terrain, strict_relief=True))))
            cmd.extend(["--city-model", str(strict)])
        elif suffix == "after":
            cmd.extend(["--city-model", str(manifest)])
        start = time.monotonic()
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        meta = json.loads(out.with_suffix(".json").read_text())
        print(out, round(time.monotonic() - start, 2), "s", meta["stats"]["triangles"], "triangles", out.stat().st_size, "bytes")
        if suffix == "before":
            original_count = meta["stats"]["buildings"]
        else:
            assert meta["stats"]["buildings"] == original_count
        inspect_glb(out, meta.get("city_model", {}).get("triangles", 0))
    report = meta["city_model"]
    matches = [r for r in report["objects"] if r["status"] == "matched"]
    refs = {f["id"]: f["tags"].get("ref:bag") for f in json.loads(path.read_text())["elements"]}
    checks = [r["source_id"].split(".")[-1] == refs[r["osm_id"]] for r in matches if refs[r["osm_id"]]]
    print(len(matches), "/", meta["stats"]["buildings"], "median IoU", median(r["iou"] for r in matches) if matches else None,
          "BAG agreement", sum(checks), "/", len(checks), report.get("error"), report["rejected"])


if __name__ == "__main__":
    work = Path(sys.argv[1])
    work.mkdir(parents=True, exist_ok=True)
    for site in sys.argv[2:] or ("zurich", "delft", "augsburg"):
        run(work, site)
