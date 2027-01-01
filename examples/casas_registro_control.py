"""Compare the final CLI assignments with withheld tags, polygons and elevation samples."""
import csv
import json
from pathlib import Path
import sys
from collections import Counter

import numpy as np
import shapely
from PIL import Image
from mapgen import citymodel, osm
from mapgen.geo import Projection


def elevation(root, proj):
    local = citymodel._projection("EPSG:28992", proj)
    arrays = []
    for name in ("dsm", "dtm"):
        raster = np.asarray(Image.open(root / (name + ".tif")))
        assert raster.shape == (300, 300)
        y, x = np.where(abs(raster) < 1000)
        arrays.append(local(np.column_stack([84232 + .5*x + .25, 447546 - .5*y - .25, raster[y, x]])))
    return arrays


def compare(root, name):
    def read(file):
        return json.loads((root / (file + ".json")).read_text())

    audit = read(name + "-register")
    selected = read(name + "selected")
    data = read(name + ".osm")
    proj = Projection(data["lat"], data["lon"])
    osm_by_id = {f.osm_id: f for f in osm.parse_osm(data, proj) if f.kind == "building"}
    rows = {o["source_id"]: o for o in selected["city_model"]["objects"] if o["status"] == "matched"}
    assert {k: o["osm_id"] for k, o in rows.items()} == {k: v["osm_id"] for k, v in audit.items() if v["accepted"]}
    solids = {s.identifier: s for s in citymodel.read(root / (name+"-residential-source.json"), proj,
                                                      shapely.box(-85, -85, 85, 85), dict(rejected=Counter()))}
    if name == "delft":
        dsm, dtm = elevation(root, proj)
        polygons = {b["properties"]["identificatie"]: shapely.transform(
            shapely.geometry.shape(b["geometry"]), lambda xy: np.column_stack(proj.to_local(xy[:, 1], xy[:, 0])))
                    for b in read("pand")["features"]}
    else:
        controls = {a["osm"]: a for a in read("control")}
    for key, v in audit.items():
        f = osm_by_id[v["osm_id"]]
        code = v.get("building")
        item = dict(osm_id=f.osm_id, use=v.get("use"), units=v.get("units"), reason=v["reason"],
                    year=v.get("year"), storeys=v.get("storeys"), roof=v.get("roof"),
                    address_count=len(v.get("addresses", [])), entrances=len(v.get("entrance_xy_m", {})))
        if key in rows:
            row = rows[key]
            p = solids[key].footprint
            if name == "delft":
                ref = polygons[code]
                top = dsm[shapely.contains_xy(ref.buffer(-.35), *dsm[:, :2].T), 2]
                base = dtm[shapely.contains_xy(ref.buffer(5), *dtm[:, :2].T), 2]
                h = np.percentile(top, 99) - np.percentile(base, 10) if min(len(top), len(base)) >= 30 else None
                item.update(identity="ref:bag" if f.tags.get("ref:bag") == code else "unverified",
                            bag_iou=round(p.intersection(ref).area / p.union(ref).area, 4))
                area = ref.area
            else:
                c = controls[f.osm_id]
                h = c.get("laser_height_m")
                attrs = read("gwr-"+code)["feature"]["attributes"]
                area = attrs["garea"]
                number = f.tags.get("addr:housenumber")
                conflict = f.tags.get("addr:street") not in attrs["strname"] or number != attrs["deinr"]
                identity = "unverified" if not number else "conflict" if conflict else "street_number"
                item.update(identity=identity, point_check=c["identity"], roof_mae=c.get("roof_mae_m"))
            item.update(osm_iou=row["iou"], previous_area=round(f.geom.area, 2), model_area=round(p.area, 2),
                        control_area=round(area, 2) if area else None, previous_h=row["previous_height_m"],
                        model_h=row["height_m"], control_h=round(h, 3) if h is not None else None)
        yield item


if __name__ == "__main__":
    rows = list(compare(Path(sys.argv[1]), sys.argv[2]))
    writer = csv.DictWriter(sys.stdout, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
