"""Entradas públicas sobre el perímetro de centros comerciales explícitos de OSM."""

import json

import numpy as np
from shapely import STRtree
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient

from .fetch import FetchError
from .osm import OVERPASS_URLS, parse_length


def eligible(tags):
    return (tags.get("shop") == "mall" or tags.get("building") == "mall") and (
        tags.get("shop") != "supermarket" and tags.get("building") != "supermarket"
    )


def collect(fetcher, osm, bounds, projection):
    """Una consulta opcional por mapa, solo si hay centros. Conserva cachés de la consulta general."""
    s, w, n, e = bounds
    query = (f'[out:json][timeout:10][bbox:{s:.6f},{w:.6f},{n:.6f},{e:.6f}];'
             'node["entrance"~"^(main|yes|secondary|shop)$"];out;')
    nodes = {}
    try:
        raw = fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query,
                                rounds=1, timeout=12)
        elements = json.loads(raw).get("elements", [])
    except (FetchError, ValueError):
        elements = []
    for group in (elements, osm.get("elements", [])):
        for el in group:
            tags = el.get("tags", {})
            if el.get("type") != "node" or tags.get("entrance") not in ("main", "yes", "secondary", "shop"):
                continue
            if (tags.get("amenity") == "parking_entrance" or tags.get("access") in ("no", "private", "delivery")
                    or tags.get("foot") in ("no", "private") or tags.get("level", "0") not in ("0", "0.0")):
                continue
            nodes[el["id"]] = (Point(projection.to_local(el["lat"], el["lon"])), tags)
    return nodes


def locate(nodes, footprint, poly):
    """El punto debe pertenecer al borde original y al simplificado, nunca al corte de una baldosa."""
    ring = orient(poly, 1).exterior
    entries = []
    for key in sorted(nodes, key=lambda i: (nodes[i][1]["entrance"] != "main", i)):
        point, tags = nodes[key]
        if point.distance(footprint.exterior) > 0.05 or point.distance(ring) > 0.18:
            continue
        if any(point.distance(other[1]) < 8 for other in entries):
            continue
        entries.append((key, point, tags))
        if len(entries) == 12:
            break
    return entries


def other_use(tags):
    if tags.get("tourism") in ("hotel", "hostel", "apartment", "guest_house"):
        return "lodging"
    if tags.get("office") not in (None, "no"):
        return "office"
    for key in ("building", "building:part", "building:use"):
        if tags.get(key) in ("office", "hotel", "apartments", "residential", "parking", "supermarket"):
            return tags[key]


def conflicts(records, parents, osm, projection):
    """Los nodos de otros usos sólo vetan un cuerpo secundario, nunca el recinto entero."""
    result = {}
    if not parents:
        return result
    tree = STRtree(parents)
    markers = []
    for el in osm.get("elements", ()):
        if el.get("type") == "node" and "lat" in el and "lon" in el:
            use = other_use(el.get("tags", {}))
            if use:
                markers.append((Point(projection.to_local(el["lat"], el["lon"])), el["id"], use))
    pois = STRtree([m[0] for m in markers])
    for i, rec in enumerate(records):
        f = rec["feat"]
        if f.kind != "building_part" and not (rec.get("iconic") == "mall" and not eligible(f.tags)):
            continue
        containers = tree.query(f.geom.representative_point(), predicate="within")
        if not len(containers):
            continue
        use = other_use(f.tags)
        evidence = []
        if not use and not eligible(f.tags) and f.geom.area < .5 * min(parents[j].area for j in containers):
            evidence = sorted((markers[k][1], markers[k][2]) for k in pois.query(f.geom, predicate="contains"))
            if evidence:
                use = "mixed_or_nonretail"
        if use:
            result[i] = dict(body_id=f.osm_id, use=use, nodes=[n for n, _ in evidence])
    return result


def plan(records, features, fetcher, osm, bounds, projection, excluded=None):
    """Repartir los accesos por cuerpo a nivel de calle, sin repetirlos en torres o medianeras."""
    parents = [f.geom for f in features if f.kind == "building" and eligible(f.tags)]
    if not parents:
        return {}
    if excluded is None:
        excluded = conflicts(records, parents, osm, projection)
    index = STRtree(parents)
    assigned = {}
    nodes = None
    used = set()
    # Primero el cuerpo principal si el mapa conserva simultáneamente volumen y partes.
    candidates = [i for i, rec in enumerate(records) if rec.get("iconic") == "mall" and eligible(rec["feat"].tags)]
    candidates.extend(i for i, rec in enumerate(records) if rec["feat"].kind == "building_part"
                      and not rec.get("iconic") and not rec.get("skip") and rec["min_height"] <= 0
                      and rec["height"] >= 6 and rec["feat"].tags.get("building:part") not in ("roof", "parking")
                      and rec["feat"].tags.get("shop") in (None, "mall") and not rec["feat"].tags.get("amenity"))
    for i in candidates:
        if i in excluded:
            continue
        rec = records[i]
        poly = rec["poly"]
        for j in sorted(index.query(poly.representative_point(), predicate="within")):
            parent = parents[j]
            if nodes is None:
                nodes = collect(fetcher, osm, bounds, projection)
            hits = [entry for entry in locate(nodes, parent, poly) if entry[0] not in used]
            if hits:
                assigned[i] = hits
                used.update(entry[0] for entry in hits)
                break
    return assigned


def draw(pieces, poly, base, top, entries, detail, clear):
    """Vitrinas plegadas sobre ambas mitades del acceso y marquesina sin pilares en el paso."""
    from .iconic import DARK, STEEL, quad
    from .layers import add_oriented_box

    ring = orient(poly, 1).exterior
    for key, point, tags in entries:
        at = ring.project(point)

        def wall(delta):
            return np.asarray(ring.interpolate((at + delta) % ring.length).coords[0])

        centre = wall(0)
        width = parse_length(tags.get("width"))
        half = np.clip(width / 2, 0.6, 3) if width and width > 0 else 1.7
        span = min(7.5 if tags["entrance"] == "main" else 5.5,
                   min((point.distance(q) * 0.46 for _, q, _ in entries if q != point), default=8))
        roof = base + min(4.5, top - base - 0.7)
        for side in (-1, 1):
            # Cortar en las esquinas reales, sin atravesar un retranqueo.
            end = wall(side * span)
            delta = end - centre
            length = np.linalg.norm(delta)
            if length < 0.5 or any(np.linalg.norm(wall(side * span * t) - (centre + delta * t)) > 0.15
                                   for t in (.25, .5, .75)):
                continue
            axis = side * delta / length
            out = np.array([axis[1], -axis[0]])

            def panel(mesh, start, stop, z0, z1, depth, colour):
                a, b = sorted((side * start, side * stop))
                left, right = [centre + axis * x + out * depth for x in (a, b)]
                quad(mesh, [[*left, z0], [*right, z0], [*right, z1], [*left, z1]], colour)

            panel(pieces.glass, 0, length, base, roof, .22, np.array([.22, .43, .55]))
            door = min(half, length)
            panel(pieces.glass, 0, door, base, base + 2.8, .24, np.array([.07, .14, .18]))
            if detail:
                panel(pieces.trim, 0, length, base + .04, base + .18, .25, DARK)
                panel(pieces.trim, 0, door, base + 1.25, base + 1.32, .25, STEEL)
                panel(pieces.trim, .13, .20, base + .8, base + 1.5, .27, STEEL)
            panel(pieces.trim, 0, length, base + 2.8, base + 2.94, .25, STEEL)
            for offset in (0.03, half, length - .06):
                if offset + .05 <= length:
                    panel(pieces.trim, offset - .03, offset + .05, base, roof, .26, DARK)
            pieces.count("mall_display_bays")

        chord = wall(span) - wall(-span)
        if np.linalg.norm(chord) < 1:
            continue
        axis = chord / np.linalg.norm(chord)
        out = np.array([axis[1], -axis[0]])
        depth = 3.8 if tags["entrance"] == "main" else 2.8
        centre_roof = centre + out * (depth / 2 - .18)
        apron = Polygon([centre + axis * x + out * y for x, y in
                         [(-span, .3), (span, .3), (span, depth), (-span, depth)]])
        if tags.get("covered") != "no" and poly.intersection(apron).area < apron.area * .25 and clear(apron):
            add_oriented_box(pieces.solid, centre_roof, axis, span, depth / 2 + .18,
                             roof, roof + .35, STEEL, bottom=True)
            if detail:
                add_oriented_box(pieces.trim, centre + out * depth, axis, span, .07,
                                 roof - .09, roof + .17, DARK, bottom=True)
            pieces.count("mall_canopies_estimated")
        pieces.count("entrances")
        pieces.count("mall_entrances_osm")
