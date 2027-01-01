"""Fachadas, galerías y espacio público de conjuntos comerciales sobre geometría OSM."""
from __future__ import annotations

import numpy as np
from shapely import Point, Polygon, STRtree
from shapely.geometry.polygon import orient

from . import iconic, mall_access, mall_views, props, streetlife, streets
from .layers import add_oriented_box as block, parse_colour
from .osm import parse_length

FRAME = np.array([.64, .66, .66])
INK = np.array([.038, .052, .064])
GLASS = np.array([.085, .225, .31])
LEAF = props._icosphere(0)


def frame(ring, point, span):
    at = ring.project(point)
    def along(t):
        distance = (at + t) % ring.length if ring.is_ring else np.clip(at + t, 0, ring.length)
        return np.asarray(ring.interpolate(distance).coords[0])
    a, b = along(-span), along(span)
    axis = b - a
    length = np.linalg.norm(axis)
    if length < (1 if ring.is_ring else .02):
        return None
    axis /= length
    return np.asarray(ring.interpolate(at).coords[0]), axis, np.array([axis[1], -axis[0]])


def panel(mesh, mid, axis, width, low, high, colour):
    a, b = mid - axis * width / 2, mid + axis * width / 2
    iconic.quad(mesh, [[*a, low], [*b, low], [*b, high], [*a, high]], colour)


def continuous_edge(edges, index):
    """Una sombra aislada no basta para alterar la silueta."""
    return any(j in edges and abs(edges[index]["edge_m"] - edges[j]["edge_m"]) <= 1
               for j in (index - 1, index + 1))


def wings(p, poly, parent, tags, top, hf, closed, podium=None, views=None, index=None):
    """Paños de esquina y alas. No revestir cortes del mapa ni medianeras interiores."""
    tint = parse_colour(tags.get("building:colour") or tags.get("mapgen:mall_wall"))
    if tint is None:
        tint = FRAME * .85
    glass = podium is not None or tags.get("building:material") == "glass"
    ring = np.asarray(orient(poly, 1).exterior.coords)
    budget = 90
    for a, b in zip(ring[:-1], ring[1:]):
        length = np.linalg.norm(b - a)
        mid = (a + b) / 2
        if length < 10 or parent.exterior.distance(Point(mid)) > .3 or budget < 2:
            continue
        axis = (b - a) / length
        out = np.array([axis[1], -axis[0]])
        if podium is None and closed(Point(mid + out * 1.1)):
            continue
        low = podium if podium is not None else float(hf.sample(*mid)) + 4.6
        if top < low + 2:
            continue
        n = min(budget, max(2, round(length / (4 if glass else 7))))
        budget -= n
        step = length / n
        observed = {}
        spans = {}
        rhythm = None
        if views and podium is None and not tags.get("building:colour"):
            for i in range(n):
                c = a + axis * (i + .5) * step
                if closed(Point(c + out * .95)):
                    continue
                samples = views.span(index, c, axis, out, step, top - low + 4.6)
                if samples:
                    p.count("mall_bands_observed", len(samples))
                    spans[i] = samples
                    observed[i] = np.median([v for _, _, v in samples], axis=0)
            if len(observed) >= max(3, n * .35):
                rhythm = views.rhythm(index, mid, axis, out, length)
        edges = {}
        if not rhythm and not glass and top - low > 4:
            for i in observed:
                c = a + axis * (i + .5) * step
                if not closed(Point(c + out * 1.5)):
                    vote = views.setback(index, c, axis, out, min(20, step * 3))
                    if vote:
                        edges[i] = vote
        if rhythm:
            pitch, fraction, wall, start = rhythm
            sill = min(top, low + max(0., (start or 4.6) - 4.6))
            p.count("mall_rhythm_estimated")
            # El paso y el contraste proceden de vistas. Profundidad y fase son aproximaciones.
            bands = np.arange(sill, top - pitch * .75, pitch)[:22]
            p.count("mall_rhythm_extrapolated", sum(
                1 for i in range(n) for z in bands
                if not any(lo <= z - low + 4.6 <= hi for lo, hi, _ in spans.get(i, ()))))
        else:
            bands = np.linspace(low, top, min(14, max(3, round((top - low) / 3.5) + 1)))
        for i in range(n):
            c = a + axis * (i + .5) * step
            if podium is None and closed(Point(c + out * .95)):
                continue
            pane = glass or (n >= 4 and i in (0, n - 1))
            colour = GLASS * (1 + .19 * (i % 3)) if pane else tint * (.88 + .06 * (i % 4))
            if rhythm:
                # Fachada continua, con paños retraídos entre antepechos de altura variable.
                shade = observed.get(i, wall * .6)
                panel(p.trim, c + out * .44, axis, step - .04, low, top, shade)
                if sill > low + .5:
                    # Zócalo sin repetición. Mantener el material del cuerpo y su carpintería.
                    panel(p.trim, c + out * .48, axis, step - .05, low, sill, .6 * shade + .4 * colour)
                    panel(p.trim, c + out * .56, axis, .09, low, sill, INK)
                    block(p.trim, c + out * .62 - axis * (step / 2 - .09), axis,
                          .075, .23, low, sill, wall)
                for z in bands:
                    lintel = z + pitch * (1 - fraction)
                    panel(p.trim, c + out * .66, axis, step - .025, z, lintel, wall * .7 + shade * .3)
                    panel(p.trim, c + out * .53, axis, .13, lintel, min(top, z + pitch), INK)
                continue
            if i in edges:
                vote = edges[i]
                edge = vote["edge_m"]
                if continuous_edge(edges, i):
                    views.setbacks.append(vote)
                    # La sombra sitúa el cambio vertical, no mide la profundidad del vuelo.
                    base = low - 4.6 + edge
                    tone = observed[i]
                    block(p.trim, c + out * .9, axis, step / 2, .54, base, base + .48,
                          tone * .88, bottom=True)
                    block(p.trim, c + out * .78, axis, step / 2 - .035, .48,
                          base + .48, top - .26, tone, bottom=True)
                    block(p.trim, c + out * 1.32, axis, step / 2, .13, top - .6, top, INK)
                    for side in (-1, 1):
                        post = c + out * 1.36 + axis * side * (step / 2 - .14)
                        block(p.trim, post, axis, .08, .16, base + .45, top - .25, tone * .6)
                    p.count("mall_setbacks_estimated")
                    continue
            panel(p.trim, c + out * .44, axis, step - .06, low, top, colour)
            # Una muestra aislada no justifica teñir la altura completa de una torre.
            for z0, z1, rgb in spans.get(i, ()):
                panel(p.trim, c + out * .48, axis, step - .06, low + z0 - 4.6, low + z1 - 4.6,
                      .45 * colour + .55 * rgb)
            block(p.trim, c + out * .56 - axis * (step / 2 - .13), axis,
                  .085 if glass else .16, .19, low, top + .22, FRAME if glass else tint * 1.35)
        if rhythm and sill > low + .5:
            block(p.trim, mid + out * .64, axis, length / 2, .32, sill - .26, sill, INK, bottom=True)
            for line in np.arange(low + 1.6, sill - .3, 1.6):
                panel(p.trim, mid + out * .54, axis, length, line, line + .08, INK)
        for z in bands:
            if rhythm:
                block(p.trim, mid + out * .55, axis, length / 2, .17, z - .05, z + .05,
                      wall * .72, bottom=True)
                continue
            if podium is not None and z < top:
                panel(p.trim, mid + out * .48, axis, length, z, z + 1.32, FRAME)
            block(p.trim, mid + out * .52, axis, length / 2, .28, z - .11, z + .1,
                  FRAME if z < top else INK, bottom=True)
        block(p.trim, mid + out * .5, axis, length / 2, .73, top + .12, top + .46, FRAME, bottom=True)
        p.count("mall_wings_estimated")


def portal(p, point, ring, ground, top, tags, sign, roof=None):
    """Pórtico según planta, altura disponible y observaciones opcionales de referencia."""
    style = tags.get("mapgen:mall_portal", "glass")
    ratio = parse_length(tags.get("mapgen:portal_ratio"))
    half = np.clip((ratio * (top - ground) if ratio else 14) / 2, 4, 16)
    axes = frame(ring, point, min(half, 4))
    if axes is None or top - ground < 6:
        return
    mid, axis, out = axes
    # Reducir el frente en curvas fuertes. Evitar un paño flotante sobre el patio.
    while half > 4 and any(ring.distance(Point(mid + axis * s * half)) > .68 for s in (-1, 1)):
        half -= 1
    if roof is not None:
        # Borde de la cubierta enfrentado a la salida, conservando la huella de la galería.
        vertices = np.array(orient(roof.geom, 1).exterior.coords)
        a, b = max(zip(vertices[:-1], vertices[1:]), key=lambda pair: np.dot((pair[0]+pair[1])/2-mid, out))
        half = np.linalg.norm(b-a) / 2
        if half < 2:
            return
        mid, axis = (a+b)/2, (b-a)/(2*half)
        out = np.array([axis[1], -axis[0]])
        top = ground + (parse_length(roof.tags.get("height")) or half * 2 / max(.5, ratio or 1))
    z = ground + (6.3 if style == "arch" else 4.55)
    cap = min(top + .85, ground + 21)
    if cap < z + .7:
        return
    colour = parse_colour(tags.get("mapgen:mall_wall") or tags.get("building:colour"))
    glass = parse_colour(tags.get("mapgen:mall_glass"))
    if glass is None:
        glass = GLASS
    jamb = FRAME if colour is None else colour
    centre = mid + out * 1.05
    cols = int(np.clip(parse_length(tags.get("mapgen:mall_bays")) or max(4, round(half * .84)), 2, 16))
    rows = min(7, max(2, round((cap - z) / 2.7)))
    for r in range(rows):
        lo = z + (cap - z) * r / rows
        hi = z + (cap - z) * (r + 1) / rows
        for i in range(cols):
            c = centre + axis * half * ((2 * i + 1) / cols - 1)
            panel(p.trim, c, axis, 2 * half / cols, lo, hi,
                  glass * (.48 + 1.45 * r / rows + .12 * ((i * 7 + r) % 3)))
        panel(p.trim, centre + out * .04, axis, half * 2, lo, lo + .095, INK)
    for x in np.linspace(-half, half, cols + 1):
        block(p.trim, centre + axis * x, axis, .22 if style == "arch" else .055, .105, z, cap,
              jamb if style == "arch" else INK)
    for side in (-1, 1):
        block(p.trim, mid + axis * side * half + out * .55, axis, .35, .82,
              ground - .4, cap + .45, jamb)
    block(p.trim, centre, axis, half + .8, 1.3, cap, cap + .42, jamb, bottom=True)
    if style == "arch":
        block(p.trim, centre, axis, half, .46, z - .36, z + .42, jamb)
        for start in (-half, 0):
            for side in (-1, 1):
                line = [[*(centre + out * .44 + axis * (start + half / 2 + side * half / 2 * np.cos(t))),
                         ground + 6.3 * np.sin(t)] for t in np.linspace(0, np.pi / 2, 9)]
                for a, b in zip(line[:-1], line[1:]):
                    props.tube(p.trim, [a, b], .46, 8, jamb, cap=True)
    elif style == "arcade":
        for x in np.linspace(-half, half, 6):
            block(p.trim, centre + axis * x, axis, .105, .42, z, cap + 1, FRAME)
        block(p.trim, centre + out * 1.8, axis, half + 2, 2.1, z - .35, z, FRAME, bottom=True)
        for side in (-1, 1):
            props.tube(p.trim, [[*(centre + out * 3 + axis * side * (half + 1)), h]
                                for h in (ground - .3, z)], .21, 8, FRAME)
    if sign:
        width = min(half * 1.55, 15)
        height = min(width * .2, (cap - z) * .5)
        sign_z = cap + .4 if style == "arch" else z + (cap - z) * .44
        sign(centre + out * .66, axis, out, width, sign_z, height)
        p.count("mall_identification")
    p.count("mall_portals_estimated")


def court(p, centre, axis, out, ground, hf, blocked, paths, rng):
    """Plaza escalonada hacia la acera. La franja central queda libre de jardineras."""
    length = 0
    for i in range(1, 13):
        strip = Polygon([centre + out * y + axis * x for x, y in
                         [(-1.65, i - .65), (1.65, i - .65), (1.65, i), (-1.65, i)]])
        if blocked(strip):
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


def raised_access(point, corridors, bridges):
    for corridor in corridors:
        if corridor.geom.distance(point) > .2:
            continue
        for link in bridges:
            if (link.tags.get("layer") == corridor.tags.get("layer")
                    and min(point.distance(Point(link.geom.coords[k])) for k in (0, -1)) < 4):
                return link


class District:
    def __init__(self, features, records, rules, osm=None, projection=None):
        self.sites = {}
        self.views = mall_views.Views(self.sites, records)
        self.roofs = [f for f in features if f.kind == "building" and f.tags.get("building") == "roof"]
        self.podium = {}
        self.links = set()
        self.signs = {}
        parents = [f for f in features if f.kind == "building" and mall_access.eligible(f.tags)]
        self.excluded = mall_access.conflicts(records, [f.geom for f in parents], osm or {}, projection)
        if not parents:
            return
        tree = STRtree([f.geom for f in parents])
        for i, rec in enumerate(records):
            f = rec["feat"]
            if i in self.excluded or rec.get("skip") or rec["min_height"] > 0 or rec["height"] < 6:
                continue
            if f.kind == "building" and mall_access.eligible(f.tags) and rec.get("iconic") == "mall":
                self.sites[i] = f
            elif (f.tags.get("building") in ("office", "yes") and not f.tags.get("shop")
                  and rec.get("iconic") == "mall"):
                for j in tree.query(rec["poly"], predicate="within"):
                    levels = parse_length(parents[j].tags.get("building:levels"))
                    if levels and rec["height"] > levels * 3.2 + 5:
                        self.sites[i] = parents[j]
                        self.podium[i] = levels * 3.2
                        break
            elif (f.kind == "building_part" and not rec.get("iconic") and not f.tags.get("amenity")
                  and f.tags.get("shop") in (None, "mall") and f.tags.get("building:part") not in ("roof", "parking")):
                for j in tree.query(rec["poly"].representative_point(), predicate="within"):
                    self.sites[i] = parents[j]
                    break
        self.corridors = [f for f in features if f.kind == "road" and f.tags.get("highway") == "corridor"
                          and (parse_length(f.tags.get("layer")) or 0) > 0]
        self.raised = [f for f in features if f.kind == "road" and f.tags.get("bridge") == "yes"
                       and f.tags.get("highway") in ("footway", "pedestrian", "path")]
        self.ramps = []
        self.drawn_ramps = set()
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
                if (f.tags.get("highway") == "service" and f.tags.get("incline") not in (None, "0", "0%")
                        and f.tags.get("service") in ("driveway", "parking_aisle")):
                    self.ramps.append(way)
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
            if (name and site.tags.get("mapgen:mall_source") and site.tags.get("mapgen:mall_placement") != "estimated"
                    and any(str(k) == node for k, _, _ in entries.get(i, [])) and len(texts) < limit):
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
        upper = self.podium.get(i)
        if upper:
            upper += float(hf.sample(*poly.centroid.coords[0]))
        wings(p, poly, poly if upper else site.geom, tags, top, hf, lambda g: not clear(g), upper, self.views, i)
        rng = np.random.default_rng(abs(site.osm_id))
        uncertain = tags.get("mapgen:mall_placement") == "estimated"
        if uncertain and entries:
            p.count("mall_photo_placement_estimated")
        for key, point, data in entries:
            elevated = raised_access(point, self.corridors, self.raised)
            if elevated is not None:
                # Un corredor y una pasarela exterior en la misma capa indican un acceso elevado.
                # La cota real del tablero pertenece al motor vial. Evitar inventar una puerta a ras de calle.
                p.count("mall_upper_access_osm")
                self.views.accesses.append(dict(osm_id=site.osm_id, body_id=rec["feat"].osm_id,
                                                node=key, bridge=elevated.osm_id, elevation_m=None))
                continue
            ground = float(hf.sample(point.x, point.y))
            mall_access.draw(p, poly, ground, top, [(0, point, data)], True, clear)
            matched = not uncertain and tags.get("mapgen:mall_node") == str(key) and tags.get("mapgen:mall_source")
            roof = next((r for r in self.roofs if r.geom.distance(point) < .3 and 20 < r.geom.area < 500), None)
            portal(p, point, ring, ground, top, tags if matched else {}, sign if matched else None, roof if matched else None)
            p.count("mall_photo_matched" if matched else "mall_portal_fallback")
            axes = frame(ring, point, 3)
            if axes and roads:
                court(p, *axes, ground, hf, lambda g: not clear(g) or poly.intersects(g)
                      or len(self.carriage.query(g, predicate="intersects")), self.paths, rng)
        if roads and not upper:
            for way in self.ramps:
                if way.feature.osm_id not in self.drawn_ramps and way.line.distance(poly.exterior) < 1:
                    ramp_edges(p, way.line, way.width, hf)
                    self.drawn_ramps.add(way.feature.osm_id)
            for f in self.skywalks:
                if f.osm_id in self.links or min(poly.exterior.distance(Point(f.geom.coords[k])) for k in (0, -1)) > .3:
                    continue
                self.links.add(f.osm_id)
                skywalk(p, f, hf, self.carriage)


def ramp_edges(p, line, width, hf):
    """Bordes del acceso inclinado. La calzada y su rasante pertenecen al motor de calles."""
    samples = np.linspace(0, line.length, min(64, max(2, int(line.length / 2) + 1)))
    for sign in (-1, 1):
        rail = []
        for t in samples:
            point = line.interpolate(t)
            axes = frame(line, point, .25)
            if axes is None:
                continue
            centre, _, out = axes
            c = centre + sign * out * (width / 2 + .12)
            base = float(hf.sample(*c))
            rail.append([*c, base + .8])
            props.tube(p.trim, [[*c, base - .15], rail[-1]], .065, 5, INK)
        if len(rail) > 1:
            props.tube(p.trim, rail, .075, 6, FRAME)
            p.count("mall_ramp_edges_estimated")


def skywalk(p, feature, hf, carriage=None):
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
    if carriage is not None:
        for t in np.arange(14, line.length - 7, 21):
            point = line.interpolate(t)
            if not len(carriage.query(point.buffer(1.5), predicate="intersects")):
                base = float(hf.sample(point.x, point.y))
                props.tube(p.solid, [[point.x, point.y, base - .4], [point.x, point.y, deck]], .4, 8, FRAME)
    p.count("mall_skywalks_osm")
