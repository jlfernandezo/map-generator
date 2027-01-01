"""Infraestructura portuaria fija en metros locales. No modifica los planos de agua."""

import numpy as np
import shapely
from shapely.ops import unary_union

from . import dockside, layers
from .osm import parse_length
from .streets import _add_curb

RENDER_OFFSET = .12


def uses(tags):
    """Solo evidencia explícita. Un puerto puede tener varios usos."""
    result = set()
    if tags.get("man_made") == "container_terminal":
        result.add("container")
    if tags.get("leisure") == "marina" or tags.get("seamark:type") == "marina":
        result.add("marina")
    if tags.get("amenity") == "ferry_terminal":
        result.add("ferry")
    for key in ("seamark:harbour:category", "harbour:category", "cargo", "harbour"):
        for token in tags.get(key, "").lower().split(";"):
            value = token.strip()
            for kind, values in {
                "oil": ("oil", "oil_terminal", "petroleum", "tanker"),
                "bulk": ("bulk", "dry_bulk", "grain", "coal", "ore"),
                "container": ("container", "containers", "container_terminal"),
                "fishing": ("fishing", "fish", "fishing_harbour"),
                "marina": ("marina", "yacht", "yacht_harbour"),
                "ferry": ("ferry", "ferry_terminal"),
            }.items():
                if value in values:
                    result.add(kind)
    return result


def terminals(features):
    """Un polígono de uso más específico manda sobre un recinto mayor."""
    groups = {"container": [], "other": [], "port": []}
    for f in features:
        if not f.geom.area or f.kind in ("building", "building_part"):
            continue
        kinds = uses(f.tags)
        # No extender los usos de mercancía de una nave, vía o grúa a todo un patio.
        if kinds == {"container"} and not (
            f.tags.get("man_made") == "container_terminal" or f.tags.get("industrial") == "port"
            or f.tags.get("landuse") in ("port", "harbour") or f.tags.get("harbour") == "yes"
            or f.tags.get("seamark:type") == "harbour"
        ):
            continue
        if kinds:
            groups["container" if kinds == {"container"} else "other"].append(f.geom)
        elif f.tags.get("industrial") == "port" or f.tags.get("landuse") in ("harbour", "port"):
            groups["port"].append(f.geom)
    explicit = unary_union(groups["container"])
    excluded = unary_union(groups["other"])
    # No extender el patio al resto de un recinto con terminales identificados.
    fallback = [p for p in groups["port"] if not p.intersects(explicit) and not p.intersects(excluded)]
    return layers.polygons_of(explicit.difference(excluded)), layers.polygons_of(unary_union(fallback))


def inventory(features, area):
    """Asignar accesos y bodegas existentes al recinto más pequeño que los contiene."""
    sites = [f for f in features if f.geom.area and f.geom.intersects(area)
             and (uses(f.tags) or f.tags.get("industrial") == "port" or f.tags.get("landuse") in ("harbour", "port"))]
    rows = []
    seen = set()
    for f in sorted(sites, key=lambda f: (f.geom.area, f.osm_id)):
        if (f.osm_id, f.geom) in seen:
            continue
        seen.add((f.osm_id, f.geom))
        rows.append((f.geom, dict(osm_id=f.osm_id, uses=sorted(uses(f.tags)) or ["unspecified"],
                                  area_m2=round(f.geom.intersection(area).area, 2), warehouses=[], accesses=[])))
    if rows:
        for f in features:
            if f.tags.get("building") == "warehouse":
                key = "warehouses"
            elif f.kind in ("road", "rail") and f.geom.length:
                key = "accesses"
            else:
                continue
            part = f.geom.intersection(area)
            for poly, row in rows:
                if (key == "warehouses" and not part.is_empty and poly.covers(part.representative_point())
                        or key == "accesses" and poly.intersection(part).length > 0):
                    row[key].append(f.osm_id)
                    break
    return [row for _, row in rows]


def obstacles(features, footprints, streets):
    shapes = list(footprints)
    if streets:
        shapes.extend([streets.carriage, streets.sidewalks, streets.paths, streets.decks])
    for f in features:
        if f.kind == "rail":
            shapes.append(f.geom.buffer(2.5, quad_segs=2))
        elif f.kind == "road" and not streets:
            shapes.append(f.geom.buffer(max(1., (parse_length(f.tags.get("width")) or 7.) / 2)))
        elif f.kind == "building" and not footprints:
            shapes.append(f.geom)
    return unary_union([s for s in shapes if s is not None])


def mapped_cranes(features, terminals, water):
    """El punto cartografiado marca el centro del pórtico, a 18 m del borde en el modelo STS."""
    out = []
    for f in features:
        if f.tags.get("man_made") != "crane" or f.tags.get("crane:type", "gantry") not in ("gantry", "gantry_crane", "portal_crane", "container"):
            continue
        p = f.geom.centroid
        if not any(t.covers(p) for t in terminals):
            continue
        q = shapely.shortest_line(p, water)
        if 6 <= q.length <= 40:
            axis = np.diff(np.asarray(q.coords), axis=0)[0] / q.length
            out.append((tuple(np.asarray(p.coords[0]) + axis * 18), tuple(axis)))
    return out


def safe_cranes(candidates, terminals, area, water, blocked, limit):
    accepted, occupied = [], []
    for at, axis in dockside.inside_map(candidates, area, water):
        if len(accepted) >= limit:
            break
        feet = dockside.crane_supports(at, axis)
        envelope = unary_union(feet).convex_hull
        if (any(envelope.intersects(g) for g in occupied)
                or not any(t.covers(envelope) for t in terminals)
                or any(blocked.intersects(g) for g in feet)):
            continue
        accepted.append((at, axis))
        occupied.append(envelope)
    return accepted


def structures(features, area, levels, blocked, hf, elevation, mesh, enhanced, streets=None):
    """Polígonos prevalecen sobre anchos estimados. La obra húmeda se reserva para la flota."""
    marinas = unary_union([f.geom for f in features if f.geom.area and "marina" in uses(f.tags)])
    # Conservar la huella náutica aun donde la losa cede la superficie a los accesos.
    access = None
    if streets:
        access = unary_union([g for g in (streets.carriage, streets.sidewalks) if g is not None])
        shapely.prepare(access)
    groups = []
    for f in features:
        wall = "breakwater" in (f.tags.get("man_made"), f.tags.get("seamark:type"))
        if not wall and f.kind != "pier":
            continue
        g = f.geom
        if g.is_empty or not g.intersects(area) or g.geom_type == "Point":
            continue
        floating = not wall and (f.tags.get("floating") == "yes" or f.tags.get("pier") == "floating"
                                 or (not g.area and f.tags.get("floating") != "no" and marinas.covers(g.centroid)))
        width = parse_length(f.tags.get("width"))
        if not g.area:
            width = width if width and width > 0 else (8 if wall else 2.4 if floating else 5)
            g = g.buffer(width / 2, cap_style="flat", join_style="bevel")
        groups.append((wall, floating, f, g.intersection(area)))
    solids, piers, rows = [], [], []
    # El índice evita recalcular la unión de todo un puerto por cada pantalán.
    index = shapely.STRtree([item[3] for item in groups])
    accepted = {}

    def priority(i):
        wall, _, feature, _ = groups[i]
        return not feature.geom.area, wall, feature.osm_id

    for i in sorted(range(len(groups)), key=priority):
        wall, floating, f, g = groups[i]
        overlap = [accepted[j] for j in index.query(g) if j in accepted]
        if overlap:
            g = g.difference(unary_union(overlap))
        start = len(solids)
        if wall:
            g = g.difference(blocked)
        for poly in layers.polygons_of(g):
            edge = np.asarray(poly.exterior.segmentize(4).coords)
            ground = hf.sample(*edge.T)
            bodies = [b for b in levels.bodies if "level" in b and b["geom"].distance(poly) < 3] if levels else []
            if wall and not bodies:
                continue
            water = min(bodies, key=lambda b: b["geom"].distance(poly))["level"] if bodies else float(ground.min())
            ele = parse_length(f.tags.get("ele"))
            z = water + (2.2 if wall else .65 if floating else 1.6)
            if ele is not None and water < ele - elevation < water + 15:
                z = ele - elevation
                source = "ele"
            else:
                source = "estimated"
                if not floating:
                    z = max(z, min(water + 3.5, float(np.percentile(ground, 90)) + .05))
            # Una solera hundida hasta el lecho y una coronación retranqueada, sin ampliar la huella.
            inset = poly.buffer(-min(1.4, poly.area / poly.length * .45), join_style="bevel") if wall and enhanced else None
            base = z - .45 if inset is not None and inset.area else z
            deck = poly
            if not wall and not floating and f.geom.area and access is not None and access.intersects(poly):
                deck = poly.difference(access)
            for shape, top, bottom, tint in [(deck, base, water - 1.5, (.55, .56, .58) if wall else (.94, .90, .8)),
                                             (inset, z, base, (.8, .8, .78))]:
                for part in layers.polygons_of(shape):
                    xy, idx = layers.triangulate(part)
                    mesh.add(np.column_stack((xy, np.full(len(xy), top))), layers.UP, idx, xy / 6, tint)
                    _add_curb(mesh, part, layers.FlatField(top), 0, bottom - top, 50)
            solids.append(poly)
            if not wall:
                piers.append(poly)
            rows.append(dict(osm_id=f.osm_id, kind="breakwater" if wall else "pontoon" if floating else "pier",
                             area_m2=round(poly.area, 2), access_m2=round(poly.area - deck.area, 2),
                             elevation_m=round(z + elevation, 2),
                             water_m=round(water + elevation, 2), freeboard_m=round(z - water, 2),
                             visible_clearance_m=round(z - water - RENDER_OFFSET, 2), source=source, line=not bool(f.geom.area)))
        accepted[i] = unary_union(solids[start:])
    return piers, unary_union(solids), rows
