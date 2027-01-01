"""Entradas públicas sobre el perímetro de centros comerciales explícitos de OSM."""

import json

import numpy as np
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
    query = (f'[out:json][timeout:25][bbox:{s:.6f},{w:.6f},{n:.6f},{e:.6f}];'
             'node["entrance"~"^(main|yes|secondary|shop)$"];out;')
    nodes = {}
    try:
        raw = fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query,
                                rounds=1, timeout=30)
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
        if poly.intersection(apron).area < apron.area * .25 and clear(apron):
            add_oriented_box(pieces.solid, centre_roof, axis, span, depth / 2 + .18,
                             roof, roof + .35, STEEL, bottom=True)
            if detail:
                add_oriented_box(pieces.trim, centre + out * depth, axis, span, .07,
                                 roof - .09, roof + .17, DARK, bottom=True)
            pieces.count("mall_canopies_estimated")
        pieces.count("entrances")
        pieces.count("mall_entrances_osm")
