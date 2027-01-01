"""Acabado del agua. La topografía y los niveles los resuelve water.py."""

import numpy as np
import shapely
from shapely.ops import unary_union

RENDER_OFFSET = 0.12  # render only, never add to hydrological levels or vessel drafts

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


def wave_spacing(bodies, visual):
    """Budget the interior grid across the entire export, before splitting tiles."""
    if visual not in ("high", "ultra"):
        return None
    area = sum(b["geom"].area for b in bodies if "level" in b)
    spacing = max(2.5 if visual == "ultra" else 3.5, np.sqrt(area / 50000))
    # Do not undersample crests on large exports. Retain the old normal maps.
    return spacing if spacing <= 4.0 else None


def append_waves(target, mesh, geom, visual):
    """UV2 carries shore attenuation and quality. Keep static positions and UV0."""
    pos, normal, uv, color, indices = mesh.arrays()
    # Measure before tile partitioning. Holes and shared material edges must
    # remain fixed even when the two sides use different spectra.
    xy, inverse = np.unique(pos[:, :2], axis=0, return_inverse=True)
    distance = shapely.distance(shapely.points(xy), geom.boundary)
    t = np.clip((distance - 0.02) / 10.0, 0, 1)
    mask = (t * t * (3 - 2 * t))[inverse.ravel()]
    quality = np.full(len(pos), 1.0 if visual == "ultra" else 0.5)
    target.add(pos, normal, indices, np.column_stack([uv, mask, quality]), color)


def distant_mesh(mesh):
    """Remove interior wave vertices from flat, uniformly tinted far-tile patches.

    Retain every boundary vertex (including islands and neighboring tiles).
    Never flatten a reach with a slope, resample a coast or bridge disconnected pools.
    """
    from .gltf import MeshBuilder

    if mesh.empty:
        return mesh
    pos, normal, uv, color, indices = mesh.arrays()
    if uv.shape[1] != 4:
        return mesh
    tris = indices.reshape(-1, 3)
    core = (uv[tris, 2] == 1).all(axis=1) & (np.ptp(color[tris], axis=1) == 0).all(axis=1)
    selected = tris[core]
    if len(selected) >= 16 and np.ptp(pos[selected, 2]) == 0:
        xy = pos[selected, :2].astype(float)
        try:
            patch = shapely.coverage_union_all(shapely.polygons(xy))
            if patch.is_valid:
                parts = shapely.constrained_delaunay_triangles(patch)
                points = shapely.get_coordinates(shapely.orient_polygons(parts)).reshape(-1, 4, 2)[:, :3]
                if 0 < len(points) < len(selected):
                    lookup = {tuple(pos[i, :2]): i for i in np.unique(selected)}
                    replacement = np.array([lookup[tuple(p)] for p in points.reshape(-1, 2)])
                    indices = np.concatenate([tris[~core].ravel(), replacement])
        except (shapely.errors.GEOSException, KeyError):
            # A numeric sliver or an inserted point must not punch a hole in the tile.
            pass
    keep, local = np.unique(indices, return_inverse=True)
    far = MeshBuilder()
    far.add(pos[keep], normal[keep], local.ravel(), uv[keep, :2], color[keep])
    return far
