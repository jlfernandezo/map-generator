"""Ajuste visual de apoyos OSM a la vereda ya construida. No modifica el mapa de origen."""
from __future__ import annotations

import math

import shapely
from shapely.geometry import LineString, Point

from . import luminaires, overhead, power


def align(data, streets, features, footprints, tracks, area, rules, furniture):
    """Devuelve estadísticas y adapta las filas antes de crear luces, instancias y colisiones.

    Un eje y una huella tienen incertidumbres distintas. Solo se corrige una posición que
    chocaría con la calzada o el muro y solo en la misma acera. Si el punto cae sobre
    el eje, se prueban ambos lados. Nunca cambiar una torre ni prolongar una línea.
    """
    roads = [w for w in streets.ways if w.kind == "road" and w.line.length > 1
             and w.feature.tags.get("bridge") in (None, "no") and w.feature.tags.get("tunnel") in (None, "no")]
    if not data.poles or not roads:
        return {}
    road_tree = shapely.STRtree([w.line for w in roads])
    obstacles = shapely.STRtree([*footprints, *(f.geom for f in features if f.kind in ("tree", "bus_stop")
                                               or f.tags.get("service") == "driveway")])
    lamps = streets.props.setdefault("lamps", []) if furniture else []
    lamp_tree = shapely.STRtree([Point(*row[:2]) for row in lamps])
    known = shapely.STRtree([f.geom for f in features if f.kind == "street_lamp"])
    moved = {}
    adjusted = []
    mounted = set()
    rule = rules["overhead_lines"]
    height = luminaires.heights(rules)["bracket"]
    carriage = streets.carriage
    if carriage is not None:
        shapely.prepare(carriage)

    def free(p):
        return (area.contains(p) and not (carriage is not None and carriage.intersects(p))
                and not len(obstacles.query(p, predicate="dwithin", distance=0.27))
                and not (tracks is not None and len(tracks.query(p, predicate="dwithin", distance=4.0))))

    def fit(origin, way, s, sides):
        if free(origin):
            return origin
        candidates = []
        for side in sides:
            for shift in (0, 1, -1, 2, -2):
                station = min(max(0.0, s + shift), way.line.length)
                c = way.line.interpolate(station)
                dx, dy = overhead._direction(way.line, station)
                reach = side * (way.edge(side) + 0.42)
                p = Point(c.x - dy * reach, c.y + dx * reach)
                if origin.distance(p) <= 5.5 and free(p):
                    candidates.append(p)
        return min(candidates, key=origin.distance, default=origin)

    for origin, kind, tags in data.poles:
        if kind != "pole" or not area.contains(origin):
            adjusted.append((origin, kind, tags))
            continue
        way = roads[int(road_tree.nearest(origin))]
        s = way.line.project(origin)
        c = way.line.interpolate(s)
        dx, dy = overhead._direction(way.line, s)
        cross = (origin.y - c.y) * dx - (origin.x - c.x) * dy
        if abs(cross) <= 0.6:
            sides = (1, -1)
        else:
            sides = (1,) if cross > 0 else (-1,)
        if origin.distance(c) > way.edge(sides[0]) + 3.0:
            adjusted.append((origin, kind, tags))
            continue
        point = fit(origin, way, s, sides)
        if point != origin:
            moved[origin.coords[0]] = point.coords[0]
        centre = way.line.interpolate(way.line.project(point))
        yaw = math.atan2(centre.y - point.y, centre.x - point.x)
        adjusted.append((point, kind, {**tags, "_street_yaw": yaw}))
        if not furniture or not rule.get("lamps_on_poles", True) or not free(point):
            continue
        explicit = tags.get("highway") == "street_lamp"
        possible = []
        # El mismo nodo OSM puede figurar también en el inventario de faroles.
        # Buscarlo en sus coordenadas originales aunque se haya corregido el pie.
        same_node = lamp_tree.query(origin, predicate="dwithin", distance=0.05) if explicit else ()
        for index in same_node:
            if index not in mounted:
                possible.append((-1.0, int(index)))
        for index in lamp_tree.query(point, predicate="dwithin", distance=rule["lamp_snap"]):
            row = lamps[index]
            if index in mounted or row[3] not in luminaires.MOUNTABLE:
                continue
            other = Point(*row[:2])
            distance = other.distance(point)
            if distance > 0.6 and (rule.get("observed_only") or len(known.query(other, predicate="dwithin", distance=0.1))):
                continue
            if distance > 0.6 and (math.cos(yaw - row[2]) < 0.85 or
                                   (carriage is not None and carriage.intersects(LineString([point, other])))):
                continue
            possible.append((distance, int(index)))
        pole_h = power._number(tags.get("height")) or power.CLASSES["distribution"][0]
        h = min(power._number(tags.get("mapgen:lamp_height")) or height, pole_h - 1.1)
        if h < 4.0:
            continue
        if possible:
            _, idx = min(possible)
            lamps[idx] = (point.x, point.y, yaw, "bracket", h, *lamps[idx][5:])
            mounted.add(idx)
        elif explicit and len(lamps) < rules["lamps"]["max"]:
            mounted.add(len(lamps))
            lamps.append((point.x, point.y, yaw, "bracket", h, None))
    data.poles = adjusted
    if moved:
        data.lines = [(kind, LineString([moved.get(p, p) for p in line.coords]), tags) for kind, line, tags in data.lines]
    return {"power_curb_adjustments": len(moved), "power_shared_lamps": len(mounted)}
