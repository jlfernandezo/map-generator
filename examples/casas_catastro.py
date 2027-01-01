"""Adaptador de ensayo para BAN y Cadastre Etalab. Mantener los archivos de entrada locales."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

import shapely
from shapely.geometry import Point, box, shape
from shapely.ops import transform

from mapgen.casas_portales import Entrance, link, sightline
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import parse_osm
from mapgen.photos import search_panoramax, thin


def records(path, projection, extent):
    def local(x, y):
        return projection.to_local(y, x)

    with gzip.open(path, "rt") as stream:
        for feature in json.load(stream)["features"]:
            if not feature.get("geometry"):
                continue
            geom = shape(feature["geometry"])
            if geom.is_empty or not geom.is_valid:
                continue
            geom = transform(local, geom)
            if geom.intersects(extent):
                yield feature, geom


def load(folder, code, projection, radius):
    portals, labels = [], {}
    with gzip.open(folder / f"a{code[:2]}.gz", "rt") as stream:
        for row in csv.DictReader(stream, delimiter=";"):
            if row["code_insee"] != code or row["type_position"] != "entrée" or row["certification_commune"] != "1":
                continue
            point = Point(*projection.to_local(float(row["lat"]), float(row["lon"])))
            if max(abs(point.x), abs(point.y)) > radius:
                continue
            key = hashlib.sha256(row["id"].encode()).hexdigest()[:16]
            portals.append(Entrance(key, row["id_fantoir"] or row["nom_voie"], int(row["numero"]), row["rep"], point))
            labels[key] = row["cad_parcelles"] if len(row["cad_parcelles"]) == 14 else None
    extent = box(-radius-45, -radius-45, radius+45, radius+45)
    parcels = {f["id"]: p for f, p in records(folder / f"{code}-parcelles.gz", projection, extent)}
    buildings = [poly for f, geom in records(folder / f"{code}-batiments.gz", projection, extent)
                 if f["properties"]["type"] == "01" for poly in shapely.get_parts(geom)
                 if poly.geom_type == "Polygon"]
    return portals, labels, parcels, buildings


def run(folder, code, scene):
    root = scene.parent.parent
    data = json.loads(scene.read_text())
    radius = data["options"]["radius"]
    proj = Projection(data["origin"]["lat"], data["origin"]["lon"])
    portals, labels, parcels, footprints = load(folder, code, proj, radius)
    links = link(portals, parcels, footprints)
    obstacles = shapely.STRtree(footprints)
    buildings = [f for f in parse_osm(json.loads((root/"ways.json").read_text()), proj) if f.kind == "building"]
    osm = shapely.STRtree([f.geom for f in buildings])
    cameras = []
    for split in ("train", "test"):
        available = search_panoramax(Fetcher(root/split, offline=True), proj,
                                     *proj.to_geo(-radius, -radius), *proj.to_geo(radius, radius))
        ids = {p["id"] for p in data["photos"]}
        selected = [p for p in available if p.id in ids] if split == "train" else thin(available, cell=4)
        if split == "test" and any(p.id in ids for p in available):
            raise ValueError("Hay cámaras de control en la entrada")
        cameras.append((shapely.STRtree([Point(c.x, c.y) for c in selected]), selected))
    for key, item in links.items():
        train, test = (sightline(item, links, footprints, obstacles, cams) or {} for cams in cameras)
        footprint = None
        if item.building is not None:
            polygon = footprints[item.building]
            overlaps = [i for i in osm.query(polygon, predicate="intersects")
                        if polygon.intersection(buildings[i].geom).area > .7 * polygon.union(buildings[i].geom).area]
            if len(overlaps) == 1:
                footprint = buildings[overlaps[0]].osm_id
        # Sólo en la evaluación se abre la clave BAN reservada.
        truth = labels[key]

        def result(value):
            if not value:
                return "-"
            if not truth:
                return "?"
            return "C" if value == truth else "D"

        yield dict(key=key, osm=footprint, truth_known=int(bool(truth)),
                   negative_pairs=len(parcels)-int(truth in parcels) if truth else "", baseline=result(item.nearest), parcel=result(item.parcel),
                   footprint=result(item.parcel if item.building is not None else None),
                   sequence=result(item.parcel if item.sequence else None),
                   projected=result(item.parcel if train else None), reason=item.reason,
                   source=train.get("url"), angle=train.get("offset_deg"), control=test.get("url"),
                   control_angle=test.get("offset_deg"), verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("code")
    parser.add_argument("scene", type=Path)
    rows = list(run(**vars(parser.parse_args())))
    if rows:
        writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
