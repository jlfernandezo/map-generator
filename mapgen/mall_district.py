"""Fachadas, galerías y espacio público de conjuntos comerciales sobre geometría OSM."""
from __future__ import annotations

import numpy as np
from shapely import Point, Polygon, STRtree
from shapely.geometry.polygon import orient

from . import iconic, mall_access, props, streetlife, streets
from .layers import add_oriented_box as block, parse_colour
from .osm import parse_length

FRAME = np.array([.64, .66, .66])
INK = np.array([.038, .052, .064])
GLASS = np.array([.085, .225, .31])
LEAF = props._icosphere(0)


def frame(ring, point, span):
    at = ring.project(point)
    a, b = [np.asarray(ring.interpolate((at + t) % ring.length).coords[0]) for t in (-span, span)]
    axis = b - a
    length = np.linalg.norm(axis)
    if length < 1:
        return None
    axis /= length
    return np.asarray(ring.interpolate(at).coords[0]), axis, np.array([axis[1], -axis[0]])


def panel(mesh, mid, axis, width, low, high, colour):
    a, b = mid - axis * width / 2, mid + axis * width / 2
    iconic.quad(mesh, [[*a, low], [*b, low], [*b, high], [*a, high]], colour)


def wings(p, poly, parent, tags, top, hf, closed):
    """Paños de esquina y alas. No revestir cortes del mapa ni medianeras interiores."""
    tint = parse_colour(tags.get("building:colour"))
    if tint is None:
        tint = FRAME * .85
    glass = tags.get("building:material") == "glass"
    ring = np.asarray(orient(poly, 1).exterior.coords)
    budget = 90
    for a, b in zip(ring[:-1], ring[1:]):
        length = np.linalg.norm(b - a)
        mid = (a + b) / 2
        if length < 10 or parent.exterior.distance(Point(mid)) > .3 or budget < 2:
            continue
        axis = (b - a) / length
        out = np.array([axis[1], -axis[0]])
        if closed(Point(mid + out * 1.1)):
            continue
        low = float(hf.sample(*mid)) + 4.6
        if top < low + 2:
            continue
        n = min(budget, max(2, round(length / (4 if glass else 7))))
        budget -= n
        step = length / n
        for i in range(n):
            c = a + axis * (i + .5) * step
            if closed(Point(c + out * .95)):
                continue
            pane = glass or i in (0, n - 1)
            colour = GLASS * (1 + .19 * (i % 3)) if pane else tint * (.88 + .06 * (i % 4))
            panel(p.trim, c + out * .44, axis, step - .06, low, top, colour)
            block(p.trim, c + out * .56 - axis * (step / 2 - .13), axis,
                  .085 if glass else .16, .19, low, top + .22, FRAME if glass else tint * 1.35)
        for z in np.linspace(low, top, min(9, max(3, round((top - low) / 3.5) + 1))):
            block(p.trim, mid + out * .52, axis, length / 2, .28, z - .11, z + .1,
                  FRAME if z < top else INK, bottom=True)
        block(p.trim, mid + out * .5, axis, length / 2, .73, top + .12, top + .46, FRAME, bottom=True)
        p.count("mall_wings_estimated")


def portal(p, point, ring, ground, top, tags, sign):
    """Pórtico según planta, altura disponible y observaciones opcionales de referencia."""
    style = tags.get("mapgen:mall_portal", "glass")
    half = np.clip((parse_length(tags.get("mapgen:portal_width")) or 14) / 2, 4, 16)
    axes = frame(ring, point, half)
    if axes is None or top - ground < 6:
        return
    mid, axis, out = axes
    # Reducir el frente en curvas fuertes. Evitar un paño flotante sobre el patio.
    while half > 4 and any(ring.distance(Point(mid + axis * s * half)) > 1.8 for s in (-1, 1)):
        half -= 1
    z = ground + 4.55
    cap = min(top + .85, ground + 21)
    colour = parse_colour(tags.get("building:colour"))
    jamb = FRAME if colour is None else colour
    centre = mid + out * 1.05
    cols = max(4, round(half * .84))
    rows = min(7, max(2, round((cap - z) / 2.7)))
    for r in range(rows):
        lo = z + (cap - z) * r / rows
        hi = z + (cap - z) * (r + 1) / rows
        for i in range(cols):
            c = centre + axis * half * ((2 * i + 1) / cols - 1)
            panel(p.trim, c, axis, 2 * half / cols, lo, hi,
                  GLASS * (.48 + 1.45 * r / rows + .12 * ((i * 7 + r) % 3)))
        panel(p.trim, centre + out * .04, axis, half * 2, lo, lo + .095, INK)
    for x in np.linspace(-half, half, cols + 1):
        block(p.trim, centre + axis * x, axis, .055, .105, z, cap, INK)
    for side in (-1, 1):
        block(p.trim, mid + axis * side * half + out * .55, axis, .35, .82,
              ground - .4, cap + .45, jamb)
    block(p.trim, centre, axis, half + .8, 1.3, cap, cap + .42, jamb, bottom=True)
    if style == "arch":
        for start in (-half, 0):
            for side in (-1, 1):
                line = [[*(centre + out * .44 + axis * (start + half / 2 + side * half / 2 * np.cos(t))),
                         ground + 6.3 * np.sin(t)] for t in np.linspace(0, np.pi / 2, 9)]
                props.tube(p.trim, line, .45, 6, jamb)
    elif style == "arcade":
        for x in np.linspace(-half, half, 6):
            block(p.trim, centre + axis * x, axis, .105, .42, z, cap + 1, FRAME)
    if sign:
        width = min(half * 1.55, 15)
        height = min(width * .2, (cap - z) * .5)
        sign(centre + out * .25, axis, out, width, cap - height - .65, height)
        p.count("mall_identification")
    p.count("mall_portals_estimated")


def court(p, centre, axis, out, ground, hf, blocked, paths, rng):
    """Plaza escalonada hacia la acera. La franja central queda libre de jardineras."""
    length = 0
    for i in range(1, 13):
        if blocked(Point(centre + out * i).buffer(1.7)):
            break
        length = i
    if length >= 3:
        for i in range(length):
            a, b = centre + out * i, centre + out * (i + 1)
            corners = [a - axis * 1.65, b - axis * 1.65, b + axis * 1.65, a + axis * 1.65]
            pts = [[*c, float(hf.sample(*c)) + .155] for c in corners]
            iconic.quad(p.trim, pts, FRAME * (.85 if i % 3 else .62))
        p.count("mall_approaches_estimated")
    for s in (-1, 1):
        for d in (6, 12):
            c = centre + out * d + axis * s * 7
            area = Point(c).buffer(2.05)
            if blocked(area) or len(paths.query(area, predicate="intersects")):
                continue
            z = float(hf.sample(*c))
            block(p.trim, c, axis, 1.85, .69, z - .35, z + .62, FRAME)
            block(p.trim, c, axis, 1.7, .58, z + .62, z + .66, INK)
            for x in (-1.1, 0, 1.1):
                props.blob(p.trim, [*(c + axis * x), z + .95], [.66, .61, .5], rng,
                           [.16, .32, .055], sphere=LEAF)
            block(p.trim, c - out * .78, axis, 1.85, .22, z + .52, z + .64, [.34, .18, .09])
            p.count("mall_planters_estimated")


class District:
    def __init__(self, features, records, rules):
        self.sites = {}
        self.links = set()
        self.signs = {}
        parents = [f for f in features if f.kind == "building" and mall_access.eligible(f.tags)]
        if not parents:
            return
        tree = STRtree([f.geom for f in parents])
        for i, rec in enumerate(records):
            f = rec["feat"]
            if rec.get("skip") or rec["min_height"] > 0 or rec["height"] < 6:
                continue
            if f.kind == "building" and mall_access.eligible(f.tags) and rec.get("iconic") == "mall":
                self.sites[i] = f
            elif (f.kind == "building_part" and not rec.get("iconic") and not f.tags.get("amenity")
                  and f.tags.get("shop") in (None, "mall") and f.tags.get("building:part") not in ("roof", "parking")):
                for j in tree.query(rec["poly"].representative_point(), predicate="within"):
                    self.sites[i] = parents[j]
                    break
        self.roads = []
        self.walks = []
        self.skywalks = []
        for f in features:
            if f.kind != "road":
                continue
            way = streets.classify_way(f, rules)
            if not way:
                continue
            if way.kind == "road":
                self.roads.append(way.line.buffer(way.width / 2))
            elif f.tags.get("bridge") == "yes":
                ends = [Point(f.geom.coords[k]) for k in (0, -1)]
                if all(any(parents[j].geom.exterior.distance(pt) < .3 for j in tree.query(pt.buffer(.3))) for pt in ends):
                    self.skywalks.append(f)
            else:
                self.walks.append(way.line)
        self.carriage = STRtree(self.roads)
        self.paths = STRtree(self.walks)

    def labels(self, entries, texts, seeds, limit):
        for i, site in self.sites.items():
            name = site.tags.get("mapgen:mall_sign")
            node = site.tags.get("mapgen:mall_node")
            if name and any(str(k) == node for k, _, _ in entries.get(i, [])) and len(texts) < limit:
                self.signs[i] = len(texts)
                texts.append(name[:36])
                seeds.append((.018, .026, .038))
        self.total = len(texts)

    def label(self, i, mesh):
        if i in self.signs:
            uv = streetlife.sign_uv(self.signs[i], self.total)
            return lambda c, a, o, w, z, h: streetlife.add_sign(mesh(), c, a, o, w, z, uv, tall=h)

    def decorate(self, i, rec, p, entries, hf, top, clear, sign, roads):
        site = self.sites[i]
        poly = rec["poly"]
        tags = site.tags | rec["feat"].tags
        ring = orient(poly, 1).exterior
        wings(p, poly, site.geom, tags, top, hf, lambda g: not clear(g))
        rng = np.random.default_rng(abs(site.osm_id))
        for key, point, data in entries:
            ground = float(hf.sample(point.x, point.y))
            mall_access.draw(p, poly, ground, top, [(0, point, data)], True, clear)
            matched = tags.get("mapgen:mall_node") == str(key)
            portal(p, point, ring, ground, top, tags if matched else {}, sign if matched else None)
            p.count("mall_photo_matched" if matched else "mall_portal_fallback")
            axes = frame(ring, point, 3)
            if axes and roads:
                court(p, *axes, ground, hf, lambda g: not clear(g) or poly.intersects(g)
                      or len(self.carriage.query(g, predicate="intersects")), self.paths, rng)
        if roads:
            for f in self.skywalks:
                if f.osm_id in self.links or min(poly.exterior.distance(Point(f.geom.coords[k])) for k in (0, -1)) > .3:
                    continue
                self.links.add(f.osm_id)
                skywalk(p, f, hf)


def skywalk(p, feature, hf):
    """Un solo tablero elevado de fachada a fachada, con la directriz completa del puente."""
    line = feature.geom
    width = np.clip(parse_length(feature.tags.get("width")) or 3.4, 1.8, 8)
    xy = np.asarray(line.coords)
    deck = max(hf.sample(xy[:, 0], xy[:, 1])) + 5.9
    for a, b in zip(xy[:-1], xy[1:]):
        length = np.linalg.norm(b - a)
        if length < .1:
            continue
        axis = (b - a) / length
        out = np.array([axis[1], -axis[0]])
        mid = (a + b) / 2
        block(p.solid, mid, axis, length / 2 + .12, width / 2, deck - .48, deck, FRAME, bottom=True)
        for s in (-1, 1):
            c = mid + out * s * width / 2
            block(p.trim, c, axis, length / 2, .085, deck + 1.1, deck + 1.22, INK)
            panel(p.trim, c, axis * s, length, deck, deck + 1.1, GLASS)
            for x in np.linspace(-length / 2, length / 2, max(2, round(length / 3))):
                block(p.trim, c + axis * x, axis, .055, .11, deck, deck + 1.1, FRAME)
    p.count("mall_skywalks_osm")
