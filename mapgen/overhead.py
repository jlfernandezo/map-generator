"""Cableado aéreo de barrio: postes de distribución por las veredas de las calles residenciales.

OSM casi nunca dibuja los postes de cada cuadra, pero en muchas ciudades del mundo son lo primero que se ve en
una calle de casas. Este módulo decide **dónde** la red de distribución es aérea y **dónde** van los postes; el
dibujo (postes, cables, transformadores, acometidas y tirantes) es el del tendido eléctrico de :mod:`mapgen.power`:
los postes salen como líneas ``power=minor_line`` más, marcadas ``generated=yes``.

Dónde hay red aérea (regla ``overhead_lines``), por celdas de 100 m (el barrio: la celda y sus vecinas):

* Si OSM trae postes (``power=pole``) o líneas de distribución aéreas cerca, sí.
* Si en la celda hay una calle o plaza peatonal, o un cable de distribución subterráneo (``power=cable`` o una
  línea con ``location=underground``), no: es un centro con red enterrada.
* En los países donde la baja tensión urbana va casi toda bajo tierra (Países Bajos, Alemania, Reino Unido…),
  no, salvo que OSM muestre lo contrario.
* Si no, según el barrio: edificación baja (casas) y no demasiado tupida, sí; torres o manzanas cerradas, no.

Dónde va cada poste: por una sola vereda (la que tiene más casas enfrente) de cada calle residencial o terciaria,
cada ~35 m, lejos de las esquinas, de los accesos de vehículos, de los paraderos y de los troncos de los árboles.
Si un farol ya está en ese tramo de vereda, el poste se pone en su lugar y la luminaria queda montada en él. Los
postes vecinos de una misma calle se unen con cables; en los cruces, el último de una calle se une con el poste más
cercano de la otra. Bajo los cables de energía, más abajo, van los de telecomunicaciones.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from . import luminaires
from .gltf import MeshBuilder
from .streetlife import fit_along, hits_trunk

# Países donde la red de baja tensión de las ciudades es subterránea casi siempre.
UNDERGROUND_LANDS = {"nl", "de", "be", "lu", "dk", "ch", "at", "gb", "se", "sg", "hk", "mo", "ae", "qa", "kw", "bh"}
ACCESS_HIGHWAYS = {"service", "footway", "path", "cycleway", "track", "steps", "bridleway"}
TELECOM_HEIGHTS = (5.7, 6.2)  # metros sobre el suelo: los cables de teléfono y fibra, bajo los de energía
TELECOM = (0.04, 0.04, 0.045)
CLOSURE = (0.12, 0.12, 0.13)


def _hash(value: int, salt: int) -> float:
    return ((int(value) * 2654435761 + salt * 40503) % 2**32) / 2**32


def _direction(line: LineString, at: float) -> tuple[float, float]:
    a = line.interpolate(max(0.0, at - 0.5))
    b = line.interpolate(min(line.length, at + 0.5))
    dx, dy = b.x - a.x, b.y - a.y
    norm = math.hypot(dx, dy) or 1.0
    return dx / norm, dy / norm


# ----------------------------------------------------------------------------------------- dónde es aérea


def is_distribution_cable(tags: dict) -> bool:
    """Un cable enterrado de media o baja tensión (no una línea de alta que entra a una subestación)."""
    volts = str(tags.get("voltage", "")).split(";")[0].strip()
    try:
        kv = float(volts) / (1000.0 if float(volts) > 1000 else 1.0)
    except ValueError:
        kv = 0.0
    return tags.get("power") == "minor_line" or kv <= 36.0


class Zones:
    """Qué celdas del mapa tienen red de distribución aérea. ``at(x, y)`` responde para un punto."""

    def __init__(self, rule: dict, country: str, urban: bool, buildings: list, overhead_evidence: list, underground_evidence: list,
                 bounds: tuple[float, float, float, float]):  # fmt: skip
        self.rule = rule
        self.cell = float(rule.get("cell", 100.0))
        self.mode = rule.get("enabled", "auto")
        self.x0, self.y0 = bounds[0], bounds[1]
        self.country = (country or "").lower()
        self.urban = urban
        reach = float(rule.get("evidence_reach", 150.0))
        self.near = shapely.STRtree([g.buffer(reach, quad_segs=4) for g in overhead_evidence]) if overhead_evidence else None
        self.inside_evidence = shapely.STRtree(overhead_evidence) if overhead_evidence else None
        self.under = shapely.STRtree(underground_evidence) if underground_evidence else None
        # Edificación por celda: superficie, alto medio ponderado y cuántos (por el centro de cada planta).
        self.built: dict[tuple[int, int], list[float]] = {}
        for poly, height in buildings:
            c = poly.centroid
            acc = self.built.setdefault(self.key(c.x, c.y), [0.0, 0.0, 0.0])
            acc[0] += poly.area
            acc[1] += poly.area * height
            acc[2] += 1
        self.cache: dict[tuple[int, int], bool] = {}

    def key(self, x: float, y: float) -> tuple[int, int]:
        return int(math.floor((x - self.x0) / self.cell)), int(math.floor((y - self.y0) / self.cell))

    def at(self, x: float, y: float) -> bool:
        k = self.key(x, y)
        if k not in self.cache:
            self.cache[k] = self._decide(k)
        return self.cache[k]

    def _decide(self, k: tuple[int, int]) -> bool:
        if self.mode is False or self.mode in ("no", "off", "false"):
            return False
        if self.mode is True or self.mode in ("yes", "on", "true"):
            return True
        cell = shapely.box(self.x0 + k[0] * self.cell, self.y0 + k[1] * self.cell, self.x0 + (k[0] + 1) * self.cell, self.y0 + (k[1] + 1) * self.cell)
        here = self.inside_evidence is not None and len(self.inside_evidence.query(cell, predicate="intersects")) > 0
        if here:
            return True  # los postes dibujados mandan
        if self.under is not None and len(self.under.query(cell, predicate="intersects")):
            return False  # zona peatonal o cable enterrado: red subterránea
        if self.near is not None and len(self.near.query(cell, predicate="intersects")):
            return True
        if not self.urban or self.country in UNDERGROUND_LANDS:
            return False
        # El barrio es la celda con sus ocho vecinas: así el borde de una celda no parte una cuadra en dos.
        area = weighted = count = 0.0
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                a, w, c = self.built.get((k[0] + i, k[1] + j), (0.0, 0.0, 0.0))
                area, weighted, count = area + a, weighted + w, count + c
        if count < int(self.rule.get("min_buildings", 4)):
            return False
        coverage, height = area / (9 * self.cell * self.cell), weighted / max(area, 1e-6)
        return height <= float(self.rule.get("max_height", 12.0)) and coverage <= float(self.rule.get("max_coverage", 0.55))


# ----------------------------------------------------------------------------------------- dónde va cada poste


def _crosses(line: LineString, p: Point, street: tuple[float, float], reach: float) -> bool:
    """Si ``line`` pasa a menos de ``reach`` de ``p`` atravesando la calle (no a lo largo de ella)."""
    if line.distance(p) > reach:
        return False
    at = line.project(p)
    dx, dy = _direction(line, at)
    return abs(dx * street[0] + dy * street[1]) < 0.87  # más de ~30° respecto de la calle


def plan(ways: list, zones: Zones, rule: dict, free, trunks=None, lamps=None, accesses=None, stops=None, junctions=None,
         houses=None, existing=None, blocked=None, pole_height: float = 9.0) -> dict:  # fmt: skip
    """Postes y vanos generados.

    ``ways`` son las calzadas (:class:`mapgen.streets.Way`); ``free(x, y)`` dice si un punto está libre (dentro del
    mapa, fuera de edificios y de la calzada); ``trunks`` (N×2) los troncos; ``lamps`` los faroles (x, y, giro);
    ``accesses`` líneas de entradas de vehículos y senderos; ``stops`` puntos de paraderos; ``junctions`` {(x, y):
    ancho} de los cruces; ``houses`` plantas de casas (para elegir la vereda); ``existing`` geometrías del tendido
    que OSM ya trae (ahí no se duplica); ``blocked(línea)`` si un cable chocaría con un edificio.

    Devuelve {"lines": [("minor_line", LineString, etiquetas)], "poles": [(Point, "pole", etiquetas)], "lamps": n}.
    """
    spacing = float(rule.get("spacing", 35.0))
    offset = float(rule.get("offset", 0.45))
    corner = float(rule.get("corner", 8.0))
    max_span = float(rule.get("max_span", 55.0))
    link = float(rule.get("link", 40.0))
    snap = float(rule.get("lamp_snap", 6.0)) if rule.get("lamps_on_poles", True) else 0.0
    highways = set(rule.get("highways", ()))
    limit = int(rule.get("max_poles", 2500))
    trunks = np.zeros((0, 2)) if trunks is None or not len(trunks) else np.asarray(trunks, float)[:, :2]
    lamp_xy = np.array([[x, y] for x, y, *_ in lamps]) if lamps else np.zeros((0, 2))
    # Solo un farol de barrio se monta en el poste; uno ornamental, de avenida o de parque conserva el suyo.
    mountable = np.array([len(row) < 4 or row[3] in luminaires.MOUNTABLE for row in lamps], dtype=bool) if lamps else np.zeros(0, dtype=bool)
    access_tree = shapely.STRtree(accesses) if accesses else None
    stop_tree = shapely.STRtree([Point(p) for p in stops]) if stops else None
    junction_pts = [(Point(k), w) for k, w in (junctions or {}).items()]
    junction_tree = shapely.STRtree([p for p, _ in junction_pts]) if junction_pts else None
    house_tree = shapely.STRtree(houses) if houses else None
    existing_tree = shapely.STRtree(existing) if existing else None
    tags = {"power": "pole", "generated": "yes", "height": f"{pole_height:.1f}"}
    used_lamps: set[int] = set()
    chains: list[list[tuple[float, float]]] = []
    total = 0

    def clear(x: float, y: float, street) -> bool:
        p = Point(x, y)
        if not free(x, y) or not zones.at(x, y):
            return False
        if junction_tree is not None:
            for i in junction_tree.query(p.buffer(corner + 12.0)):
                q, width = junction_pts[int(i)]
                if q.distance(p) < corner + width / 2:
                    return False  # esquina: ahí van los cruces peatonales y la vista de quien dobla
        if stop_tree is not None and len(stop_tree.query(p.buffer(6.0), predicate="intersects")):
            return False
        if access_tree is not None and any(_crosses(accesses[int(i)], p, street, 3.0) for i in access_tree.query(p.buffer(3.0))):
            return False
        return True

    for w in sorted(ways, key=lambda w: -w.line.length):
        if total >= limit:
            break
        t = w.feature.tags
        if w.highway not in highways or w.line is None or w.line.length < 25.0 or t.get("bridge") not in (None, "no") or t.get("tunnel") not in (None, "no"):
            continue
        if t.get("power_line") == "no" or t.get("location:power") == "underground":
            continue
        seed = int(getattr(w.feature, "osm_id", 0) or 0)
        # La vereda con más casas enfrente; si da igual, una al azar fijo por la vía.
        side = 1.0 if _hash(seed, 3) < 0.5 else -1.0
        if house_tree is not None:
            counts = []
            for s in (1.0, -1.0):
                band = w.line.buffer(s * (w.edge(s) + 25.0), single_sided=True)
                counts.append(len(house_tree.query(band, predicate="intersects")))
            if counts[0] != counts[1]:
                side = 1.0 if counts[0] > counts[1] else -1.0
        reach = w.edge(side) + offset
        length = w.line.length
        usable = length - 2 * min(corner, length / 4)
        n = max(1, int(round(usable / spacing)) + 1) if usable > spacing * 0.5 else 1
        stations = [length / 2] if n == 1 else list(np.linspace(length / 2 - usable / 2, length / 2 + usable / 2, n))
        chain: list[tuple[float, float]] = []
        for at in stations:
            dx, dy = _direction(w.line, at)
            c = w.line.interpolate(at)
            x, y = c.x - dy * reach * side, c.y + dx * reach * side
            if existing_tree is not None and len(existing_tree.query(Point(x, y).buffer(15.0), predicate="intersects")):
                continue  # esta calle ya tiene su tendido en OSM
            spot = None
            if len(lamp_xy) and snap > 0:
                d = np.hypot(lamp_xy[:, 0] - x, lamp_xy[:, 1] - y)
                j = int(np.argmin(d))
                lx, ly = lamp_xy[j]
                # Mismo lado de la calle: la luminaria se monta en el poste, que toma su lugar.
                same = ((lx - c.x) * -dy + (ly - c.y) * dx) * side > 0
                if d[j] <= snap and same and mountable[j] and j not in used_lamps and clear(lx, ly, (dx, dy)) and not hits_trunk(lx, ly, 0.0, 0.35, 0.35, trunks):
                    spot = (float(lx), float(ly))
                    used_lamps.add(j)
            if spot is None:
                yaw = math.atan2(dy, dx)
                spot = fit_along(x, y, yaw, 0.3, lambda px, py: clear(px, py, (dx, dy)) and not hits_trunk(px, py, yaw, 0.35, 0.35, trunks)
                                 and not (len(lamp_xy) and np.min(np.hypot(lamp_xy[:, 0] - px, lamp_xy[:, 1] - py)) < 1.5))  # fmt: skip
            if spot is None:
                continue
            if chain and math.dist(chain[-1], spot) < spacing * 0.45:
                continue
            if chain and math.dist(chain[-1], spot) > max_span:
                chains.append(chain)
                chain = []
            chain.append(spot)
            total += 1
        if chain:
            chains.append(chain)

    # Los vanos de cada calle, y en los cruces, de una calle a la vecina.
    flat = [(ci, k, p) for ci, chain in enumerate(chains) for k, p in enumerate(chain)]
    tree = shapely.STRtree([Point(p) for _, _, p in flat]) if flat else None
    links: list[tuple[tuple[float, float], tuple[float, float]]] = []
    seen: set[tuple] = set()
    linked: set[int] = set()
    for ci, chain in enumerate(chains):
        for end in {0, len(chain) - 1}:
            p = chain[end]
            best = None
            for i in tree.query(Point(p).buffer(link)) if tree is not None else []:
                cj, _, q = flat[int(i)]
                d = math.dist(p, q)
                if cj == ci or d < 8.0 or d > link or (best is not None and d >= best[0]):
                    continue
                if blocked is not None and blocked(LineString([p, q])):
                    continue
                best = (d, q, cj)
            if best is not None:
                pair = tuple(sorted((p, best[1])))
                if pair not in seen:
                    seen.add(pair)
                    links.append((p, best[1]))
                    linked.update((ci, best[2]))
    lines = []
    poles = []
    for ci, chain in enumerate(chains):
        if len(chain) < 2 and ci not in linked:
            continue  # un poste solo, sin vecino: no se pone
        if len(chain) >= 2:
            lines.append(("minor_line", LineString(chain), {"power": "minor_line", "generated": "yes"}))
        poles += [(Point(p), "pole", dict(tags)) for p in chain]
    lines += [("minor_line", LineString([p, q]), {"power": "minor_line", "generated": "yes"}) for p, q in links]
    mounted = sorted(j for j in used_lamps if any(math.dist(lamp_xy[j], (pt.x, pt.y)) < 0.01 for pt, _, _ in poles))
    return {"lines": lines, "poles": poles, "lamps": len(mounted), "lamp_ids": mounted}


# ----------------------------------------------------------------------------------------- telecomunicaciones


def add_telecom_span(mesh: MeshBuilder, a, b, across_a, across_b, seed: int, steps: int = 8) -> int:
    """Cables de teléfono y fibra entre dos postes (x, y, z del suelo), más bajos que los de energía y pegados al
    poste, con flecha. A veces, una caja de empalme o una reserva enrollada. Devuelve cuántos cables dibujó."""
    from .props import tube

    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    across_a, across_b = np.asarray(across_a, dtype=float), np.asarray(across_b, dtype=float)
    if float(across_a @ across_b) < 0:
        across_b = -across_b
    span = float(np.linalg.norm(b[:2] - a[:2]))
    if span < 1.0:
        return 0
    t = np.linspace(0.0, 1.0, steps + 1)
    count = 1 + (_hash(seed, 11) < 0.6)
    drawn = 0
    for k in range(count):
        h = TELECOM_HEIGHTS[k]
        sag = 0.02 + 0.015 * _hash(seed, 13 + k)  # los de telecomunicaciones cuelgan más que los de energía
        pa = np.array([*(a[:2] + across_a / max(1e-9, float(np.linalg.norm(across_a))) * 0.22), a[2] + h])
        pb = np.array([*(b[:2] + across_b / max(1e-9, float(np.linalg.norm(across_b))) * 0.22), b[2] + h])
        path = pa + (pb - pa) * t[:, None]
        path[:, 2] -= 4.0 * sag * span * t * (1.0 - t)
        tube(mesh, path, 0.016 if k == 0 else 0.011, 3, TELECOM)
        drawn += 1
        if k == 0 and _hash(seed, 17) < 0.25:
            # Caja de empalme: un cilindro corto colgado del cable, a un tercio del vano.
            s = 0.3 + 0.4 * _hash(seed, 19)
            c = pa + (pb - pa) * s
            c[2] -= 4.0 * sag * span * s * (1.0 - s)
            d = (pb - pa) / max(1e-9, float(np.linalg.norm(pb - pa)))
            tube(mesh, [c - d * 0.25, c + d * 0.25], 0.075, 8, CLOSURE, cap=True)
    return drawn


def add_telecom_brackets(mesh: MeshBuilder, x: float, y: float, z: float) -> None:
    """Las abrazaderas de los cables de telecomunicaciones alrededor del poste."""
    from .props import box_mesh

    for h in TELECOM_HEIGHTS:
        box_mesh(mesh, [x - 0.24, y - 0.24, z + h - 0.05], [x + 0.24, y + 0.24, z + h + 0.05], TELECOM)


# ----------------------------------------------------------------------------------------- enganche con la escena

HOUSE_HEIGHT = 12.0


def street_poles(rules: dict, country: str, urban: bool, features: list, records: list, streets, power_data, area, own_area, footprints: list,
                 trunks=None, lamps=None, near_rail=None) -> dict:  # fmt: skip
    """Junta lo que la escena sabe (calles, edificios, árboles, faroles, tendido de OSM) y planifica los postes.
    Devuelve lo mismo que :func:`plan`, vacío si la regla está apagada o no hay calles."""
    rule = rules.get("overhead_lines", {})
    empty = {"lines": [], "poles": [], "lamps": 0, "lamp_ids": []}
    if rule.get("observed_only") or rule.get("enabled", "auto") in (False, "no", "off", "false") or streets is None or not getattr(streets, "ways", None):
        return empty
    overhead_ev = [p for p, kind, *_ in power_data.poles if kind == "pole"]
    overhead_ev += [line for kind, line, *_ in power_data.lines if kind == "minor_line"]
    underground = [f.geom for f in power_data.extra if f.kind == "cable" and is_distribution_cable(f.tags)]
    for f in features:
        if f.tags.get("highway") == "pedestrian" or f.tags.get("area:highway") == "pedestrian":
            g = f.geom
            if (g.geom_type in ("Polygon", "MultiPolygon") and g.area >= 400.0) or (g.geom_type.endswith("LineString") and g.length >= 60.0):
                underground.append(g)
    ground = [r for r in records if not r.get("skip") and r["min_height"] <= 0]
    zones = Zones(rule, country, urban, [(r["poly"], float(r["height"])) for r in ground], overhead_ev, underground, area.bounds)
    houses = [r["poly"] for r in ground if r["height"] <= HOUSE_HEIGHT and r["poly"].area <= 400.0]
    from .streets import junction_points

    built = shapely.union_all(footprints).buffer(0.4, quad_segs=2) if footprints else None
    carriage = streets.carriage if streets.carriage is not None and not streets.carriage.is_empty else None
    for g in (built, carriage, own_area):
        if g is not None:
            shapely.prepare(g)

    def free(x: float, y: float) -> bool:
        if near_rail is not None and near_rail(Point(x, y), 0.55):
            return False
        if not shapely.contains_xy(own_area, x, y):
            return False
        return not (built is not None and shapely.contains_xy(built, x, y)) and not (carriage is not None and shapely.contains_xy(carriage, x, y))

    accesses = [f.geom for f in features if f.tags.get("highway") in ACCESS_HIGHWAYS and f.geom.geom_type == "LineString"
                and f.tags.get("footway") != "sidewalk" and f.tags.get("path") != "sidewalk"]  # fmt: skip
    stops = [(x, y) for x, y, *_ in streets.props.get("bus_shelters", [])]
    stops += [(f.geom.x, f.geom.y) for f in features if f.kind == "bus_stop" and f.geom.geom_type == "Point"]
    walls = shapely.STRtree(footprints) if footprints else None
    lamp_rule = rules.get("lamps", {})
    height = max(9.0, float(lamp_rule.get("height", 8.5)) + 1.5) if rule.get("lamps_on_poles", True) else 9.0
    return plan(streets.ways, zones, rule, free, trunks=trunks, lamps=lamps, accesses=accesses, stops=stops,
                junctions=junction_points(streets.ways), houses=houses, existing=overhead_ev,
                blocked=None if walls is None else lambda line: len(walls.query(line, predicate="intersects")) > 0, pole_height=height)  # fmt: skip
