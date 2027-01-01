"""Post-generation controls only. Federal Office of Topography swisstopo, BFS GWR, OSM contributors."""
import json
import sys
from collections import Counter
from pathlib import Path

import laspy
import numpy as np
import shapely
import requests
from defusedxml import ElementTree
from pyproj import Transformer

from mapgen import citymodel, osm
from mapgen.geo import Projection
from replay import download

LAS = ("https://data.geo.admin.ch/ch.swisstopo.swisssurface3d/swisssurface3d_2024_2683-1247/"
       "swisssurface3d_2024_2683-1247_2056_5728.copc.laz")
GWR = "https://api3.geo.admin.ch/rest/services/ech/MapServer/ch.bfs.gebaeude_wohnungs_register/{}_0?sr=2056"


def cloud(root, proj, *, name="zurich"):
    path = root / ("bern.las" if name == "bern" else "ch5.laz")
    if name == "zurich" and not path.exists():
        path.write_bytes(download(LAS))
    x, y = Transformer.from_crs(4326, 2056, always_xy=True).transform(proj.lon0, proj.lat0)
    points = []
    with laspy.open(path) as source:
        for chunk in source.chunk_iterator(1000000):
            mask = (abs(np.asarray(chunk.x) - x) < 140) & (abs(np.asarray(chunk.y) - y) < 140)
            points.append(np.c_[chunk.x[mask], chunk.y[mask], chunk.z[mask], np.asarray(chunk.classification)[mask]])
    return np.vstack(points)


def measure(solid, roof, terrain, level=None):
    p = solid.footprint
    ground = terrain[shapely.contains_xy(p.buffer(5), *terrain[:, :2].T), 2]
    interior = roof[shapely.contains_xy(p.buffer(-.35), *roof[:, :2].T)]
    errors, columns = [], []
    for tri in solid.triangles[solid.roof]:
        normal = np.cross(tri[1] - tri[0], tri[2] - tri[0])
        if normal[2] <= 1e-8:
            continue
        points = interior[shapely.contains_xy(shapely.Polygon(tri[:, :2]), *interior[:, :2].T)]
        predicted = solid.ground + tri[0, 2] - (points[:, :2] - tri[0, :2]) @ normal[:2] / normal[2]
        errors.extend(abs(predicted - points[:, 2]))
        if level is not None:
            columns.append(np.c_[points[:, :2], predicted, points[:, 2]])
    result = dict(points=len(errors), ground_points=len(ground))
    if len(errors) >= 30:
        upper = interior[interior[:, 2] > solid.height + solid.ground + 5]
        result.update(roof_top_m=solid.height + solid.ground,
                      roof_p99_m=float(np.percentile(interior[:, 2], 99)), high_points=len(upper))
        if len(upper):
            result["max_edge_distance_m"] = float(shapely.distance(p.boundary, shapely.points(upper[:, :2])).max())
        if len(ground):
            result["ground_p10_m"] = float(np.percentile(ground, 10))
        result["roof_mae_m"] = round(float(np.mean(errors)), 3)
        if len(ground) >= 30:
            result["laser_height_m"] = round(float(np.percentile(interior[:, 2], 99) - np.percentile(ground, 10)), 3)
    if columns and "laser_height_m" in result:
        # Same returns and XY weights in all three estimates. Keep cells with
        # evidence only, including a fractional area on the inner boundary.
        h = np.vstack(columns)
        cells, idx = np.unique(np.floor(h[:, :2]), axis=0, return_inverse=True)
        idx = idx.ravel()
        inside = p.buffer(-.35)
        grid = shapely.box(*cells.T, *(cells + 1).T)
        areas = shapely.area(shapely.intersection(inside, grid))
        result.update(sample_m2=float(areas.sum()), interior_m2=float(inside.area))
        for name, values in (("raw", h[:, 2] - solid.ground), ("cut", h[:, 2] - level),
                             ("lidar", h[:, 3] - np.percentile(ground, 10))):
            heights = np.bincount(idx, weights=values) / np.bincount(idx)
            result[name + "_columns_m3"] = float(areas @ heights)
    return result


def validate(root, *, compare=False, name="zurich"):
    data = json.loads((root / f"{name}.osm.json").read_text())
    proj = Projection(data["lat"], data["lon"])
    local = citymodel._projection("EPSG:2056", proj)
    points = cloud(root, proj, name=name)
    roof, terrain = [local(points[points[:, 3] == code, :3]) for code in (6, 2)]
    objects = json.loads((root / f"{name}after.json").read_text())["city_model"]["objects"]
    shapes = {f.osm_id: f.geom for f in osm.parse_osm(data, proj) if f.kind == "building"}
    solids = {s.identifier: s for s in citymodel.read(root / f"{name}-source.json", proj,
                                                      shapely.box(-85, -85, 85, 85), dict(rejected=Counter()))}
    ids = {b.get("{http://www.opengis.net/gml}id"): b.findtext('./*[@name="EGID"]/{*}value')
           for b in ElementTree.parse(root / f"{name}.gml").findall(".//{*}Building")}
    rows = []
    for obj in objects:
        if obj["status"] != "matched":
            continue
        solid = solids[obj["source_id"]]
        egid = ids[solid.identifier]
        level = obj.get("terrain_level_m", solid.ground) if compare else None
        row = dict(osm=obj["osm_id"], egid=egid, height_m=obj["height_m"], previous_m=obj["previous_height_m"],
                   volume_m3=obj["volume_m3"], **measure(solid, roof, terrain, level))
        if compare:
            row.update(raw_height_m=solid.height, raw_volume_m3=solid.volume,
                       rejection=obj.get("terrain_rejection"))
        rows.append(row)
        if not egid or not egid.isdigit():
            continue
        path = root / f"gwr-{egid}.json"
        try:
            if not path.exists():
                path.write_bytes(download(GWR.format(egid)))
            a = json.loads(path.read_text())["feature"]["attributes"]
            if str(a["egid"]) != egid or a.get("gkode") is None or a.get("gkodn") is None:
                raise ValueError("unavailable_coordinate")
        except (requests.RequestException, KeyError, ValueError, TypeError):
            row["identity"] = "no_data"
            continue
        point = shapely.Point(local(np.array([[a["gkode"], a["gkodn"], 0]]))[0, :2])
        hits = [key for key, shape in shapes.items() if shape.contains(point)]
        row.update(identity="unique" if hits == [row["osm"]] else "ambiguous" if len(hits) > 1 else
                   "other" if hits else "outside", register_m3=a.get("gvol"), norm=a.get("gvolnorm"))
    return rows


if __name__ == "__main__":
    print(json.dumps(validate(Path(sys.argv[1])), indent=2))
