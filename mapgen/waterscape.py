"""Acabado del agua. La topografía y los niveles los resuelve water.py."""

import numpy as np
import shapely
from shapely.ops import unary_union

# Color lineal, rugosidad, tamaño de repetición en metros, intensidad del relieve.
SURFACES = {
    "Water": ((0.03, 0.07, 0.075), 0.12, 8.0, 0.45),
    "WaterSea": ((0.009, 0.043, 0.074), 0.15, 28.0, 0.85),
    "WaterPort": ((0.017, 0.063, 0.068), 0.19, 11.0, 0.47),
    "WaterLake": ((0.022, 0.082, 0.092), 0.11, 16.0, 0.34),
    "WaterRiver": ((0.066, 0.089, 0.063), 0.25, 9.0, 0.62),
    "WaterCanal": ((0.032, 0.063, 0.049), 0.21, 7.0, 0.32),
    "WaterCoast": ((0.026, 0.126, 0.135), 0.18, 15.0, 0.62),
}


def surfaces(bodies, features, yards, enhanced):
    if not enhanced:
        for body in bodies:
            yield "Water", body
        return
    ports, beaches, canals, walls = [], [], [], []
    for f in features:
        tags, g = f.tags, f.geom
        if tags.get("man_made") == "breakwater" or tags.get("seamark:type") == "breakwater":
            walls.append(g)
        elif (tags.get("harbour") == "yes" or tags.get("landuse") in ("harbour", "port")
              or tags.get("seamark:type") in ("harbour", "harbour_basin", "marina")
              or tags.get("leisure") == "marina" or tags.get("water") == "dock"):
            ports.append(g)
        elif tags.get("natural") == "beach":
            beaches.append(g.buffer(np.clip(g.length * (0.06 if g.area else 0.12), 5, 105)))
        elif tags.get("waterway") == "canal" or tags.get("water") == "canal":
            canals.append(g if g.area else g.buffer(np.clip(g.length * 0.015, 1, 8)))
    coast, canal = unary_union(beaches), unary_union(canals)
    barrier = unary_union(walls).buffer(1.0)
    for body in bodies:
        geom = body["geom"]
        if body["kind"] == "flowing":
            yield "WaterCanal" if canal.intersects(geom.representative_point()) else "WaterRiver", body
            continue
        # Una dársena cartografiada manda. Solo extrapolar desde polígonos de tierra.
        mapped = [p for p in ports if p.area and geom.intersection(p).area > 0.2 * p.area]
        docks = list(mapped)
        for p in [*yards, *ports]:
            if p in mapped or any(m.distance(p) < 10 for m in mapped):
                continue
            radius = np.clip(0.48 * np.sqrt(p.area), 8, 420)
            zone = p.buffer(radius)
            if not barrier.is_empty and zone.intersects(barrier):
                # Conservar solo el lado del rompeolas conectado al patio.
                zone = unary_union([g for g in shapely.get_parts(zone.difference(barrier)) if g.intersects(p)])
            docks.append(zone)
        parts = []
        for name, mask in (("WaterPort", unary_union(docks)), ("WaterCoast", coast), ("WaterCanal", canal)):
            if not mask.is_empty and geom.intersects(mask):
                part = geom.intersection(mask)
                if part.area > 0:
                    parts.append((name, part))
                    geom = geom.difference(mask)
        if geom.area > 0:
            parts.append(("WaterSea" if body["kind"] == "sea" else "WaterLake", geom))
        for name, part in parts:
            result = dict(body, geom=part)
            if len(parts) > 1 and "level" in body:
                result["others"] = unary_union([g for k, g in parts if k != name])
            yield name, result


# El mismo color, normal y fase a ambos lados. Una banda interior permite
# interpolar hasta el tono propio sin duplicar ni superponer planos de agua.
TINT = np.array([0.1, 0.16, 0.16])
BAND = 14.0


def strips(body):
    g = body["geom"]
    if "others" not in body:
        return [g]
    near = body["others"].buffer(BAND, quad_segs=4)
    return [g.intersection(near), g.difference(near)]


def gradient(name, body, xy):
    distance = shapely.distance(shapely.points(xy), body["others"])
    t = np.clip(distance / BAND, 0, 1)[:, None]
    rgb = np.asarray(SURFACES[name][0])
    return (t * rgb + (1 - t) * SURFACES["Water"][0]) / TINT
