"""Fachadas y remates de templos con datos parciales. Coordenadas ENU, metros."""
import math

import numpy as np
from shapely.geometry import Point
from shapely.geometry.polygon import orient

from . import iconic as ic
from .layers import add_oriented_box, parse_colour, parse_length

KINDS = {"church", "orthodox", "mosque", "synagogue"}
COMPASS = "N NE E SE S SW W NW".split()


def bearing(value):
    text = str(value).strip().upper()
    try:
        degrees = COMPASS.index(text) * 45 if text in COMPASS else float(text.rstrip("°"))
    except ValueError:
        return None
    if 0 <= degrees <= 360:
        angle = math.radians(degrees)
        return np.array([math.sin(angle), math.cos(angle)])


def faces(poly, direction, road):
    """Aristas reales, en orden de preferencia. El eje horizontal apunta a la derecha desde fuera."""
    ring = np.array(orient(poly).exterior.coords)
    centre = np.array(poly.centroid.coords[0])
    if direction is None:
        _, axis, *_ = ic._rectangle_axes(poly)
        direction = axis * ic.front_sign(poly, road)
    rows = []
    for a, b in zip(ring, ring[1:]):
        length = np.linalg.norm(b - a)
        if length < 3:
            continue
        axis = (b - a) / length
        normal = np.array([axis[1], -axis[0]])
        mid = (a + b) * .5
        score = normal @ direction + .12 * min(1, length / 12)
        rows.append((score, (mid - centre) @ direction, length, mid, normal, axis))
    return sorted(rows, key=lambda row: row[:3], reverse=True)


def _opening(p, mid, normal, axis, z, width, height, style, door=False):
    for d, w, h, mesh, color in ((.06, width + .28, height + .16, p.trim, ic.STONE),
                                 (.095, width, height, p.trim if door else p.glass, ic.DARK)):
        c = mid + normal * d
        if style in ("round", "pointed"):
            ic.arch_opening(mesh, c - normal * .06, normal, axis, z, w, h, color, style == "pointed")
        else:
            a, b = c - axis*w/2, c + axis*w/2
            ic.quad(mesh, [[*a, z], [*b, z], [*b, z+h], [*a, z+h]], color)
    if door:
        add_oriented_box(p.trim, mid + normal*.12, axis, .045, .045, z, z + height*.8, ic.STONE)
    p.count("portals" if door else "temple_windows")


def _tower(p, poly, front, ref, eave, top, height, count, muslim, colour, cap):
    _, _, length, mid, normal, axis = front
    half = min(3.6, length * (.11 if muslim else .15), .22 * (height - top))
    if half < .75:
        return
    # Un campanario central integra el portal. El minarete flanquea el acceso.
    offsets = [-1, 1] if count == 2 else [-1] if muslim else [0]
    for sign in offsets:
        centre = mid + axis * sign * (length/2 - half - .1) - normal * half
        footprint = ic.square(centre, axis, half)
        if not poly.buffer(.02).covers(footprint):
            continue
        shoulder = height - min((height - top)*.6, half*4)
        if muslim:
            ic.lathe(p.solid, centre, ref, [(0, half), (shoulder-ref, .82*half)], 10, colour)
            ic.lathe(p.solid, centre, shoulder-.65, [(0, half), (.4, 1.35*half), (.7, 1.35*half)], 10, colour)
            ic.lathe(p.solid, centre, shoulder, [(0, half), (height-shoulder, .025)], 10, cap)
            p.count("minarets")
        else:
            p.towers.append((footprint, eave, shoulder))
            ic.openings(p.trim, footprint, shoulder-half*1.35, shoulder-.45, ic.DARK, per_side=2 if half > 2 else 1)
            ic.ledge(p.trim, footprint, shoulder-half*1.45, .16, .23, ic.STONE)
            ic.ledge(p.trim, footprint, eave+.25, .18, .25, ic.STONE)
            ic.ledge(p.trim, footprint, shoulder-.3, .16, .25, ic.STONE)
            ic.flat_cap(p.solid, footprint, shoulder, cap)
            cross = min(1.4, half*.5)
            ic.lathe(p.solid, centre, shoulder, [(0, half), (height-shoulder-cross, .025)], 8, cap)
            ic.cross(p.metal, centre, height-cross, cross, ic.DARK, axis)
            p.count("bell_towers")


def decorate(kind, poly, ref, eave, top, tags, colour, family, road, mapped, details, country="", context=None, accesses=(), photo=None, views=()):
    """Solo inventa proporciones entre las cotas indicadas. No replica el edificio por nombre."""
    p = ic.Pieces()
    direction = bearing(tags.get("entrance:direction"))
    rows = faces(poly, direction, road)
    if not rows or eave - ref < 2.5:
        return p
    _, _, length, mid, normal, axis = rows[0]
    muslim = kind == "mosque"
    cap = parse_colour(tags.get("mapgen:dome_colour") or tags.get("roof:colour"))
    if cap is None:
        cap = ic.roof_tint(tags)
    if cap is None:
        cap = (ic.TURQUOISE if country in ic.PERSIAN_LANDS else ic.LEAD) if muslim else ic.SLATE
    from . import temple_grounds as grounds, temple_survey
    marks = temple_survey.read(tags)
    if marks:
        front = grounds.Wall(p, rows[0], ref)
        sampled = parse_colour(tags.get("mapgen:sample_srgb"))
        if sampled is not None:
            colour = colour*.77 + sampled*.23
    tower = parse_length(tags.get("tower:height"))
    count = {"1": 1, "2": 2, "0": 0}.get(tags.get("mapgen:towers"), int(bool(tower or tags.get("tower") == "yes")))
    if count and not mapped and tags.get("tower") != "no" and not (muslim and tags.get("minaret") == "no"):
        z = ref + tower if tower else top + min(24, top-ref)
        if marks and any(m[0] == "tower" for m in marks):
            grounds.crowns(front, poly, marks, eave, top, cap, colour, tags, muslim, context)
        elif top + 3 < z <= ref + 300:
            _tower(p, poly, rows[0], ref, eave, top, z, count, muslim, colour, cap)
    dome = parse_length(tags.get("mapgen:dome_height"))
    if dome and top+1 < ref+dome <= ref+200 and tags.get("roof:shape") not in ("dome", "onion"):
        centre = np.array(poly.centroid.coords[0])
        if not muslim:
            centre -= normal * .45 * ((mid-centre) @ normal)
        point = Point(centre)
        radius = min(14, point.distance(poly.boundary)*.68, (ref+dome-top)*.8)
        if poly.contains(point) and radius > 1:
            drum = ref + dome - radius
            ic.lathe(p.solid, centre, eave, [(0, radius), (drum-eave, radius)], 16, colour)
            ic.lathe(p.solid, centre, drum, ic.dome_profile(radius, 7), 16, cap)
            if details and drum-top > 1.5 and not (marks and muslim):
                for angle in np.arange(16) * math.pi/8 + math.pi/16:
                    face = np.array([math.cos(angle), math.sin(angle)])
                    wall = centre + face*radius*math.cos(math.pi/16)
                    ic.arch_opening(p.trim, wall, face, [-face[1], face[0]], top+.24*(drum-top),
                                    min(radius*.18, 1.1), .62*(drum-top), ic.DARK)
                ic.lathe(p.trim, centre, drum-.25, [(0, radius), (.25, radius+.2)], 16, ic.STONE, cap=False)
            p.count("domes")
    if marks:
        p.count("surveyed_temples")
        if details:
            rise, reach = grounds.approach(front, poly, tags, marks, context, details)
            grounds.frontage(front, marks, tags, eave-ref, rise, reach, colour, cap)
            grounds.returns(p, rows, ref, eave-ref, tags, colour, cap, context.space(poly)[0] if context else None)
        return p
    if not details:
        return p

    if views:
        from . import temple_access
        temple_access.decorate(p, accesses, ref, eave, family, context)
        temple_access.recesses(p, views, ref, eave, accesses)
        return p

    span = eave - ref
    style = tags.get("mapgen:windows", "pointed" if family == "gothic" else "rect")
    tiers = 2 if tags.get("mapgen:tiers") == "2" and span >= 6 else 1
    step = span / tiers
    doors = {"2": 2, "3": 3}.get(tags.get("mapgen:portals"), 1)
    spacing = min(3.8, length * (.38 if count else .85) / doors)
    if spacing < 1.65:
        doors, spacing = 1, min(3, .7 * length)
    if accesses:
        from . import temple_access
        temple_access.decorate(p, accesses, ref, eave, family, context)
    for i in range(0 if p.counts.get("path_linked_portals") or p.counts.get("node_linked_portals") else doors):
        loc = mid + axis * (i - (doors-1)/2) * spacing
        _opening(p, loc, normal, axis, ref, spacing*.7, min(4.8, step*.78), style, True)
    if p.towers and len(p.towers) == 2:
        for sign in (-1, 1):
            loc = mid + axis * sign * (length/2 - math.sqrt(p.towers[0][0].area)/2 - .1)
            for tier in range(2):
                _opening(p, loc, normal, axis, ref + (.12+tier*.45)*span, min(length*.1, 1.9),
                         .31*span, style)
        if span > 8 and tags.get("mapgen:oculus") == "yes":
            radius = min(span*.115, length*.09)
            ic.disc(p.trim, mid, normal, axis, ref+span*.68, radius+.18, ic.STONE)
            ic.disc(p.glass, mid+normal*.04, normal, axis, ref+span*.68, radius, ic.DARK)
            p.count("rose_windows")
    # Presupuesto por edificio independiente de la cantidad de nodos del contorno.
    for index, (_, _, size, origin, face, along) in enumerate(rows[:12]):
        if index == 0 and count:
            continue
        ratio = photo.get("window_ratio") if photo else None
        pitch = max(2.5,min(5,step*.52)) if ratio is not None else 3.4
        bays = min(9, int(size/pitch))
        for j in range(bays):
            offset = ((j+.5)/bays-.5)*size
            for level in range(tiers):
                if not index and not level and abs(offset) < spacing*doors/2 + 1:
                    continue
                if p.counts.get("temple_windows", 0) >= 36:
                    return p
                loc = origin + along * offset
                width = min(1.7, step*.32)
                if ratio is not None:
                    width = min(step*.38, pitch*.72, max(.5,ratio*pitch/.62))
                if not level and any(np.linalg.norm(loc-a.point) < (width+a.width)*.5+.25 for a in accesses):
                    continue
                z = ref + (level+.19)*step
                _opening(p, loc, face, along, z, width, step*.62, style)
                add_oriented_box(p.trim, loc + face*.09, along, width*.62, .11, z-.12, z, ic.STONE)
    return p


def applies(kind, tags, family):
    if kind not in KINDS:
        return False
    if any(key in tags for key in ("mapgen:survey", "mapgen:windows", "mapgen:towers", "mapgen:dome_height", "mapgen:portals")):
        return True
    if kind == "mosque":
        return (tags.get("minaret") == "no" or tags.get("tower") == "no"
                or tags.get("roof:shape") in ("dome", "onion") or bool(tags.get("tower:height")))
    if kind == "synagogue":
        return True
    return kind == "church" and family is None and tags.get("building") in ("church", "chapel")
