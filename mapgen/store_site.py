"""Near-only details for shop approaches, sharing street and parking geometry."""

import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from . import layers, streetlife
from .store_front import ALLOY, DARK, IVORY

YELLOW = (0.92, 0.56, 0.035)


def shelter(mesh, xy, axis, ground):
    """Two runs of nested carts in a single parking bay."""
    normal = np.array([-axis[1], axis[0]])
    z = float(np.asarray(ground(*xy)).item())

    def pt(x, y):
        return xy + axis * x + normal * y

    def box(x, y, w, d, base, h, col):
        layers.add_oriented_box(mesh, pt(x, y), axis, w / 2, d / 2, z + base, z + base + h, col, bottom=True)

    for x in (-2, 0, 2):
        for y in (-1, 1):
            box(x, y, 0.069, 0.069, -0.24, 2.57, ALLOY)
    for y in (-1, 1):
        box(0, y, 4.35, 0.11, 2.21, 0.14, DARK)
        box(0, y, 4.14, 0.055, 0.52, 0.075, ALLOY)
    for x in np.linspace(-1.9, 1.9, 5):
        box(x, 0, 0.043, 2.16, 2.3, 0.08, ALLOY)
    box(0, 0, 4.3, 2.14, 2.24, 0.055, (0.12, 0.26, 0.3))
    for side in (-1, 1):
        y = side * 0.43
        for i in range(5):
            x = -1.45 + i * 0.49
            for sy in (-0.25, 0.25):
                box(x, y + sy, 0.78, 0.027, 0.73, 0.04, ALLOY)
                box(x + 0.37, y + sy, 0.032, 0.032, 0.13, 0.82, ALLOY)
                box(x, y + sy, 0.78, 0.024, 0.34, 0.032, ALLOY)
                box(x + 0.35, y + sy, 0.135, 0.055, 0.01, 0.15, DARK)
            box(x + 0.37, y, 0.05, 0.58, 0.93, 0.05, (0.035, 0.15, 0.41))
            box(x, y, 0.76, 0.49, 0.36, 0.04, ALLOY)
            for h in (0.45, 0.55, 0.65):
                box(x + 0.32, y, 0.025, 0.49, h, 0.018, ALLOY)


def rectangle(c, u, v, w, d):
    return Polygon([c + u * x + v * y for x, y in [(-w, -d), (w, -d), (w, d), (-w, d)]])


def build(made, records, features, area, hf, ground, built, streets):
    """Clip pavement to usable frontage. Reserve approaches before car scattering."""
    stores = [r for r in records if r.get("retail_access") and not r.get("skip")]
    if not stores:
        return None
    lots = [
        f
        for f in features
        if f.tags.get("amenity") == "parking"
        and f.geom.geom_type == "Polygon"
        and f.geom.area > 100
        and not f.tags.get("building")
        and f.tags.get("parking") not in ("multi-storey", "underground")
        and f.tags.get("access") != "private"
    ]
    tree = shapely.STRtree([lot.geom for lot in lots])
    parcels = shapely.STRtree(
        [f.geom for f in features if f.tags.get("landuse") == "retail" and f.geom.geom_type == "Polygon"]
    )
    aisles = streetlife.parking_aisles(features)
    reserved = []
    objects = made["objects"]
    masks = [built, made.get("keep_out")]
    if streets:
        masks.extend([streets.carriage, streets.decks, streets.paths, streets.sidewalks])
    excluded = unary_union([g for g in masks if g is not None])
    for rec in stores:
        poly = rec["poly"]
        tags = rec["feat"].tags
        info = rec["retail_access"]
        local = info["site"] = {"pavement": "estimated", "carts": "unknown", "loading": "unknown"}
        zones = parcels.query(poly.representative_point(), predicate="within")
        zone = min((parcels.geometries[i] for i in zones), key=lambda a: a.area, default=area)
        local["parcel"] = "retail_landuse" if len(zones) else "unknown"
        for entry in info["accesses"]:
            point = np.array(entry["xy"])
            if not area.contains(Point(point)):
                continue
            angle = math.radians(entry["facing"])
            n = np.array([math.sin(angle), math.cos(angle)])
            u = np.array([-n[1], n[0]])

            def at(x, y, point=point, u=u, n=n):
                return point + u * x + n * y

            def pad(shape, tint, lift=0.083):
                layers.drape(objects, shape, hf, area.bounds, 1.6, lift, 2.0, list(tint))

            if entry["source"] == "service":
                continue
            if entry["source"] == "loading":
                local["loading"] = "mapped"
                apron = (
                    rectangle(at(0, 2.9), u, n, 2.4, 2.88).intersection(area).intersection(zone).difference(excluded)
                )
                reserved.append(apron)
                for x in (-2.15, 2.15):
                    pad(rectangle(at(x, 2.85), u, n, 0.08, 2.6).intersection(apron), YELLOW, 0.128)
                continue
            indices = tree.query(Point(point), predicate="dwithin", distance=18)
            lot = min(
                (
                    lots[i]
                    for i in indices
                    if lots[i].geom.intersects(LineString([point, at(0, 22)]))
                    and (not len(zones) or zone.intersects(lots[i].geom.representative_point()))
                ),
                key=lambda f: f.geom.distance(Point(point)),
                default=None,
            )
            paving = rectangle(at(0, 1.18), u, n, 6.8, 1.17).intersection(area).intersection(zone).difference(excluded)
            if paving.area > 1:
                pad(paving, (0.43, 0.418, 0.375))
                for x in np.arange(-6, 7, 1.5):
                    pad(rectangle(at(x, 1.15), u, n, 0.016, 1.2).intersection(paving), (0.21, 0.2, 0.18), 0.099)
                pad(rectangle(at(0, 0.65), u, n, 1.68, 0.38).intersection(paving), DARK, 0.104)
            passage = rectangle(at(0, 4.4), u, n, 1.8, 4.4).intersection(area).intersection(zone)
            reserved.append(passage)
            if lot is None:
                continue
            local["parking_osm_id"] = lot.osm_id
            usable = lot.geom.intersection(zone).intersection(area).difference(excluded)
            for side in (-1, 1):
                pos = at(side * 2.24, 1.84)
                if not paving.contains(Point(pos).buffer(0.16)):
                    continue
                z = float(np.asarray(ground(*pos)).item())
                layers.add_cylinder(objects, pos, 0.105, z, z + 0.88, DARK, 8)
                layers.add_cylinder(objects, pos, 0.109, z + 0.68, z + 0.78, YELLOW, 8)
            for y in np.arange(2.8, 9, 0.74):
                pad(rectangle(at(0, y), u, n, 1.25, 0.17).intersection(usable), IVORY, 0.132)
            if tags.get("mapgen:store:carts") != "covered" or local["carts"] != "unknown":
                continue
            options = []
            for x, y, yaw in streetlife.lot_spots(lot.geom, aisles=aisles):
                pos = np.array([x, y])
                v = np.array([math.cos(yaw), math.sin(yaw)])
                shape = rectangle(pos, v, np.array([-v[1], v[0]]), 2.22, 1.12)
                if (
                    np.linalg.norm(pos - point) > 16
                    or (pos - point) @ n < 1
                    or not usable.contains(shape)
                    or any(shape.intersects(g) for g in reserved)
                ):
                    continue
                corners = np.asarray(shape.exterior.coords)
                if np.ptp(ground(corners[:, 0], corners[:, 1])) > 0.42:
                    continue
                options.append((np.linalg.norm(pos - at(-5, 6)), pos, v, shape))
            if options:
                _, pos, v, shape = min(options, key=lambda item: item[0])
                shelter(objects, pos, v, ground)
                reserved.append(shape)
                local.update(carts="observed_position_estimated", shelter_xy=pos.round(2).tolist())
    return unary_union(reserved) if reserved else None
