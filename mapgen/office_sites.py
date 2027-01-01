"""Podios y coronaciones a partir de las secciones horizontales de un edificio OSM."""

from dataclasses import dataclass
from math import radians, sin, cos, sqrt

import numpy as np
import shapely
from shapely.geometry import Point, Polygon, LineString
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from . import iconic, layers, office_evidence, offices, props, streetlife
from .osm import parse_length

STEEL = (0.52, 0.56, 0.59)
PALE = (0.81, 0.79, 0.74)
DARK = (0.055, 0.075, 0.09)
COLD = (0.18, 0.29, 0.34)


@dataclass
class Site:
    sections: list
    pyramid: tuple | None
    pads: list
    gate: Point | None
    source: str
    spec: dict
    obstacles: object
    paths: object
    parcel: object
    measured_parts: int
    inferred_use: bool


def dimension(spec, key, default, lo, hi):
    try:
        value = float(spec.get(key, default))
    except (TypeError, ValueError):
        return default
    return value if lo <= value <= hi else default


def sections(parent, parts):
    """La sección de cada cota es la unión de las partes que siguen subiendo."""
    h = parse_length(parent.tags.get("height"))
    if not h or not 20 <= h <= 750 or parent.geom.interiors:
        return None
    bands, pyramid = [], None
    for part in parts:
        t = part.tags
        z = parse_length(t.get("height"))
        shape = t.get("roof:shape", "flat")
        if (not z or not 5 <= z <= h * 1.1 or parse_length(t.get("building:min_level")) or parse_length(t.get("min_height"))
                or part.geom.interiors or shape not in ("flat", "pyramidal")):
            return None
        if shape == "pyramidal":
            rise = parse_length(t.get("roof:height"))
            if not rise or not 0 < rise < z / 2 or pyramid or len(part.geom.exterior.coords) != 5:
                return None
            pyramid = (part.geom, z - rise, z)
            z -= rise
        bands.append((part.geom, z))
    if not bands or unary_union([p for p, _ in bands]).area < parent.geom.area * 0.8:
        if parent.tags.get("roof:shape", "flat") != "flat":
            return None
        bands.append((parent.geom, h))
    result = []
    for z in sorted({v for _, v in bands}):
        section = unary_union([p for p, v in bands if v >= z]).simplify(0.12)
        if section.geom_type != "Polygon" or section.interiors or section.length > 800:
            return None
        result.append((orient(section, 1), z))
    if pyramid and (abs(pyramid[1] - result[-1][1]) > 0.01 or not result[-1][0].buffer(.2).covers(pyramid[0])):
        return None
    if not pyramid and abs(result[-1][1] - h) > 0.1 * h:
        return None
    return result, pyramid


def _candidate(tags):
    if offices.eligible(tags):
        return True
    # Sólo se infiere un uso posible con evidencia adicional de varias partes.
    return (tags.get("building") == "commercial" and tags.get("building:material") == "glass"
            and not any(tags.get(k) for k in ("shop", "tourism", "amenity", "building:use"))
            and (parse_length(tags.get("building:levels")) or 0) >= 20)


def _approach_point(f, nearby):
    """Preferir el extremo de un acceso peatonal sobre una carretera cercana."""
    gate = None
    best = 6.
    street = None
    for g in nearby:
        if g.kind != "road" or g.tags.get("tunnel") == "yes" or g.tags.get("layer", "").startswith("-"):
            continue
        if g.tags.get("highway") in ("pedestrian", "footway", "path", "steps"):
            for p in (Point(g.geom.coords[0]), Point(g.geom.coords[-1])):
                d = f.geom.boundary.distance(p)
                if d < best and not f.geom.buffer(-.2).contains(p):
                    gate = shapely.shortest_line(p, f.geom.boundary)
                    gate = Point(gate.coords[-1])
                    best = d
        elif f.tags.get("addr:street") and f.tags["addr:street"].casefold() == g.tags.get("name", "").casefold():
            if g.geom.distance(f.geom) < 45:
                segment = shapely.shortest_line(f.geom.centroid, g.geom)
                intersection = segment.intersection(f.geom.boundary)
                if intersection.geom_type == "Point" and not intersection.is_empty:
                    street = intersection
    if gate is not None:
        return gate, "path_endpoint"
    return (street, "address_frontage") if street is not None else (None, "missing")


def collect(features, osm, proj, profiles, area):
    candidates = [f for f in features if f.kind == "building" and _candidate(f.tags)
                  and (parse_length(f.tags.get("height")) or 0) >= 20 and not f.tags.get("mapgen:volume")
                  and not (f.tags.get("mapgen:elevations") or parse_length(f.tags.get("min_height")) or parse_length(f.tags.get("building:min_level")))
                  and area.contains(f.geom)]
    if not candidates:
        return features, {}
    doors, pads = [], []
    for e in osm.get("elements", ()):
        t = e.get("tags", {})
        if e.get("type") == "node" and "lat" in e and "lon" in e and t.get("entrance") in ("main", "yes", "office"):
            doors.append((Point(*proj.to_local(e["lat"], e["lon"])), t["entrance"]))
        if e.get("type") == "way" and t.get("aeroway") == "helipad" and len(e.get("geometry", [])) >= 4:
            points = [proj.to_local(p["lat"], p["lon"]) for p in e["geometry"] if p]
            if len(points) >= 4:
                pads.append(Polygon(points))
    tree = shapely.STRtree([f.geom for f in features])
    entrance_tree = shapely.STRtree([p for p, _ in doors])
    sites, used = {}, set()
    for f in candidates:
        tag = f.tags.get("mapgen:office_site")
        spec = profiles.get(tag, {}) if tag else {}
        if not isinstance(spec, dict) or ("photo" in spec and not office_evidence.matches(f, proj, spec["photo"])):
            continue
        nearby = [features[int(i)] for i in sorted(tree.query(f.geom.buffer(65)))]
        margin = f.geom.buffer(.35)
        parts = [g for g in nearby if g.kind == "building_part" and margin.covers(g.geom)]
        if any(g.kind == "rail" and g.tags.get("tunnel") != "yes" and g.geom.distance(f.geom) < layers.TRACK_STRIP
               for g in nearby):
            continue
        if len(parts) > 12 or any(id(g) in used or g.tags.get("mapgen:volume") for g in parts):
            continue
        entries = [(doors[j][1] != "main", doors[j][0]) for j in sorted(
            entrance_tree.query(f.geom.boundary, predicate="dwithin", distance=.55))]
        inferred = not offices.eligible(f.tags)
        if inferred and (len(parts) < 2 or not entries):
            continue
        if not spec and (not parts or f.tags.get("mapgen:facade")
                         or f.tags.get("building:material") not in (None, "glass")):
            continue
        plan = sections(f, parts)
        if plan is None:
            continue
        bands, pyramid = plan
        bearing = dimension(spec, "entrance", None, 0, 360)
        if entries:
            def priority(item):
                v = np.array(item[1].coords[0]) - f.geom.centroid.coords[0]
                return item[0], -v @ np.array([sin(radians(bearing or 0)), cos(radians(bearing or 0))])
            gate, source = min(entries, key=priority)[1], "osm"
        elif bearing is not None:
            a = radians(bearing)
            c = np.array(f.geom.representative_point().coords[0])
            ray = LineString([c, c + 800 * np.array([sin(a), cos(a)])])
            gate = shapely.shortest_line(Point(c), ray.intersection(f.geom.boundary))
            gate, source = Point(gate.coords[-1]), "bearing"
        else:
            gate, source = _approach_point(f, nearby)
            if gate is None and len(parts) < 2:
                continue
        obstacles, paths, plazas = [], [], []
        for g in nearby:
            if g is f or any(g is part for part in parts):
                continue
            if g.kind in ("water", "building", "building_part", "tree", "bench", "bollard", "barrier"):
                obstacles.append(g.geom.buffer(.75))
            elif g.kind == "road" and g.tags.get("tunnel") != "yes" and not g.tags.get("layer", "").startswith("-"):
                if g.tags.get("highway") in ("path", "footway", "steps", "pedestrian", "cycleway"):
                    paths.append(g.geom.buffer(1.4))
                elif g.tags.get("highway") != "corridor":
                    obstacles.append(g.geom.buffer((parse_length(g.tags.get("width")) or 8) / 2 + .8))
            elif g.kind == "ground" and g.tags.get("highway") == "pedestrian" and gate is not None and g.geom.distance(gate) < 3:
                plazas.append(g.geom)
        valid_pads = [p for p in pads if p.is_valid and 40 <= p.area <= 700 and bands[-1][0].contains(p)]
        sites[f.osm_id] = Site(bands, pyramid, valid_pads, gate, source, spec, unary_union(obstacles),
                               unary_union(paths), unary_union(plazas), len(parts), inferred)
        used.update(map(id, parts))
    return [g for g in features if id(g) not in used], sites


def slab(mesh, geom, z, colour, down=False):
    for p in layers.polygons_of(geom):
        xy, idx = layers.triangulate(p)
        if len(idx):
            mesh.add(np.column_stack([xy, np.full(len(xy), z)]), (0, 0, -1 if down else 1),
                     idx[::-1] if down else idx, colors=colour)


def perimeter(mesh, poly, z, depth, height, colour):
    points = np.array(poly.exterior.coords)
    for a, b in zip(points, points[1:]):
        length = np.linalg.norm(b - a)
        if length > .05:
            layers.add_oriented_box(mesh, (a + b) / 2, (b - a) / length, length / 2, depth / 2,
                                    z, z + height, colour, bottom=True)


def crown(site, ref, body, trim, glazing):
    shape, z = site.sections[-1]
    base = ref + z
    if site.pyramid:
        poly, _, apex = site.pyramid
        centre = np.array([*poly.centroid.coords[0], ref + apex])
        ring = np.array(orient(poly, 1).exterior.coords)
        for a, b in zip(ring, ring[1:]):
            a, b = np.r_[a, base], np.r_[b, base]
            normal = np.cross(b - a, centre - a)
            normal /= np.linalg.norm(normal)
            glazing.add([a, b, centre], normal, [0, 1, 2], [(0, 1), (4, 1), (2, 0)], (.48, .61, .82))
            for j in range(9):
                props.tube(trim, [a + (b - a) * j / 9, centre], .11 if j else .32, 4, STEEL)
            for f in np.arange(1, 8) / 8:
                props.tube(trim, [a + (centre - a) * f, b + (centre - b) * f], .10, 4, STEEL)
    elif site.pads:
        deck = unary_union(site.pads).convex_hull.buffer(3, quad_segs=3).intersection(shape.buffer(-1))
        if deck.geom_type == "Polygon" and not deck.is_empty:
            slab(body, deck, base, PALE)
            slab(body, deck, base - .75, DARK, down=True)
            perimeter(trim, deck, base - .75, .34, .75, STEEL)
            support = deck.buffer(-2)
            if not support.is_empty and support.geom_type == "Polygon":
                perimeter(body, support, base - 3, .30, 2.25, DARK)
                for frac in np.linspace(0, 1, 22, endpoint=False):
                    point = deck.exterior.interpolate(frac, normalized=True)
                    props.tube(trim, [[*point.coords[0], base - .72], [*support.exterior.interpolate(frac, normalized=True).coords[0], base - 2.6]], .10, 5, STEEL)
            for pad in site.pads:
                iconic.helipad(trim, pad.centroid.coords[0], base + .035, sqrt(pad.area / np.pi))
    else:
        perimeter(trim, shape, base - 1.3, .35, 1.3, PALE)


def lobby_wall(mesh, poly, base, top, tint):
    """Paños de doble altura con antepecho, dintel y montantes en el plano retranqueado."""
    ring = np.array(orient(poly, 1).exterior.coords)
    for a, b in zip(ring, ring[1:]):
        delta = b - a
        length = np.linalg.norm(delta)
        if length < .01:
            continue
        u = delta / length
        normal = (u[1], -u[0], 0)
        n = max(1, round(length / 1.55))
        for j in range(n):
            l, r = a + delta * j / n, a + delta * (j + 1) / n
            mid = base + .42 * (top - base)
            for z0, z1, v0, v1, low, high in ((base, mid, .17, .02, .35, 1), (mid, top, .17, .02, .95, .27)):
                mesh.add([[*l, z0], [*r, z0], [*r, z1], [*l, z1]], normal, [0, 1, 2, 0, 2, 3],
                         [(j / 8, v0), ((j + 1) / 8, v0), ((j + 1) / 8, v1), (j / 8, v1)],
                         np.array([low, low, high, high])[:, None] * tint)


def portal(site, wall, trim, sign, uv, top, ground):
    """Alineación sobre la entrada cartografiada, incluso con fachadas curvas."""
    pos = streetlife.wall_spot(wall, site.gate, 8, anywhere=True)
    if pos is None:
        return
    c, u, out, width = pos
    width = min(8, max(3.2, width))
    z = float(ground(*c)) + .12
    if top < z + 3.6:
        return
    steel = STEEL if site.spec.get("finish") != "teal" else DARK

    def box(x, y, w, d, low, high, tone, target=trim):
        layers.add_oriented_box(target, c + u * x + out * y, u, w / 2, d / 2, z + low, z + high, tone, bottom=True)

    # Pares de puertas, tiradores, travesaño y franja de seguridad.
    n = 4 if width > 5 else 2
    for i in range(n + 1):
        x = (i / n - .5) * width
        box(x, .20, .12, .22, 0, 3.2, steel)
        if i < n:
            sign_x = x + width / n * (.8 if i % 2 == 0 else .2)
            box(sign_x, .34, .045, .08, .75, 1.75, PALE)
    for h in (.08, 1.24, 2.92):
        box(0, .19, width, .13, h, h + .065, steel)
    box(0, .16, width + .35, .45, 3.02, 3.72, DARK)
    if sign is not None:
        streetlife.add_sign(sign, c + out * .40, u, out, min(4.8, width), z + 3.09, uv, tall=.55)
    if site.spec.get("revolving") == 2:
        for side in (-1, 1):
            hub = c + u * side * 1.59 + out * .73
            layers.add_cylinder(trim, hub, 1.36, z + 2.85, z + 3.10, STEEL, 24)
            layers.add_cylinder(trim, hub, .084, z, z + 2.9, STEEL, 8)
            for a in (-1.94, -.8, .8, 1.94):
                end = hub + (u * sin(a) + out * cos(a)) * 1.31
                layers.add_cylinder(trim, end, .047, z, z + 2.95, STEEL, 6)
            for direction in (u, out):
                layers.add_oriented_box(trim, hub, direction, 1.21, .025, z + .04, z + 2.82, COLD)
    canopy = dimension(site.spec, "canopy", 0, .5, 6)
    if canopy and top - z >= 4.8:
        span = min(24, width * 3)
        box(0, canopy / 2, span, canopy, 4.45, 4.54, COLD)
        for x in np.linspace(-span / 2, span / 2, 13):
            box(x, canopy / 2, .09, canopy, 4.36, 4.57, STEEL)
            props.tube(trim, [[*(c + u * x), z + 6], [*(c + u * x + out * canopy), z + 4.55]], .025, 5, STEEL)
        box(0, canopy, span, .15, 4.3, 4.61, STEEL)
    return c, u, out


def paving(mesh, geom, ground, colour, offset):
    if geom.is_empty:
        return
    for p in layers.split_by_grid(geom, geom.bounds, 4):
        xy, idx = layers.triangulate(p)
        if len(idx):
            mesh.add(np.column_stack([xy, ground(xy[:, 0], xy[:, 1]) + offset]), (0, 0, 1), idx, colors=colour)


def approach(site, frame, trim, ground):
    c, u, out = frame
    length = dimension(site.spec, "garden", 0, 10, 55)
    depth, width = (length, min(55, length * 1.4)) if length else (9, 24)

    def at(x, y):
        return c + u * x + out * y

    def rect(x, y, w, h):
        return Polygon([at(x + dx, y + dy) for dx, dy in [(0, 0), (w, 0), (w, h), (0, h)]])

    front = rect(-width / 2, 0, width, depth).difference(site.obstacles)
    if not site.parcel.is_empty:
        front = front.intersection(site.parcel.buffer(3).union(rect(-width / 2, 0, width, 4)))
    paving(trim, front, ground, (.43, .42, .395), .095)
    for y in np.arange(1.5, depth, 2.5):
        paving(trim, front.intersection(rect(-width / 2, y, width, .085)), ground, (.18, .18, .17), .105)
    free = front.difference(site.paths).difference(site.sections[0][0])
    if length:
        # Eje libre y caminos diagonales desde las esquinas hasta el acceso.
        for side in (-1, 1):
            x = 4 if side > 0 else -width / 2 + 2
            bed = rect(x, 10, width / 2 - 6, depth - 13)
            diagonal = LineString([at(side * 3, 8), at(side * width / 2, depth - 2)])
            cross = LineString([at(side * 3, depth - 2), at(side * width / 2, 8)])
            bed = bed.difference(diagonal.buffer(1.3)).difference(cross.buffer(1.3)).intersection(free)
            paving(trim, bed, ground, (.11, .245, .045), .14)
            paving(trim, bed.boundary.buffer(.22, quad_segs=1), ground, PALE, .16)
    rng = np.random.default_rng(51)
    for side in (-1, 1):
        for y in ([6, depth - 2] if length else [5]):
            pt = at(side * (width / 2 - 4), y)
            if free.contains(Point(pt).buffer(1.9)):
                z = float(ground(*pt))
                layers.add_oriented_box(trim, pt, u, 1.7, .65, z - .25, z + .55, PALE)
                layers.add_oriented_box(trim, pt, u, 1.59, .55, z + .55, z + .59, DARK)
                for j in range(6):
                    props.blob(trim, [*(pt + u * (j - 2.5) * .5), z + .77], (.44, .55, .39), rng,
                               (.07, .18, .025), sphere=props._icosphere(0))
                bench = props.bench()["props"]
                v, n, tex, col, idx = bench.arrays()
                axes = np.array([[*u, 0], [*(-out), 0], [0, 0, 1]])
                trim.add(v @ axes + [*(pt + out * .96), z + .10], n @ axes, idx, tex, col)
        if site.spec.get("flags"):
            for y in np.arange(8, depth - 2, 4.4):
                pt = at(side * (width / 2 - .85), y)
                if free.contains(Point(pt).buffer(.25)):
                    z = float(ground(*pt))
                    props.tube(trim, [[*pt, z], [*pt, z + 9]], [.085, .045], 6, STEEL)
                    a = pt + u * 1.55 + out * .4
                    trim.add([[*pt, z + 8.8], [*a, z + 8.5], [*a, z + 7.65], [*pt, z + 7.85]],
                             [*out, 0], [0, 2, 1, 0, 3, 2, 0, 1, 2, 0, 2, 3], colors=PALE)
        if site.spec.get("bollards"):
            for x in (3, 5, 7):
                pt = at(side * x, 6)
                if free.contains(Point(pt).buffer(.35)):
                    z = float(ground(*pt))
                    layers.add_cylinder(trim, pt, .19, z, z + .81, STEEL)
                    layers.add_cylinder(trim, pt, .20, z + .7, z + .75, PALE)


def build(site, feat, base, ref, ground, body, glass, trim, sign=None, uv=None, photo=None):
    shape, first = site.sections[0]
    spec = site.spec
    tags = feat.tags
    finish = spec.get("finish")
    bay = dimension(spec, "bay", 3, 1, 8)
    podium = ref + min(first * .65, dimension(spec, "lobby", 5, 3.8, 19))
    recess = dimension(spec, "recess", 0, 0, 5)
    wall = shape.buffer(-recess, join_style="mitre")
    if wall.geom_type != "Polygon" or wall.is_empty or wall.area < .5 * shape.area:
        wall = shape
    tints = {"teal": (.55, .93, .89), "steel": (.85, .9, .97), "stone": (.27, .28, .30)}
    tint = np.array(tints.get(finish, (.8, .87, .93)))
    photo = photo or {}
    readings = spec.get("photo", {})
    tones = readings.get("tones")
    if not tones and photo.get("colour") is not None:
        tint = offices.glass_multiplier(np.asarray(photo["colour"]))
    elif not tones and layers.parse_colour(tags.get("building:colour")) is not None:
        tint = offices.tint(tags, layers.parse_colour(tags["building:colour"]))
    if tones:
        observed = np.median(np.asarray(tones, float), axis=0) / np.array([100, 117, 127])
        tint = np.clip(observed ** 2.2, .26, 1)
        if finish == "stone":
            tint *= .49
    lobby_wall(glass, wall, base, podium, np.minimum(1, tint * 1.5))
    for h in (2.95, 5.3):
        if ref + h < podium - .5:
            perimeter(trim, wall, ref + h, .13, .12, DARK)
    slab(body, shape.difference(wall), podium, (.26, .25, .22), down=True)
    perimeter(trim, shape, podium - .32, .32, .43, STEEL)
    frame = None
    if site.gate is not None and site.source != "address_frontage":
        frame = portal(site, wall, trim, sign, uv, podium, ground)
    if frame and (spec or (site.source == "osm" and not site.parcel.is_empty)):
        approach(site, frame, trim, ground)

    height = parse_length(tags.get("height"))
    levels = parse_length(tags.get("building:levels"))
    wall_top = min(height, site.sections[-1][1])
    floor = (wall_top - (podium - ref)) / (levels - 1) if levels and levels > 1 else 3.7
    if not levels and photo.get("level_height"):
        floor = photo["level_height"]
    if not 2 <= floor <= 8:
        floor = 3.7
    observations = offices.views(tags)
    measured = readings.get("runs", []) + photo.get("office_runs", [])
    observations.extend(measured)
    lower = podium
    piers = photo_hits = 0
    for i, (poly, h) in enumerate(site.sections):
        z = ref + h - (3 if site.pads and i == len(site.sections) - 1 else 0)
        roof = poly.difference(site.sections[i + 1][0]) if i + 1 < len(site.sections) else poly
        slab(body, roof, z, (.49, .51, .50))
        perimeter(trim, poly, z - .55, .36, .55, PALE if finish == "stone" else STEEL)
        if z - lower < 7 and i:
            layers.add_walls(body, poly, lower, z, lower, PALE, feat.osm_id, "office")
            for band in range(3):
                perimeter(trim, poly, lower + (z - lower) * (.26 + band * .16), .15, .32, DARK)
        else:
            def frame_run(points, length, default):
                nonlocal piers, photo_hits
                delta = points[-1] - points[0]
                angle = np.degrees(np.arctan2(delta[1], -delta[0]))
                seen = offices.match(observations, angle, length)
                if seen and offices.match(measured, angle, length) == seen:
                    photo_hits += 1
                count = seen or default
                if piers + count > 130:
                    return count
                line = LineString(points)
                for j in range(1, count):
                    at = j * length / count
                    p = np.array(line.interpolate(at).coords[0])
                    u = np.array(line.interpolate(at + .02).coords[0]) - line.interpolate(at - .02).coords[0]
                    u /= max(np.linalg.norm(u), 1e-6)
                    out = np.array([u[1], -u[0]])
                    if finish == "stone" and seen:
                        offices._pier(trim, p, u, out, length / count, base, z, "triangle")
                    elif finish == "steel":
                        layers.add_oriented_box(trim, p, u, .22, .21, lower, z, STEEL)
                        if i == 0:
                            layers.add_cylinder(trim, p, .35, base, podium, STEEL, 12)
                    elif not spec and (seen or tags.get("building:material") == "glass"
                                       or tags.get("building:colour")):
                        # El ancho de perfil es estimado aun si se conoce el color del marco.
                        frame_colour = layers.parse_colour(tags.get("building:colour"))
                        layers.add_oriented_box(trim, p, u, .065, .10, lower, z,
                                                STEEL if frame_colour is None else frame_colour)
                    elif finish == "teal":
                        layers.add_oriented_box(trim, p, u, .073, .13, lower, z, DARK)
                    else:
                        continue
                    piers += 1
                return count

            layers.add_walls(glass, poly, lower, z, lower, tint, feat.osm_id, "office", bay, floor,
                             exterior_run=frame_run)
            if finish == "stone":
                ring = np.array(poly.exterior.coords)
                for a, b in zip(ring, ring[1:]):
                    span = np.linalg.norm(b - a)
                    if .5 < span < 6:
                        layers.add_oriented_box(trim, (a + b) / 2, (b - a) / span, span / 2, .14, base, z, PALE)
            if finish == "teal":
                _, _, side, _, _ = layers._rectangle_axes(poly)
                ring = np.array(poly.exterior.coords)
                for a, b in zip(ring, ring[1:]):
                    span = np.linalg.norm(b - a)
                    if span < 10 or abs((b - a) @ side) < .94 * span:
                        continue
                    # Retornos opacos y losas vistas en los extremos de una fachada curva.
                    direction = (b - a) / span
                    for x in (0, 1):
                        layers.add_oriented_box(trim, a + (b - a) * x, direction, .51, .46, lower, z, STEEL)
                    for level in np.linspace(lower, z, max(2, round((z - lower) / floor)), endpoint=False):
                        layers.add_oriented_box(trim, (a + b)/2, direction, span / 2, .38,
                                                level, level + .5, STEEL)
                for frac in (.06, .50, .94):
                    perimeter(trim, poly, lower + frac * (z - lower), .29, .6, STEEL)
        lower = z
    crown(site, ref, body, trim, glass)
    return {"id": feat.osm_id, "entry": site.source,
            "confidence": {"outline": "mapped", "use": "inferred" if site.inferred_use else "mapped",
                           "height": "mapped", "sections": "mapped" if site.measured_parts else "extruded",
                           "entrance": "high" if site.source == "osm" else "missing" if site.gate is None else "estimated",
                           "surface": "photo" if tones or photo.get("colour") is not None else
                                      "mapped" if tags.get("building:material") else "estimated"},
            "part_count": site.measured_parts, "street_samples": int(photo.get("samples", 0)), "steps_m": [h for _, h in site.sections],
            "pyramid": bool(site.pyramid), "helipads": len(site.pads), "piers": piers,
            "estimated": sorted({"lobby", "bay", "door_width", "trim", "frame_width", "street_furniture"} | (set(spec) - {"photo"})), "mapped_levels": levels,
            "photo_hits": photo_hits, "photo_regions": len(tones or []), "photo_runs": measured}
