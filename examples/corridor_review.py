"""Review local OSM API XML extracts. See docs/corridors.md for bounds and attribution."""
import argparse
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import shapely
from PIL import Image, ImageDraw
from mapgen import scene, streets, terrain
from mapgen.fetch import Fetcher
from mapgen.geo import Projection

CASES = [
    ("stgo", -33.4455, -70.6525, "CL"),
    ("valpo", -33.0405, -71.6285, "CL"),
    ("london", 51.5035, -0.1245, "GB"),
]


def extract(path, country):
    root = ET.parse(path)
    nodes = {n.get("id"): dict(lat=float(n.get("lat")), lon=float(n.get("lon"))) for n in root.findall("node")}
    data = [{"type": "area", "tags": {"ISO3166-1": country}}]
    for el in root.iterfind("*"):
        tags = {t.get("k"): t.get("v") for t in el.findall("tag")}
        if not tags or el.tag not in ("node", "way"):
            continue
        row = dict(type=el.tag, id=int(el.get("id")), tags=tags)
        if el.tag == "way":
            refs = [n.get("ref") for n in el.findall("nd")]
            row.update(nodes=list(map(int, refs)), geometry=[nodes[n] for n in refs])
        else:
            row.update(nodes[el.get("id")])
        data.append(row)
    return {"elements": data}


def review(inputs, output, name, lat, lon, country, relief=False):
    data = extract(inputs / name, country)
    if relief:
        # Populate only the elevation cache, keeping scene generation offline.
        dem = terrain.fetch_heightfield(Fetcher(output / "cache"), Projection(lat, lon), -150, -150, 76, 76, 4, 4)
        if dem.missing_tiles:
            raise RuntimeError("Incomplete elevation coverage")
    opts = scene.Options(lat, lon, radius=150, flat=not relief, offline=True, output=str(output / (name + ".glb")),
                         cache_dir=str(output / "cache"), buildings=False, trees=False, photos=False, landmarks=False,
                         download_textures=False, texture_size=128, furniture=False, barriers=False)
    results = []

    def measure(*args, **kwargs):
        start = time.perf_counter()
        st = streets.build_streets(*args, **kwargs)
        results.append((st, time.perf_counter() - start))
        return st

    with patch.object(scene, "fetch_osm", return_value=data), patch.object(scene, "build_streets", measure):
        meta = scene.generate(opts)
    st, duration = results[0]
    if relief:
        import numpy as np

        hf = st._hf
        if np.ptp(hf.heights) == 0:
            raise RuntimeError("Scene fell back to flat terrain")
        print("Relief m", round(float(np.ptp(hf.heights)), 2))
        for key in ("Roads", "RoadsSetts", "RoadsSlabs", "Markings"):
            if key not in st.meshes or st.meshes[key].empty:
                continue
            p, _, _, _, idx = st.meshes[key].arrays()
            x, y, z = p[idx.reshape(-1, 3)].mean(axis=1).T
            dz = z - hf.sample(x, y)
            print(key, "buried", int((dz < 0).sum()), "/", len(dz), "min m", round(float(dz.min()), 4))
    im = Image.new("RGB", (1800, 1800), "#859966")
    draw = ImageDraw.Draw(im)
    for key, color in [("Sidewalks", "#cabfaf"), ("Roads", "#46484e"),
                       ("RoadsSetts", "#675e57"), ("RoadsSlabs", "#999792"), ("ColouredLanes", "#bd6250"), ("Markings", "#fffadc")]:
        mesh = st.meshes.get(key)
        if not mesh or mesh.empty:
            continue
        p, _, _, _, idx = mesh.arrays()
        triangles = p[idx.reshape(-1, 3), :2]
        for tri in triangles:
            draw.polygon([(900 + x * 6, 900 - y * 6) for x, y in tri], fill=color)
        if key == "Markings":
            polys = shapely.polygons(triangles)
            # Mark individual duplicate faces in magenta, ignoring slivers
            # below 1 cm² introduced by float32 GLB coordinates.
            i, j = shapely.STRtree(polys).query(polys, predicate="intersects")
            overlap = shapely.intersection(polys[i[i < j]], polys[j[i < j]])
            for patch_geom in shapely.get_parts(overlap[shapely.area(overlap) > .0001]):
                if patch_geom.geom_type == "Polygon":
                    draw.line([(900 + x * 6, 900 - y * 6) for x, y in patch_geom.exterior.coords],
                              fill="#ff2181", width=5)
            union = shapely.union_all(polys, grid_size=1e-5)
            print(name, "duplicate paint m²", round(shapely.area(polys).sum() - union.area, 4),
                  "outside carriage m²", round((union - st.carriage).area, 4))
    im.resize((900, 900), Image.Resampling.LANCZOS).save(output / (name + ".png"))
    print(name, "ways", st.count, "seconds", round(duration, 3), "scene triangles", meta["stats"]["triangles"],
          "carriage", round(st.carriage.area, 2), "walk", round(st.sidewalks.area, 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("case", nargs="?", choices=[c[0] for c in CASES])
    parser.add_argument("--relief", action="store_true", help="Fetch public Terrarium elevations")
    args = parser.parse_args()
    source, target = args.source, args.target
    target.mkdir(exist_ok=True, parents=True)
    for case in CASES:
        if not args.case or case[0] == args.case:
            review(source, target, *case, relief=args.relief)
