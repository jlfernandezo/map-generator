"""Audit complete source shells before optional terrain cuts, on replay outputs."""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer

from mapgen import citymodel, cityterrain
from mapgen.geo import Projection


def audit(root, name):
    osm = json.loads((root / (name + ".osm.json")).read_text())
    proj = Projection(osm["lat"], osm["lon"])
    source = root / (name + "-source.json")
    report = dict(rejected=Counter())
    solids = citymodel.read(source, proj, shapely.box(-85, -85, 85, 85), report)
    rows = json.loads((root / (name + "after.json")).read_text())["city_model"]["objects"]
    matched = {r["source_id"] for r in rows if r["status"] == "matched"}
    epsg = {"zurich": 2056, "delft": 28992, "augsburg": 25832}[name]
    tr = Transformer.from_crs(4326, epsg, always_xy=True)
    references = {}
    if name == "delft":
        for f in json.loads((root / "delft.city.json").read_text())["features"]:
            references[f["id"]] = f["CityObjects"][f["id"]]["attributes"].get("b3_volume_lod22")
    residuals, distortion, bag = [], [], []
    for obj in solids:
        if obj.identifier not in matched:
            continue
        a, b, c = obj.triangles.transpose(1, 0, 2)
        # Divergence theorem with vertical flux instead of tetrahedra.
        flux = np.sum(np.cross(b-a, c-a)[:, 2] * obj.triangles[:, :, 2].mean(axis=1)) / 2
        check = cityterrain.manifold(obj.triangles).volume()
        residuals.append(max(abs(obj.volume-flux), abs(obj.volume-check)))
        xyz = obj.triangles.copy()
        lat, lon = proj.to_geo(xyz[:, :, 0], xyz[:, :, 1])
        xyz[:, :, :2] = np.stack(tr.transform(lon, lat), axis=2)
        xyz -= xyz[0, 0].copy()
        a, b, c = xyz.transpose(1, 0, 2)
        native = (a * np.cross(b, c)).sum() / 6
        distortion.append(abs(obj.volume/native - 1))
        if references.get(obj.identifier):
            bag.append(abs(native/references[obj.identifier] - 1))
    assert matched and len(residuals) == len(matched) and max(residuals) < 1e-6
    print(name, len(matched), "max residual m³", max(residuals), "max CRS %", 100*max(distortion))
    if bag:
        print("3DBAG", len(bag), "mean absolute %", 100*np.mean(bag), "max %", 100*max(bag))


if __name__ == "__main__":
    for site in sys.argv[2:]:
        audit(Path(sys.argv[1]), site)
