"""Standalone retail halls. All coordinates and widths are local metres."""

import numpy as np
import shapely
from shapely.geometry import Point
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points

from .osm import parse_length


def applies(tags, area):
    building = tags.get("building")
    shop = tags.get("shop")
    if building not in ("yes", "supermarket", "retail", "commercial", "shop", "department_store") or "building:part" in tags:
        return False
    if shop == "mall" or tags.get("amenity") == "marketplace":
        return False
    if shop in ("supermarket", "hypermarket") or building == "supermarket":
        return area >= 180
    return area >= 1200 and (building == "department_store" or shop in (
        "department_store", "doityourself", "furniture", "wholesale", "electronics"))


def estimated_height(tags, area):
    """Only called without an explicit height. Preserve upper storeys."""
    floors = parse_length(tags.get("building:levels")) or 1
    return (4.4 if area < 750 else 6.2 if area < 3500 else 8.4) + max(0, floors - 1) * 3.2


class Context:
    def __init__(self, osm, projection, features):
        # Only nodes on the way itself. Never borrow an entrance across a party wall.
        nodes = {}
        self.by_way = {}
        for el in osm["elements"]:
            tags = el.get("tags") or {}
            role = tags.get("entrance")
            if el["type"] != "node" or not role or "lat" not in el or "lon" not in el:
                continue
            if role in ("main", "shop", "yes") and tags.get("access") in ("no", "private", "delivery"):
                continue
            if role in ("main", "shop", "yes", "loading", "service"):
                nodes[el["id"]] = (role, projection.to_local(el["lat"], el["lon"]))
        if nodes:
            for el in osm["elements"]:
                if el["type"] == "way" and (el.get("tags") or {}).get("building"):
                    hits = [nodes[i] for i in dict.fromkeys(el.get("nodes", ())) if i in nodes]
                    if hits:
                        self.by_way[el["id"]] = hits
        self.lots = shapely.STRtree([f.geom for f in features if f.tags.get("amenity") == "parking"
                                    and f.tags.get("access") != "private" and f.geom.area > 100])

    def parking(self, poly):
        i = self.lots.nearest(poly)
        if i is not None:
            lot = self.lots.geometries[i]
            if poly.distance(lot) < 22 and not lot.intersects(poly.centroid):
                return nearest_points(lot, poly.centroid)[0].coords[0]
        return None


def decorate(poly, ref, eave, tags, road=None, doors=(), parking=None, free=None, detailed=True):
    from .iconic import DARK, STEEL, Pieces, quad
    from .layers import add_oriented_box

    pieces = Pieces()
    height = eave - ref
    variant = "local" if poly.area < 750 else "parking" if parking is not None else "urban" if road is not None else "hall"
    info = {"variant": variant, "accesses": [], "height_source": "tag" if any(
        parse_length(tags.get(k)) for k in ("height", "building:height")) else
        "levels_estimate" if parse_length(tags.get("building:levels")) else "area_estimate"}
    ring = np.asarray(orient(poly, 1).exterior.coords)
    walls = []
    for a, b in zip(ring, ring[1:]):
        length = np.linalg.norm(b - a)
        if length >= 1.65:
            axis = (b - a) / length
            walls.append((a, axis, np.array([axis[1], -axis[0]]), length))
    if not walls or height < 3:
        return pieces, info

    occupied = []

    def place(role, target):
        mapped = role in ("main", "shop", "yes", "loading", "service")
        service = role in ("loading", "service")
        candidates = []
        for a, axis, normal, length in walls:
            t = np.clip((np.asarray(target) - a) @ axis, 0, length) if mapped else length / 2
            centre = a + axis * t
            distance = np.linalg.norm(centre - target) if target is not None else -length
            if mapped and distance > .35:
                continue
            if not mapped and target is not None and (target - centre) @ normal < 0:
                continue
            span = min(4 if role == "loading" else 2 if service else 7 if variant == "local" else 16,
                       2 * min(t, length - t) - .18)
            if span < 1.35 or any(np.linalg.norm(centre - p) < (span + w) / 2 for p, w in occupied):
                continue
            if free and not all(free(*(centre + normal * .3 + axis * x)) for x in (-span/2, 0, span/2)):
                continue
            candidates.append((distance, centre, axis, normal, span))
        if not candidates:
            return False
        _, centre, axis, normal, width = min(candidates, key=lambda c: c[0])
        occupied.append((centre, width))
        info["accesses"].append({"source": role, "mapped": mapped, "xy": centre.round(3).tolist(),
                                 "facing": round(float(np.degrees(np.arctan2(*normal)) % 360), 1)})

        def panel(mesh, offset, w, z0, z1, depth, colour):
            mid = centre + normal * depth + axis * offset
            a, b = mid - axis*w/2, mid + axis*w/2
            quad(mesh, [[*a, ref+z0], [*b, ref+z0], [*b, ref+z1], [*a, ref+z1]], colour)

        if service:
            h = min(height - .6, 3.9 if role == "loading" else 2.4)
            panel(pieces.solid, 0, width, 0, h, .055, DARK)
            panel(pieces.solid, 0, width-.26, 0, h-.14, .08, STEEL*.58)
            if detailed and role == "loading":
                for z in np.arange(.45, h-.2, .45):
                    panel(pieces.solid, 0, width-.26, z, z+.035, .1, DARK)
            pieces.count(role + "_doors")
            return True

        h = min(2.65, height - .95)
        depth = min(width*.28, 2.6 if variant == "parking" else .85 if variant in ("local", "urban") else 1.6)
        if free and not all(free(*(centre + normal*depth + axis*x)) for x in (-width/2, 0, width/2)):
            depth = .22
        panel(pieces.solid, 0, width, 0, h, .04, DARK)
        panel(pieces.glass, 0, width-.16, .08, h-.08, .07, np.array([.26, .44, .50]))
        add_oriented_box(pieces.solid, centre + normal*depth/2, axis, width/2, depth/2,
                         ref+h, ref+h+.22, STEEL*.7, bottom=True)
        if detailed:
            door = min(width-.2, 3.2)
            for x in (0, -door/2, door/2):
                panel(pieces.solid, x, .075, 0, h, .1, DARK)
            panel(pieces.solid, 0, width, h-.4, h-.32, .11, DARK)
            for side in (-1, 1):
                panel(pieces.solid, side*door/4, door/2, 1, 1.08, .12, STEEL)
                for x in np.arange(door/2+1.6, width/2-.3, 1.6):
                    panel(pieces.solid, side*x, .08, 0, h, .1, DARK)
                if depth > 2:
                    add_oriented_box(pieces.solid, centre + normal*(depth-.24) + axis*side*(width/2-.25),
                                     axis, .1, .1, ref, ref+h, STEEL*.55)
        pieces.count("entrances")
        return True

    for role, point in sorted(doors, key=lambda item: ("main", "shop", "yes", "loading", "service").index(item[0])):
        key = role + "_doors" if role in ("loading", "service") else "entrances"
        if pieces.counts.get(key, 0) < 2:
            place(role, point)
    if not pieces.counts.get("entrances"):
        for role, target in (("parking", parking), ("street", road), ("longest", None)):
            if (target is not None or role == "longest") and place(role, target):
                break
    return pieces, info
