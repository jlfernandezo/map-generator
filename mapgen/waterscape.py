"""Acabado del agua. La topografía y los niveles los resuelve water.py."""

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
    docks = unary_union(
        [*yards, *(f.geom for f in features if f.tags.get("leisure") == "marina" or f.tags.get("water") == "dock")]
    ).buffer(165)
    canals = unary_union(
        [f.geom for f in features if f.tags.get("waterway") == "canal" or f.tags.get("water") == "canal"]
    ).buffer(2)
    beaches = unary_union([f.geom for f in features if f.tags.get("natural") == "beach"]).buffer(35)
    for body in bodies:
        geom = body["geom"]
        if body["kind"] == "flowing":
            yield "WaterCanal" if canals.intersects(geom.representative_point()) else "WaterRiver", body
            continue
        for name, mask in (("WaterPort", docks), ("WaterCoast", beaches), ("WaterCanal", canals)):
            if not mask.is_empty and geom.intersects(mask):
                part = geom.intersection(mask)
                if part.area > 0:
                    yield name, dict(body, geom=part)
                    geom = geom.difference(mask)
        if geom.area > 0:
            yield "WaterSea" if body["kind"] == "sea" else "WaterLake", dict(body, geom=geom)
