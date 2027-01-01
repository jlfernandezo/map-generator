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
import numpy as np

from mapgen.casas_portales import Entrance, link, sightline
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.osm import parse_osm
from mapgen.photos import search_panoramax, thin


def records(path, projection, extent):
    def local(coords):
        return np.column_stack(projection.to_local(coords[:, 1], coords[:, 0]))

    with gzip.open(path, "rt") as stream:
        for feature in json.load(stream)["features"]:
            if not feature.get("geometry"):
                continue
            geom = shape(feature["geometry"])
            if geom.is_empty or not geom.is_valid:
                continue
            geom = shapely.transform(geom, local)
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


def diagram(path, parcels, footprints, links, cameras, radius):
    """Solo para el informe. No se rasterizan las fotografías."""
    import matplotlib.pyplot as plt
    from shapely.plotting import patch_from_polygon

    fig, ax = plt.subplots(figsize=(6, 6.7))
    for group, color in ((parcels.values(), "#f7efdc"), (footprints, "#c0cbd0")):
        for poly in group:
            ax.add_patch(patch_from_polygon(poly, facecolor=color, edgecolor="#849394", lw=.48))
    for _, photos in cameras:
        for cam in photos:
            ax.scatter(cam.x, cam.y, s=4, c="#9c9fa9")
    tree = shapely.STRtree(footprints)
    for item in links.values():
        pt = item.entrance.point
        ax.scatter(pt.x, pt.y, s=14, c="#007064" if item.anchor else "#a83d12", zorder=4)
        for cams, color in zip(cameras, ("#0c58ac", "#bc2084")):
            view = sightline(item, links, footprints, tree, cams)
            if view:
                cam = next(c for c in cams[1] if c.id == view["camera"])
                for key in item.sequence:
                    a = links[key].anchor
                    ax.plot([cam.x, a.x], [cam.y, a.y], color=color, lw=1.6 if key == item.entrance.key else .65)
    ax.set(xlim=(-radius, radius), ylim=(-radius, radius), aspect="equal", xlabel="Este (m)", ylabel="Norte (m)")
    ax.set_title("Portales y vistas candidatas", loc="left", weight="bold")
    fig.tight_layout()
    fig.savefig(path, dpi=135)
    plt.close(fig)


def run(folder, code, scene, plot=None):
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
    if plot:
        diagram(plot, parcels, footprints, links, cameras, radius)
    for key, item in links.items():
        train, test = (sightline(item, links, footprints, obstacles, cams) or {} for cams in cameras)
        footprint = usage = None
        if item.building is not None:
            polygon = footprints[item.building]
            overlaps = [i for i in osm.query(polygon, predicate="intersects")
                        if polygon.intersection(buildings[i].geom).area > .7 * polygon.union(buildings[i].geom).area]
            if len(overlaps) == 1:
                footprint = buildings[overlaps[0]].osm_id
                usage = buildings[overlaps[0]].tags.get("building")
        # Sólo en la evaluación se abre la clave BAN reservada.
        truth = labels[key]

        def result(value):
            if not value:
                return "-"
            if not truth:
                return "?"
            return "C" if value == truth else "D"

        yield dict(key=key, osm=footprint, usage=usage, truth_known=int(bool(truth)),
                   negative_pairs=len(parcels)-int(truth in parcels) if truth else "", baseline=result(item.nearest), parcel=result(item.parcel),
                   footprint=result(item.parcel if item.building is not None else None),
                   estimate=result(item.parcel if item.building is not None else item.nearest),
                   sequence=result(item.parcel if item.sequence else None),
                   projected=result(item.parcel if train else None), reason=item.reason,
                   source=train.get("url"), angle=train.get("offset_deg"), control=test.get("url"),
                   control_angle=test.get("offset_deg"), verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("code")
    parser.add_argument("scene", type=Path)
    parser.add_argument("--plot", type=Path)
    rows = list(run(**vars(parser.parse_args())))
    if rows:
        writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
