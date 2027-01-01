"""Enlace local en metros. Ninguna referencia de control forma parte de los predictores."""
from collections import defaultdict
from dataclasses import dataclass
from math import degrees

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import nearest_points


@dataclass(frozen=True)
class Entrance:
    key: str
    street: str
    number: int
    suffix: str
    point: Point


@dataclass
class Link:
    entrance: Entrance
    nearest: str | None = None
    parcel: str | None = None
    building: int | None = None
    anchor: Point | None = None
    sequence: tuple = ()
    reason: str = "outside_or_shared_boundary"


def link(entrances, parcels, footprints):
    """Identificar una única huella dominante dentro del lote sin consultar la dirección catastral."""
    keys = list(parcels)
    lots = shapely.STRtree(list(parcels.values()))
    buildings = shapely.STRtree(footprints)
    owners, inside = {}, defaultdict(list)
    for i, poly in enumerate(footprints):
        if poly.area <= 0:
            continue
        candidates = [keys[j] for j in lots.query(poly, predicate="intersects")
                      if poly.intersection(lots.geometries[j]).area > .8 * poly.area]
        if len(candidates) == 1:
            owners[i] = candidates[0]
            inside[candidates[0]].append(i)

    results = {}
    streets = defaultdict(list)
    for entry in entrances:
        if entry.key in results:
            raise ValueError("Identificador de entrada repetido")
        item = results[entry.key] = Link(entry)
        streets[entry.street, entry.number % 2].append(item)
        if len(buildings):
            item.nearest = owners.get(buildings.nearest(entry.point))
        hits = lots.query(entry.point, predicate="covered_by")
        if len(hits) != 1:
            continue
        item.parcel = keys[hits[0]]
        options = sorted((entry.point.distance(footprints[i]), i) for i in inside[item.parcel])
        if not options or (len(options) > 1 and options[1][0]-options[0][0] < 1):
            item.reason = "missing_or_ambiguous_footprint"
            continue
        distance, i = options[0]
        if distance > 25:
            item.reason = "remote_footprint"
            continue
        item.building = i
        item.anchor = nearest_points(entry.point, footprints[i].exterior)[1]
        item.reason = "no_ordered_triplet"

    for (street, _), side in streets.items():
        if not street:
            continue
        side.sort(key=lambda r: (r.entrance.number, r.entrance.suffix))
        for left, middle, right in zip(side, side[1:], side[2:]):
            trio = (left, middle, right)
            if any(t.anchor is None for t in trio) or len({t.parcel for t in trio}) != 3:
                continue
            if not left.entrance.number < middle.entrance.number < right.entrance.number:
                continue
            a, b, c = [np.asarray(t.anchor.coords[0]) for t in trio]
            u, v = b-a, c-b
            if not 0 < np.linalg.norm(u) <= 35 or not 0 < np.linalg.norm(v) <= 35:
                continue
            if u @ v < .7 * np.linalg.norm(u) * np.linalg.norm(v):
                continue
            # Los portales y los centroides deben seguir el mismo orden.
            direction = c-a
            if any(not np.all(np.diff(np.array([p.coords[0] for p in points]) @ direction) > 0)
                   for points in ([t.entrance.point for t in trio],
                                  [footprints[t.building].centroid for t in trio])):
                continue
            middle.sequence = tuple(t.entrance.key for t in trio)
            middle.reason = "ordered_triplet"
    return results


def sightline(item, links, footprints, obstacles, cameras):
    """Cámara candidata y azimut desde el centro de la esfera. Sin afirmar identidad visual."""
    if not item.sequence:
        return None
    trio = [links[k] for k in item.sequence]
    points = np.array([t.anchor.coords[0] for t in trio])
    axis = points[2] - points[0]
    axis /= np.linalg.norm(axis)
    tree, photos = cameras
    choices = []
    for k in tree.query(item.anchor, predicate="dwithin", distance=30):
        cam = photos[k]
        if cam.fov < 359:
            continue
        eye = np.array([cam.x, cam.y])
        rays = points-eye
        distance = np.linalg.norm(rays[1])
        if distance < 3 or abs(rays[1] @ axis) > .7*distance:
            continue
        # Desenrollar los ángulos también cuando el frente cruza el norte.
        angles = np.unwrap(np.arctan2(rays[:, 0], rays[:, 1]))
        steps = np.diff(angles)
        if steps[0]*steps[1] <= 0 or np.ptp(angles) >= np.pi:
            continue
        for t, ray in zip(trio, rays):
            line = LineString([eye, eye + ray*.999])
            if len(obstacles.query(line, predicate="intersects")):
                break
            # El rayo tiene que llegar por fuera, no atravesar la casa por detrás.
            if footprints[t.building].contains(Point(eye + ray*.999)):
                break
        else:
            offset = (degrees(angles[1])-cam.heading+180) % 360-180
            choices.append((abs(rays[1] @ axis)/distance, cam.id, offset, cam.page_url))
    if not choices:
        return None
    _, photo_id, offset, url = min(choices)
    return dict(camera=photo_id, offset_deg=round(offset, 2), url=url, verified=False)
