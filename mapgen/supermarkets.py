"""Standalone retail halls. All coordinates and widths are local metres."""

import itertools

import numpy as np
import shapely
from shapely.geometry.polygon import orient
from shapely.ops import nearest_points

from .osm import parse_length


def applies(tags, area):
    building = tags.get("building")
    shop = tags.get("shop")
    if (
        building not in ("yes", "supermarket", "retail", "commercial", "shop", "department_store", "warehouse")
        or "building:part" in tags
    ):
        return False
    if building in ("yes", "commercial", "retail") and (parse_length(tags.get("building:levels")) or 1) > 3:
        return False  # shop on a mixed-use ground floor
    if shop == "mall" or tags.get("amenity") == "marketplace":
        return False
    if shop in ("supermarket", "hypermarket") or building == "supermarket":
        return area >= 180
    return area >= 1200 and (
        building == "department_store"
        or shop in ("department_store", "doityourself", "furniture", "wholesale", "electronics")
    )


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
        self.streets = {}
        for f in features:
            if f.kind == "road" and f.tags.get("name"):
                self.streets.setdefault(f.tags["name"].strip().casefold(), []).append(f.geom)
        self.lots = shapely.STRtree(
            [
                f.geom
                for f in features
                if f.tags.get("amenity") == "parking" and f.tags.get("access") != "private" and f.geom.area > 100
            ]
        )

    def entry_level(self, way_id, hf, default):
        """Avoid a suspended storefront on slopes with a single mapped access."""
        hits = self.by_way.get(way_id, ())
        for roles in (("main",), ("shop", "yes")):
            doors = [p for role, p in hits if role in roles]
            if len(doors) == 1:
                return float(hf.sample(*doors[0]))
            if doors:
                break
        return default

    def address_road(self, poly, tags):
        candidates = self.streets.get(tags.get("addr:street", "").strip().casefold(), ())
        nearby = (line for line in candidates if line.distance(poly) <= 35)
        closest = min(nearby, key=poly.centroid.distance, default=None)
        if closest is not None:
            return nearest_points(closest, poly.centroid)[0].coords[0]
        return None

    def parking(self, poly):
        i = self.lots.nearest(poly)
        if i is not None:
            lot = self.lots.geometries[i]
            if poly.distance(lot) < 22 and not lot.intersects(poly.centroid):
                return nearest_points(lot, poly.centroid)[0].coords[0]
        return None


def decorate(
    poly,
    ref,
    eave,
    tags,
    road=None,
    doors=(),
    parking=None,
    free=None,
    detailed=True,
    climate="",
    plain=True,
    night=False,
    address_road=None,
):
    from .iconic import DARK, STEEL, Pieces, quad
    from .layers import add_oriented_box

    pieces = Pieces()
    glass = pieces.glass if night else pieces.trim
    height = eave - ref
    variant = (
        "local" if poly.area < 750 else "parking" if parking is not None else "urban" if road is not None else "hall"
    )
    info = {
        "variant": variant,
        "accesses": [],
        "height_source": "tag"
        if any(parse_length(tags.get(k)) for k in ("height", "building:height"))
        else "levels_estimate"
        if parse_length(tags.get("building:levels"))
        else "area_estimate",
    }
    ring = np.asarray(orient(poly, 1).exterior.coords)
    walls = []
    for a, b in itertools.pairwise(ring):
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
            if mapped and distance > 0.35:
                continue
            if not mapped and target is not None and (target - centre) @ normal < 0:
                continue
            span = min(
                4 if role == "loading" else 2 if service else 7 if variant == "local" else 16,
                2 * min(t, length - t) - 0.18,
            )
            if span < 1.35 or any(np.linalg.norm(centre - p) < (span + w) / 2 for p, w in occupied):
                continue
            if free and not all(free(*(centre + normal * 0.3 + axis * x)) for x in (-span / 2, 0, span / 2)):
                continue
            candidates.append((distance, centre, axis, normal, span))
        if not candidates:
            return False
        _, centre, axis, normal, width = min(candidates, key=lambda c: c[0])
        occupied.append((centre, width))
        info["accesses"].append(
            {
                "source": role,
                "mapped": mapped,
                "xy": centre.round(3).tolist(),
                "facing": round(float(np.degrees(np.arctan2(*normal)) % 360), 1),
            }
        )

        def panel(mesh, offset, w, z0, z1, depth, colour):
            mid = centre + normal * depth + axis * offset
            a, b = mid - axis * w / 2, mid + axis * w / 2
            quad(mesh, [[*a, ref + z0], [*b, ref + z0], [*b, ref + z1], [*a, ref + z1]], colour)

        if service:
            h = min(height - 0.6, 3.9 if role == "loading" else 2.4)
            panel(pieces.solid, 0, width, 0, h, 0.055, DARK)
            panel(pieces.solid, 0, width - 0.26, 0, h - 0.14, 0.08, STEEL * 0.58)
            if detailed and role == "loading":
                for z in np.arange(0.45, h - 0.2, 0.45):
                    panel(pieces.trim, 0, width - 0.26, z, z + 0.035, 0.1, DARK)
            pieces.count(role + "_doors")
            return True

        if tags.get("mapgen:store:method") == "multiview":
            wall = facing_wall(poly, parse_length(tags.get("mapgen:store:front")) or 0)
            if (
                wall
                and abs((centre - wall[0]) @ wall[2]) < 0.1
                and 0 <= (centre - wall[0]) @ wall[1] <= wall[3]
                and wall[2] @ normal > 0.999
            ):
                # This mapped door will be built inside the measured frontage.
                pieces.count("entrances")
                return True
        h = min(2.65, height - 0.95)
        depth = min(width * 0.28, 2.6 if variant == "parking" else 0.85 if variant in ("local", "urban") else 1.6)
        if climate in ("arid_hot", "tropical_wet", "tropical_dry"):
            depth = min(width * 0.35, depth + 0.45)
        if free and not all(free(*(centre + normal * depth + axis * x)) for x in (-width / 2, 0, width / 2)):
            depth = 0.22
        panel(pieces.solid, 0, width, 0, h, 0.04, DARK)
        panel(glass, 0, width - 0.16, 0.08, h - 0.08, 0.07, np.array([0.26, 0.44, 0.50]))
        add_oriented_box(
            pieces.solid,
            centre + normal * depth / 2,
            axis,
            width / 2,
            depth / 2,
            ref + h,
            ref + h + 0.22,
            STEEL * 0.7,
            bottom=True,
        )
        if detailed:
            door = min(width - 0.2, 3.2)
            for x in (0, -door / 2, door / 2):
                panel(pieces.trim, x, 0.075, 0, h, 0.1, DARK)
            panel(pieces.trim, 0, width, h - 0.4, h - 0.32, 0.11, DARK)
            for side in (-1, 1):
                panel(pieces.trim, side * door / 4, door / 2, 1, 1.08, 0.12, STEEL)
                for x in np.arange(door / 2 + 1.6, width / 2 - 0.3, 1.6):
                    panel(pieces.trim, side * x, 0.08, 0, h, 0.1, DARK)
                if depth > 2:
                    add_oriented_box(
                        pieces.solid,
                        centre + normal * (depth - 0.24) + axis * side * (width / 2 - 0.25),
                        axis,
                        0.1,
                        0.1,
                        ref,
                        ref + h,
                        STEEL * 0.55,
                    )
        pieces.count("entrances")
        return True

    for role, point in sorted(doors, key=lambda item: ("main", "shop", "yes", "loading", "service").index(item[0])):
        key = role + "_doors" if role in ("loading", "service") else "entrances"
        if pieces.counts.get(key, 0) < 2:
            place(role, point)
    if not pieces.counts.get("entrances") and not (
        tags.get("mapgen:store:source") and facing_wall(poly, parse_length(tags.get("mapgen:store:front")) or 0)
    ):
        for role, target in (
            ("parking", parking),
            ("address_street", address_road),
            ("street", road),
            ("longest", None),
        ):
            if (target is not None or role == "longest") and place(role, target):
                break
    # Low plinth, coping and recessed panel joints. Keep fine geometry in the
    # non-colliding detail batch, with a fixed budget even on complex outlines.
    if occupied and detailed and plain and not tags.get("mapgen:store:source"):
        front = next((a for a in info["accesses"] if a["source"] not in ("loading", "service")), None)
        for a, axis, normal, length in sorted(walls, key=lambda wall: -wall[3])[:6]:
            if length < 6:
                continue

            def strip(mesh, left, right, z, top, depth, colour, a=a, axis=axis, normal=normal):
                p, q = a + axis * left + normal * depth, a + axis * right + normal * depth
                quad(mesh, [[*p, ref + z], [*q, ref + z], [*q, ref + top], [*p, ref + top]], colour)

            strip(pieces.trim, 0, length, 0, 0.38, 0.018, STEEL * 0.38)
            strip(pieces.trim, 0, length, height - 0.24, height, 0.018, STEEL * 0.44)
            bays = min(8, max(2, round(length / 5)))
            for i in range(1, bays):
                x = i * length / bays
                strip(pieces.trim, x - 0.028, x + 0.028, 0.38, height - 0.24, 0.015, STEEL * 0.62)
            if (
                variant in ("local", "urban")
                and front
                and len(occupied) == 1
                and abs((np.asarray(front["xy"]) - a) @ normal) < 0.01
            ):
                centre, width = occupied[0]
                at = (centre - a) @ axis
                if not 0 < at < length:
                    continue
                for left, right in (
                    (max(0.8, at - width / 2 - 10), at - width / 2 - 0.35),
                    (at + width / 2 + 0.35, min(length - 0.8, at + width / 2 + 10)),
                ):
                    if right - left < 2:
                        continue
                    strip(pieces.trim, left, right, 0.42, 2.66, 0.035, DARK)
                    for x in np.linspace(left, right, max(2, round((right - left) / 2) + 1))[:-1]:
                        step = (right - left) / max(1, round((right - left) / 2))
                        strip(glass, x + 0.06, x + step - 0.06, 0.54, 2.55, 0.05, np.array([0.22, 0.34, 0.39]))
    return pieces, info


def facing_wall(poly, bearing):
    """Exterior edge facing the observed azimuth. Prefer long exposed spans."""
    angle = np.radians(bearing)
    look = np.array([np.sin(angle), np.cos(angle)])
    walls = []
    for a, b in itertools.pairwise(np.array(orient(poly, 1).exterior.coords)):
        length = np.linalg.norm(b - a)
        if length < 5:
            continue
        axis = (b - a) / length
        normal = np.array([axis[1], -axis[0]])
        if look @ normal < 0.965:
            continue
        mid = (a + b) / 2
        score = length * 0.5 + (mid - np.array(poly.centroid.coords[0])) @ look + 80 * (look @ normal - 1)
        walls.append((score, (a, axis, normal, length)))
    return max(walls, key=lambda row: row[0])[1] if walls else None


def qualified_name(tags):
    """Use the mapped full name instead of a parent-chain mark when it has a qualifier."""
    brand = tags.get("brand", "").casefold().split()
    name = tags.get("name", "").casefold().split()
    return bool(
        brand
        and len(name) > len(brand)
        and any(name[i : i + len(brand)] == brand for i in range(len(name) - len(brand) + 1))
    )
