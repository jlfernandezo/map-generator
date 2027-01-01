"""Geometría de hitos a partir de partes acotadas y equipamiento cartografiado."""

import numpy as np
import shapely

from . import iconic, layers, props
from .osm import parse_length


def masonry(features, kept, wings=(), registered=()):
    """Asociar solo partes con cotas a monumentos cuyo contorno ya sustituyeron."""
    retained = {id(f) for f in kept}
    shells = [
        f
        for f in features
        if f.kind == "building"
        and id(f) not in retained
        and (
            id(f) in wings
            or id(f) in registered
            or iconic.is_arch(f.tags)
            or (f.tags.get("historic") == "monument" and f.tags.get("building") in ("gate", "monument", "yes"))
        )
    ]
    if not shells:
        return {}
    tree = shapely.STRtree([f.geom for f in shells])
    result = {}
    for part in kept:
        t = part.tags
        if part.kind != "building_part" or any(k in t for k in ("shop", "amenity", "office", "mapgen:volume")):
            continue
        high = parse_length(t.get("height") or t.get("building:height"))
        low = parse_length(t.get("min_height")) if "min_height" in t else 0
        if low is None:
            continue
        if not high or not 0 <= low < high <= 500 or ("building:min_level" in t and "min_height" not in t):
            continue
        # A hollow ledge surrounds the wall, so its representative point may be outside it.
        surrounds = low > 2 and high - low <= 1.5 and len(part.geom.interiors) == 1 and bool(registered)
        inside = shapely.Polygon(part.geom.interiors[0]) if surrounds else None
        point = inside.representative_point() if surrounds else part.geom.representative_point()
        candidates = [
            shells[i]
            for i in tree.query(point, predicate="within")
            if shells[i].geom.buffer(0.5).covers(part.geom)
            or (
                id(shells[i]) in registered
                and low > 2
                and high - low <= 1.5
                and shells[i].geom.hausdorff_distance(part.geom) <= 1.5
                and (
                    inside.symmetric_difference(shells[i].geom).area < 0.03 * shells[i].geom.area
                    if surrounds
                    else shells[i].geom.intersection(part.geom).area > 0.85 * shells[i].geom.area
                )
            )
        ]
        if len(candidates) == 1:
            result[id(part)] = (candidates[0], low, high)
    return result


def spans(features, parts):
    """Resolve a central bay from two opposing supports, even when wider than deep."""
    groups = {}
    for f in features:
        if id(f) in parts:
            owner, low, high = parts[id(f)]
            if owner.tags.get("building") == "triumphal_arch":
                groups.setdefault(id(owner), []).append((f, low, high))
    result = {}
    for group in groups.values():
        for f, low, high in group:
            if low < 4 or high - low < 0.5 or f.geom.interiors:
                continue
            shell = parts[id(f)][0]
            centre, across, along, a, b = layers._rectangle_axes(shell.geom)
            if a < 1.25 * b:
                continue
            central = f.geom.contains(shell.geom.centroid)
            if not central:
                along, across, a, b = across, along, b, a
            vertices = np.asarray(f.geom.exterior.coords)
            span = np.ptp(vertices @ across) / 2
            depth = np.ptp(vertices @ along) / 2
            if (
                not 0.8 < span < min(low, 0.62 * a)
                or depth < (0.6 if central else 0.21) * b
                or f.geom.area < 0.88 * 4 * span * depth
            ):
                continue
            c = np.asarray(f.geom.centroid.coords[0])
            supports = [g.geom for g, start, stop in group if start < low - span and stop >= low - 0.25]
            probes = [shapely.Point(c + sign * across * (span + 0.3)) for sign in (-1, 1)]
            hits = [[i for i, g in enumerate(supports) if g.distance(pt) < 0.35] for pt in probes]
            if all(hits) and set(hits[0]).isdisjoint(hits[1]):
                result[id(f)] = (c, along, across, depth, span)
    return result


def _vault(p, poly, z, low, shade, opening=None):
    """Intradós estimado bajo una pieza elevada estrecha que cruza un vano."""
    c, axis, side, depth, radius = opening or layers._rectangle_axes(poly)
    if (
        radius >= low
        or radius < 0.8
        or (not opening and (depth < 1.45 * radius or poly.area < 0.91 * 4 * depth * radius))
    ):
        return
    # Inscribir la bóveda en la losa incluso si sus extremos están sesgados.
    mask = poly.buffer(0.02)
    while not mask.covers(iconic.square(c, axis, depth, radius)):
        depth *= 0.98
        radius *= 0.98
        if radius < 0.7:
            return
    if np.linalg.det([axis, side]) < 0:
        side = -side
    angles = np.linspace(0, np.pi / 2, 9)
    for sign in (-1, 1):
        for a, b in zip(angles, angles[1:]):
            x, y = (c + side * sign * radius * np.sin(t) for t in (a, b))
            h, k = (z - radius * (1 - np.cos(t)) for t in (a, b))
            offset = axis * depth
            iconic.quad(
                p.solid,
                [[*(x - offset), h], [*(x + offset), h], [*(y + offset), k], [*(y - offset), k]][::-sign],
                shade * 0.72,
            )
            for end in (-1, 1):
                u, v = x + end * offset, y + end * offset
                face = [[*u, h], [*v, k], [*v, z], [*u, z]]
                if a == 0:
                    p.solid.add(face[:3], [*(axis * end), 0], [0, 1, 2] if end == sign else [2, 1, 0], None, shade)
                else:
                    iconic.quad(p.solid, face[:: end * sign], shade)
    # Inscribed spring line and projecting archivolts make both mouths legible at ground level.
    for end in (-1, 1):
        face = c + axis * end * (depth + 0.15)
        for offset, thickness in ((0.05, 0.2), (0.63, 0.12)):
            arc = [
                [*(face + side * (radius + offset) * np.cos(t)), z - radius + (radius + offset) * np.sin(t)]
                for t in np.linspace(0, np.pi, 19)
            ]
            props.tube(p.trim, arc, thickness, 6, shade * 1.12)
        for sign in [-1, 1]:
            layers.add_oriented_box(
                p.trim,
                face + side * sign * (radius + 0.32),
                side,
                0.68,
                0.45,
                z - radius - 0.35,
                z - radius,
                shade,
                bottom=True,
            )
    p.count("estimated_vaults")


def exposed_caps(features, parts):
    """Give coincident roof patches to one slab, retaining holes and the union of the footprints."""
    levels = {}
    for f in features:
        if id(f) not in parts or f.tags.get("roof:shape") == "pyramidal":
            continue
        owner, low, high = parts[id(f)]
        levels.setdefault((id(owner), high), []).append(f)
    caps = {}
    for group in levels.values():
        if len(group) < 2:
            continue
        tree = shapely.STRtree([f.geom for f in group])
        claimed = set()
        for f in sorted(group, key=lambda f: -f.geom.area):
            peers = [group[i].geom for i in tree.query(f.geom, predicate="intersects") if id(group[i]) in claimed]
            if peers:
                cover = shapely.union_all(peers)
                if f.geom.intersection(cover).area > 1e-6:
                    caps[id(f)] = f.geom.difference(cover)
            claimed.add(id(f))
    return caps


def monument(poly, tags, owner, ref, low, high, colour, opening=None, cap=None, ground_min=None, roof_mesh=None):
    """Cotas relativas al mismo datum. No imponer dos metros a frisos y cornisas."""
    p = iconic.Pieces()
    tagged = layers.parse_colour(
        tags.get("building:colour") or tags.get("building:color") or owner.tags.get("building:colour")
    )
    if tagged is None and tags.get("building:colour") == "tan":
        tagged = layers.parse_colour("#d2b48c")
    shade = np.asarray(colour if tagged is None else tagged)
    shape = shapely.orient_polygons(poly)
    bottom, top = ref + low if low else ref - 0.5, ref + high
    if not low and ground_min is not None:
        bottom = min(bottom, ground_min - 0.12)
    verts, idx = layers.triangulate(shape)
    if not len(idx):
        return p
    roof = layers.parse_colour(tags.get("roof:colour") or tags.get("roof:color"))
    if roof is None:
        roof = iconic.roof_tint(tags)
    if roof is None:
        roof = shade
    rise = parse_length(tags.get("roof:height")) or 0
    pyramid = (
        tags.get("roof:shape") == "pyramidal"
        and 0 < rise < high - low
        and not shape.interiors
        and shape.equals(shape.convex_hull)
    )
    eave = top - rise if pyramid else top
    for line in [shape.exterior, *shape.interiors]:
        for a, b in zip(line.coords, list(line.coords)[1:]):
            iconic.quad(p.solid, [[*a, bottom], [*b, bottom], [*b, eave], [*a, eave]], shade)
    surface = p.solid if roof_mesh is None else roof_mesh
    if pyramid:
        iconic.pyramid(surface, shape, eave, top, roof)
        p.count("mapped_pyramids")
    elif cap is None:
        surface.add(np.column_stack([verts, np.full(len(verts), top)]), iconic.UP, idx, None, roof)
    else:
        for piece in layers.polygons_of(cap, min_area=1e-7):
            xy, faces = layers.triangulate(piece)
            if len(faces):
                surface.add(np.column_stack([xy, np.full(len(xy), top)]), iconic.UP, faces, None, roof)
        p.count("deduplicated_roof_caps")
    if low:
        p.solid.add(
            np.column_stack([verts, np.full(len(verts), bottom)]),
            -iconic.UP,
            np.asarray(idx).reshape(-1, 3)[:, ::-1].ravel(),
            None,
            shade * 0.72,
        )
        if (
            owner.tags.get("building") == "triumphal_arch"
            and low >= 4
            and (opening or (high - low >= 2 and shape.area < owner.geom.area * 0.45))
            and not shape.interiors
        ):
            _vault(p, shape, bottom, low, shade, opening)
    elif not pyramid and iconic.roundness(shape) > 0.93 and high > 4 * np.sqrt(shape.area):
        radius = np.sqrt(shape.area / np.pi)
        layers.add_oriented_box(
            p.solid,
            shape.centroid.coords[0],
            layers._rectangle_axes(owner.geom)[1],
            radius * 1.15,
            radius * 1.15,
            top - radius * 0.45,
            top,
            shade,
            bottom=True,
        )
        p.count("estimated_capitals")
    p.count("mapped_masonry")
    return p


def equipment(poly, details):
    """Equipos puntuales junto al perímetro exterior, no las luces de canchas vecinas."""
    if not poly.interiors:
        return []
    field = max((shapely.Polygon(r) for r in poly.interiors), key=lambda g: g.area)
    tracks = [
        f
        for f in details
        if f.kind == "running_track"
        and f.geom.interiors
        and field.buffer(1).covers(f.geom)
        and not f.geom.covers(field.centroid)
    ]
    objects = [
        f
        for f in details
        if f.geom.geom_type == "Point"
        and (f.tags.get("tower:type") == "lighting" or f.kind == "video_wall")
        and poly.exterior.distance(f.geom) <= 8
    ]

    # A lone unmeasured mast next to the perimeter may just light the street.
    # Do not replace an entire stadium lighting system on that evidence.
    towers = [f for f in objects if f.kind == "tower"]
    if len(towers) == 1 and not parse_length(towers[0].tags.get("height")):
        objects = [f for f in objects if f is not towers[0]]
    return tracks + objects


def install(p, poly, fixtures, ref, top, low_detail=False, sample=None):
    field = max((shapely.Polygon(r) for r in poly.interiors), key=lambda g: g.area)
    centre = np.array(field.centroid.coords[0])
    for f in fixtures:
        if f.kind == "running_track":
            verts, idx = layers.triangulate(f.geom)
            levels = sample(verts[:, 0], verts[:, 1]) if sample else np.full(len(verts), ref)
            tint = layers.parse_colour(f.tags.get("colour"))
            if tint is None:
                tint = np.array([0.48, 0.085, 0.07])
                p.count("estimated_track_colours")
            p.solid.add(np.column_stack([verts, levels + 0.10]), iconic.UP, idx, None, tint)
            p.count("mapped_running_tracks")
            continue
        point = np.array(f.geom.coords[0])
        facing = centre - point
        facing /= max(np.linalg.norm(facing), 1e-6)
        axis = np.array([facing[1], -facing[0]])
        h = parse_length(f.tags.get("height"))
        if f.kind == "video_wall":
            height = h if h and 1 < h < 25 else 5
            width = parse_length(f.tags.get("width"))
            span = width if width and 1 < width < 60 else 2 * height
            z = top + 1
            p.count("mapped_screens")
        else:
            measured = h and 4 <= h <= 150
            z = ref + h - 4 if measured else top + 14
            height, span = 4, 8
            props.tube(
                p.metal, [[*point, ref - 0.5], [*point, z]], [0.85, 0.42], 5 if low_detail else 8, iconic.STEEL
            )
            p.count("floodlight_towers")
            p.count("mapped_light_positions")
            p.count("tagged_light_heights" if measured else "estimated_light_heights")
        layers.add_oriented_box(p.metal, point, axis, span / 2, 0.4, z, z + height, iconic.DARK, bottom=True)
        if f.kind != "video_wall":
            left, right = (point + facing * 0.42 + axis * sign * (span / 2 - 0.2) for sign in (-1, 1))
            iconic.quad(
                p.glass,
                [[*right, z + 0.2], [*left, z + 0.2], [*left, z + height - 0.2], [*right, z + height - 0.2]],
                np.array([0.95, 0.95, 0.88]),
            )
