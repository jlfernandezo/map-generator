"""Estimaciones locales para casas. No se modifican etiquetas ni se unen huellas."""
from collections import Counter
from dataclasses import dataclass
import math

import numpy as np
import shapely

from . import roofs
from .osm import parse_length

KINDS = {"house", "detached", "terrace", "semidetached_house", "bungalow"}
STREETS = {"residential", "living_street", "unclassified", "tertiary", "secondary", "primary", "pedestrian"}


@dataclass(frozen=True)
class Estimate:
    levels: int | None
    shape: str | None
    material: str | None
    orientation: str | None
    row: int | None  # semilla común de casas que comparten medianera

    def pitch(self, poly, tags, height, pitch):
        """Reservar espacio para los pisos en un volumen de altura estimada."""
        levels = self.levels or parse_length(tags.get("building:levels"))
        if not levels or any(k in tags for k in ("height", "building:height", "roof:height", "roof:levels", "roof:angle")):
            return pitch
        half_span = roofs.axes(poly, tags)[4]
        return min(pitch, math.degrees(math.atan2(max(0.5, height - levels * 2.7), half_span)))

    def roof(self, tags, default, seen):
        result = tags.copy()
        if result.get("roof:levels") == "0":
            # Sin pisos habitables no significa que la cumbrera mida cero.
            result.pop("roof:levels")
        if self.material and seen is None and not any(k in tags for k in ("roof:colour", "roof:color")):
            result.setdefault("roof:material", self.material)
        if self.shape:
            result.setdefault("roof:shape", self.shape)
        if self.orientation:
            if default in ("hipped", "gabled"):
                result.setdefault("roof:shape", "gabled")
            if "roof:direction" not in tags:
                result.setdefault("roof:orientation", self.orientation)
        return result


def _eligible(f):
    t = f.tags
    return (f.kind == "building" and t.get("building") in KINDS and f.geom.geom_type == "Polygon"
            and 20 <= f.geom.area <= 450 and (parse_length(t.get("building:levels")) or 0) <= 3
            and (parse_length(t.get("height") or t.get("building:height")) or 0) <= 13
            and not any(k in t for k in ("building:part", "shop", "amenity", "historic", "tourism", "office", "min_height")))


def _consensus(peers, key):
    votes = Counter(p.tags[key] for p in peers if p.tags.get(key))
    if votes:
        value, count = votes.most_common(1)[0]
        if count >= 3 and count >= 0.75 * votes.total():
            return value
    return None


def _orientation(poly, shared, roads):
    # La cumbrera cruza la medianera lateral. Descartar contactos de fondo,
    # esquinas, hileras escalonadas y frentes que miran en otra dirección.
    centre, long, short, a, b = roofs.axes(poly)
    if poly.interiors or poly.area < 0.72 * 4 * a * b:
        return None
    line = max(shapely.get_parts(shapely.line_merge(shared)), key=lambda g: g.length, default=None)
    if line is None or line.length < max(3, 1.1 * b):
        return None
    tangent = (np.array(line.coords[-1]) - line.coords[0]) / line.length
    if max(abs(tangent @ long), abs(tangent @ short)) < 0.96:
        return None
    if len(roads):
        point = shapely.Point(centre)
        road = roads.geometries[roads.nearest(point)]
        near = road.interpolate(road.project(point))
        direction = np.array(near.coords[0]) - centre
        distance = np.linalg.norm(direction)
        if distance < 40 and abs(direction @ tangent) < 0.78 * distance:
            return None
    return "across" if abs(tangent @ long) > 0.96 else "along"


def estimate(buildings, features):
    homes = sorted((f for f in buildings if _eligible(f)), key=lambda f: f.osm_id)
    if not homes:
        return {}
    tree = shapely.STRtree([f.geom for f in homes])
    roads = shapely.STRtree([f.geom for f in features if f.kind == "road" and f.geom.geom_type == "LineString"
                             and f.tags.get("highway") in STREETS and "tunnel" not in f.tags])
    areas = [f.geom.area for f in homes]
    links = [set() for _ in homes]
    axes, local = {}, {}
    for i, home in enumerate(homes):
        poly = home.geom
        peers = []
        touching = set(tree.query(poly, predicate="touches"))
        for j in sorted(tree.query(poly.centroid, predicate="dwithin", distance=65)):
            other = homes[j]
            if i == j or not 0.55 <= areas[i] / areas[j] <= 1 / 0.55:
                continue
            if home.tags["building"] == other.tags["building"]:
                peers.append(other)
            if j < i or "detached" in (home.tags["building"], other.tags["building"]) or j not in touching:
                continue
            shared = poly.exterior.intersection(other.geom.exterior)
            if shared.length < 3:
                continue
            left, right = (_orientation(p, shared, roads) for p in (poly, other.geom))
            if left and right and axes.get(i, left) == left and axes.get(j, right) == right:
                links[i].add(int(j))
                links[j].add(i)
                axes[i], axes[j] = left, right
        local[i] = tuple(_consensus(peers, key) for key in ("building:levels", "roof:shape", "roof:material"))

    results = {}
    for start in range(len(homes)):
        if id(homes[start]) in results:
            continue
        group, pending = set(), {start}
        while pending:
            i = pending.pop()
            group.add(i)
            pending.update(links[i] - group)
        seed = min(homes[i].osm_id for i in group) if len(group) > 1 else None
        for i in group:
            home = homes[i]
            count, shape, material = local[i]
            levels = None
            if not any(key in home.tags for key in ("height", "building:height", "building:levels")):
                if count in ("1", "2", "3"):
                    levels = int(count)
                elif seed is not None:
                    levels = 1 if home.tags["building"] == "bungalow" else 2
            results[id(home)] = Estimate(levels, shape if shape in ("flat", "gabled", "hipped") else None,
                                         material, axes.get(i), seed)
    return results


def gate_target(features):
    """Usar el acceso peatonal dibujado cuando une la casa al frente del lote."""
    paths = shapely.STRtree([f.geom for f in features if f.kind == "road" and f.geom.geom_type == "LineString"
                             and f.tags.get("highway") in ("footway", "path", "steps")
                             and f.tags.get("footway") not in ("sidewalk", "crossing")])

    def target(house, front):
        if not len(paths) or not front:
            return house.centroid
        candidates = paths.query(house, predicate="dwithin", distance=1.0)
        if not len(candidates):
            return house.centroid
        edge = shapely.union_all(front)
        options = []
        for index in candidates:
            path = paths.geometries[index]
            if min(house.distance(shapely.Point(path.coords[k])) for k in (0, -1)) > 1:
                continue
            for hit in shapely.get_parts(path.intersection(edge)):
                if hit.geom_type == "Point":
                    options.append(hit)
        return min(options, key=lambda p: (house.distance(p), p.x, p.y), default=house.centroid)

    return target


def height_with_roof(tags, estimate, height):
    """Los pisos bajo techo se suman solo si no hay altura total."""
    if "height" in tags or "building:height" in tags:
        return height
    from .layers import LEVEL_HEIGHT
    levels = parse_length(tags.get("building:levels")) or estimate.levels
    if not levels:
        return height
    roof = parse_length(tags.get("roof:height"))
    if roof is None:
        roof = (parse_length(tags.get("roof:levels")) or 0) * LEVEL_HEIGHT
    return levels * LEVEL_HEIGHT + max(.6, min(roof, 2 * LEVEL_HEIGHT))
