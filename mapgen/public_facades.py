"""Fachadas de escuelas, bibliotecas y municipalidades de hasta seis pisos."""

from itertools import pairwise

import numpy as np
from shapely import STRtree
from shapely.geometry import Point
from shapely.geometry.polygon import orient

from . import iconic, layers, public_grounds

USES = {"school", "library", "townhall"}
MAX_BAYS = 320


def use(tags):
    building, amenity = tags.get("building"), tags.get("amenity")
    if tags.get("building:part") not in (None, "no") or tags.get("shop"):
        return None
    if building in USES and amenity in (None, building):
        return building
    if building in ("yes", "public", "civic", "government") and amenity in USES:
        return amenity
    return None


def entrances(osm, proj):
    """Sólo el punto principal público. No se conservan atributos del nodo."""
    points = []
    for el in osm.get("elements", ()):
        tags = el.get("tags") or {}
        if (el.get("type") == "node" and tags.get("entrance") == "main"
                and tags.get("access") in (None, "yes", "public") and "lat" in el and "lon" in el):
            points.append(Point(*proj.to_local(el["lat"], el["lon"])))
    return STRtree(points)


def _walls(poly, blind):
    # Un nodo de puerta suele dividir un muro recto. Reunir sólo tramos colineales.
    shape = orient(poly.simplify(0.03), 1)
    for i, ring in enumerate([shape.exterior, *shape.interiors]):
        for a, b in pairwise(np.asarray(ring.coords)):
            length = np.linalg.norm(b - a)
            if length < 2.4 or (blind and blind(a, b)):
                continue
            axis = (b - a) / length
            yield a, axis, np.array([axis[1], -axis[0]]), length, bool(i)


def _reference(tags, walls):
    try:
        bearing = float(tags["mapgen:front_azimuth"])
        width = float(tags["mapgen:front_width"])
        count = int(tags["mapgen:front_bays"])
        entry = int(tags.get("mapgen:entry_bay", 0))
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not (0 <= bearing < 360 and 1 <= count <= MAX_BAYS and 0 <= entry <= count):
        return None
    angle = np.radians(bearing)
    direction = np.array([np.sin(angle), np.cos(angle)])
    hits = [i for i, (_, _, normal, length, inner) in enumerate(walls)
            if not inner and normal @ direction > 0.985 and abs(length - width) <= 0.08 * length
            and 2.4 <= length / count <= 10]
    if len(hits) == 1:
        return hits[0], count, entry


def _door(walls, poly, tree, street):
    ids = tree.query(poly.exterior, predicate="dwithin", distance=0.12)
    if len(ids) > 1 or (not len(ids) and street is None):
        return None
    point = np.array(tree.geometries[ids[0]].coords[0] if len(ids) else street)
    candidates = []
    for i, (a, axis, normal, length, inner) in enumerate(walls):
        if inner:
            continue
        x, d = (point - a) @ axis, (point - a) @ normal
        if len(ids):
            if abs(d) <= 0.12 and 1.15 <= x <= length - 1.15:
                candidates.append((abs(d), i, x))
        elif d > 0 and length >= 5:
            x = np.clip(x, 2, length - 2)
            candidates.append((np.linalg.norm(point - a - axis * x), i, x))
    if candidates:
        _, i, x = min(candidates)
        return i, x, "mapped" if len(ids) else "estimated"


def _panel(mesh, mid, axis, normal, width, low, high, colour, offset):
    left = mid - axis * width / 2 + normal * offset
    right = left + axis * width
    iconic.quad(mesh, [[*left, low], [*right, low], [*right, high], [*left, high]], colour)


def build(kind, poly, ref, top, levels, blind, tree, street, style, climate, latitude, free, tags, site=None, survey=None):
    """Sólo detalle cercano. Conservar el volumen y los huecos de la malla base."""
    p = iconic.Pieces()
    if not 1 <= levels <= 6 or not 2.35 <= (top - ref) / levels <= 6:
        return p
    walls = list(_walls(poly, blind))
    masonry = style in ("monumental", "brick")
    module = {"school": 6.4, "library": 4.6, "townhall": 3.5}[kind]
    if masonry:
        module = min(module, 3.5)
    counts = [max(1, round(w[3] / module)) for w in walls]
    # Recuento de vanos en una vista autorizada. Exigir azimut y longitud
    # para evitar trasladarlo al ala equivocada en una planta en L o U.
    front = _reference(tags, walls)
    returns = []
    if front:
        index, count, entry = front
        counts[index] = count
        span = public_grounds.number(tags, "return_left_m", 100)
        bays = int(public_grounds.number(tags, "return_bays", MAX_BAYS))
        if span and bays and 2.4 <= span/bays <= 10:
            # Un quiebre de pocos centímetros no interrumpe la cornisa.
            end, direction = walls[index][:2]
            run = 0
            for offset in range(1, len(walls)):
                k = (index-offset) % len(walls)
                origin, tangent, outward, size, inner = walls[k]
                if inner or outward @ direction > -.98 or np.linalg.norm(origin+tangent*size-end) > .12:
                    break
                returns.append(k)
                run += size
                end = origin
                if run >= span*.92:
                    break
            if abs(run-span) > .08*span:
                returns.clear()
            else:
                for k in returns:
                    counts[k] = max(1, round(bays*walls[k][3]/run))
    if levels * sum(counts) > MAX_BAYS:
        return p
    door = _door(walls, poly, tree, street)
    if front:
        p.count("public_reference_front")
        if entry and not len(tree.query(poly.exterior, predicate="dwithin", distance=0.12)):
            door = index, walls[index][3] * (entry - 0.5) / count, "reference"
    if front:
        portal = entry if door and door[2] == "reference" else 0
        public_grounds.relief(p, walls[index], count, portal, tags, ref, top, levels, free)
        for wing in returns:
            public_grounds.relief(p, walls[wing], counts[wing], 0, {"mapgen:plinth": tags.get("mapgen:plinth")}, ref, top, levels, free)
            p.count("public_reference_return")
    if site and (front or kind == "school"):
        public_grounds.grounds(p, poly, walls, front, door, tags, *site)
    step = (top - ref) / levels
    trim = iconic.STONE if masonry else iconic.STEEL
    warm = climate in ("tropical_wet", "tropical_dry", "arid_hot", "mediterranean", "subtropical")
    for i, (a, axis, normal, length, inner) in enumerate(walls):
        if survey and np.linalg.norm(a-survey[0]) < .05:
            _, colour, ridges, observed_top, openings = survey
            _panel(p.trim,a+axis*length/2,axis,normal,length,ref,top,colour,.025)
            for t in ridges:
                layers.add_oriented_box(p.trim,a+axis*length*t+normal*.085,axis,.09,.055,
                                        ref, ref+observed_top,iconic.STONE,bottom=True)
            for left, right, bottom, upper, tint in openings:
                mid = a + axis * length * (left + right) / 2
                half = length * (right - left) / 2
                low, high = ref + bottom * observed_top, ref + upper * observed_top
                if half < .2 or high - low < .45:
                    continue
                # El vidrio queda detrás del marco. En accesos se conserva el vano de la toma.
                frame = np.clip(colour * .55 + .22, 0, 1)
                for side in (-1, 1):
                    layers.add_oriented_box(p.trim, mid + axis * side * half + normal * .09,
                                            axis, .035, .045, low, high, frame)
                layers.add_oriented_box(p.trim, mid + normal * .09, axis,
                                        half + .035, .055, high - .055, high, frame)
                if bottom:
                    layers.add_oriented_box(p.trim, mid + normal * .11, axis,
                                            half + .055, .07, low - .06, low, frame)
                    _panel(p.glass, mid, axis, normal, half * 2 - .07, low, high - .055,
                           tint, .058)
                p.count("survey_window" if bottom else "survey_entry_candidate")
            p.count("public_survey_panel")
            continue
        n = counts[i]
        framed = front and (i == front[0] or i in returns)
        pitch = length / n
        observed = public_grounds.number(tags, "opening_fraction", .8) if framed else 0
        if observed >= .2:
            p.count("public_window_strip")
        # Aleros de sombra hacia el ecuador. Profundidad estimada, sin tocar el patio.
        shade = warm and not inner and not masonry and normal[1] * latitude < 0
        if framed and tags.get("mapgen:upper_stone") == "yes":
            mid = a + axis*length/2
            _panel(p.trim, mid, axis, normal, length, top-step, top, iconic.STONE, .026)
            for h in (ref+step, top-step, top-.42):
                layers.add_oriented_box(p.trim, mid+normal*.18, axis, length/2, .18,
                                        h-.17, h+.03, iconic.STONE, bottom=True)
        if framed and tags.get("mapgen:cornice") == "yes":
            for height in (top, top - step) if levels > 1 else (top,):
                layers.add_oriented_box(p.trim, a + axis * length / 2 + normal * 0.16, axis,
                                        length / 2, 0.16, height - 0.18, height, trim, bottom=True)
                p.count("public_cornices")
        if framed and tags.get("mapgen:pilasters") == "yes":
            for j in range(1, n):
                mid = a + axis * (pitch * j) + normal * 0.12
                layers.add_oriented_box(p.trim, mid, axis, min(0.20, pitch * 0.08),
                                        0.12, ref, top, trim, bottom=True)
                p.count("public_pilasters")
        for floor in range(levels):
            z = ref + floor * step
            low = z + step * (0.15 if kind == "library" and not floor and not framed else 0.26)
            high = z + step * 0.82
            if framed and floor == levels - 1 and levels > 1:
                upper = tags.get("mapgen:upper_windows")
                if upper == "tall":
                    low, high = z + step * 0.1, z + step * 0.89
                elif upper == "short":
                    low, high = z + step * 0.37, z + step * 0.76
            for j in range(n):
                x = pitch * (j + 0.5)
                mid = a + axis * x
                width = pitch * (0.48 if masonry or framed else 0.78 if kind != "townhall" else 0.56)
                if observed >= .2:
                    width = pitch * observed
                if door and i == door[0] and not floor and abs(door[1] - x) < width / 2 + 1.12:
                    continue
                if framed and i not in returns and floor == 0 and public_grounds.number(tags, "side_bay", n) == j+1:
                    iconic.arch_opening(p.glass, mid, normal, axis, ref, width, step*.81, [.03,.04,.04])
                    continue
                arched = framed and tags.get("mapgen:arches") == "lower" and floor < levels-1
                if arched:
                    iconic.arch_opening(p.trim, mid-normal*.02, normal, axis, low-.1, width+.28, high-low+.25, iconic.STONE)
                    iconic.arch_opening(p.glass, mid, normal, axis, low, width, high-low, [.035,.06,.08])
                else:
                    _panel(p.glass, mid, axis, normal, width, low, high, [0.063, 0.14, 0.2], 0.05)
                if framed:
                    transom = high - (high-low)*.31
                    _panel(p.trim, mid, axis, normal, width, transom, transom+.065, iconic.STEEL, .09)
                    for sign in (-1, 1):
                        jamb = mid + axis*sign*(width/2+.055)
                        layers.add_oriented_box(p.trim, jamb+normal*.084, axis, .055, .084, low-.06,
                                                high - width/2 if arched else high+.08, iconic.STONE)
                    layers.add_oriented_box(p.trim, mid+normal*.13, axis, width/2+.14, .13,
                                            low-.15, low, iconic.STONE, bottom=True)
                for k in ((-0.25, 0, 0.25) if width > 3 else (0,)):
                    _panel(p.trim, mid + axis * k * width, axis, normal, 0.07, low, high, trim, 0.075)
                if shade and not framed and free(*(mid + normal * 0.5)):
                    layers.add_oriented_box(p.trim, mid + normal * 0.23, axis,
                                            width / 2 + 0.12, 0.23, high, high + 0.12, trim, bottom=True)
                    p.count("public_sunshades")
                else:
                    _panel(p.trim, mid, axis, normal, width + 0.18, low - 0.12, low, trim, 0.09)
                p.count("classroom_bays" if kind == "school" else kind + "_bays")
                if inner:
                    p.count("public_courtyard_bays")
        if door and i == door[0]:
            mid = a + axis * door[1]
            high = ref + min(3, step * 0.88)
            _panel(p.trim, mid, axis, normal, 2.2, ref, high, trim, 0.055)
            for side in (-1, 1):
                _panel(p.glass, mid + axis * side * 0.45, axis, normal, 0.84, ref, high - 0.22,
                       [0.035, 0.082, 0.11], 0.085)
            if not (framed and any(tags.get(k) == "yes" for k in ("mapgen:porch", "mapgen:canopy"))) and all(free(*(mid + axis * u + normal * 0.9)) for u in (-1.1, 0, 1.1)):
                layers.add_oriented_box(p.trim, mid + normal * 0.45, axis, 1.1, 0.45,
                                        high - 0.12, high, trim, bottom=True)
            p.count(kind + "_entrance")
            p.count("public_entry_" + door[2])
    return p
