"""Grafo de calles para navegación: nodos y tramos listos para tráfico y peatones en un juego.

Sale de las mismas vías de OpenStreetMap que el modelo, pero no de su geometría dibujada:

* las vías se parten en cada nodo compartido, así que el grafo queda conectado donde las calles se tocan
  (y no donde solo se cruzan a distinto nivel, como un puente sobre una avenida);
* se recorta en el borde del mapa y cada corte queda marcado como punto de entrada o salida;
* los túneles, pasos cubiertos y pasillos interiores están en el grafo aunque el modelo no los dibuje
  (``tunnel``, ``covered``, ``indoor``, ``in_model``);
* las posiciones van en las coordenadas del modelo (X este, Y arriba, -Z norte), con la altura del
  terreno o del tablero del puente.

Todo son reglas generales: etiquetas de OSM cuando existen y, si faltan, lo que se asume por tipo de vía y país.
"""

from __future__ import annotations

import math

import numpy as np
import shapely

from .osm import parse_length
from .rules import road_rule

VERSION = 1
ROAD_LIFT = 0.05  # la calzada va apenas sobre el terreno (igual que en ``streets``)
PATH_LIFT = 0.09
PROFILE_STEP = 10.0  # cada cuántos metros se mira la altura a lo largo de un tramo
PROFILE_TOLERANCE = 0.2  # un punto intermedio se guarda solo si el perfil se aparta más que esto
MIN_EDGE = 0.05  # tramos más cortos se funden: sus dos nodos pasan a ser uno

# Límites generales por país en km/h: (zona urbana, carretera, autopista). Son aproximados y solo se usan
# cuando la vía no trae ``maxspeed``; se pueden cambiar con la regla ``speeds``.
DEFAULT_SPEEDS = (50, 90, 120)
COUNTRY_SPEEDS = {
    "AE": (60, 100, 120), "AR": (40, 110, 130), "AT": (50, 100, 130), "AU": (50, 100, 110), "BE": (50, 90, 120),
    "BR": (50, 100, 110), "CA": (50, 80, 100), "CH": (50, 80, 120), "CL": (50, 100, 120), "CN": (50, 70, 120),
    "CZ": (50, 90, 130), "DE": (50, 100, 130), "DK": (50, 80, 130), "EG": (60, 90, 120), "ES": (50, 90, 120),
    "FI": (50, 80, 120), "FR": (50, 80, 130), "GB": (48, 97, 113), "GR": (50, 90, 130), "HU": (50, 90, 130),
    "ID": (50, 80, 100), "IE": (50, 80, 120), "IL": (50, 80, 110), "IN": (50, 80, 100), "IS": (50, 90, 90),
    "IT": (50, 90, 130), "JP": (60, 60, 100), "KE": (50, 100, 110), "KR": (50, 80, 100), "MX": (50, 90, 110),
    "NG": (50, 80, 100), "NL": (50, 80, 100), "NO": (50, 80, 110), "NZ": (50, 100, 100), "PL": (50, 90, 140),
    "PT": (50, 90, 120), "RU": (60, 90, 110), "SE": (50, 70, 110), "TR": (50, 90, 120), "UA": (50, 90, 130),
    "US": (40, 89, 105), "ZA": (60, 100, 120),
}  # fmt: skip
# Tipos de vía con un límite propio, igual en casi todas partes.
CLASS_SPEEDS = {"living_street": 20, "service": 20, "track": 30}
LINK_SPEED = 60  # tope de los enlaces y rampas

_DENIED = {"no", "private", "agricultural", "forestry", "military", "emergency", "delivery", "use_sidepath", "dismount"}
_WALK_AREAS = {"pedestrian", "footway", "path"}  # áreas peatonales: su contorno sirve para cruzarlas a pie


def _number(text: str | None) -> float | None:
    return parse_length(text) if text else None


def country_speeds(country: str, rules: dict | None = None) -> dict:
    """Límites que se asumen en un país: ``urban``, ``rural``, ``motorway`` y los propios de cada tipo de vía."""
    urban, rural, motorway = COUNTRY_SPEEDS.get((country or "").upper(), DEFAULT_SPEEDS)
    out = {"urban": urban, "rural": rural, "motorway": motorway, **CLASS_SPEEDS}
    out.update((rules or {}).get("speeds") or {})
    return out


def max_speed(tags: dict, highway: str, country: str, urban: bool, rules: dict | None = None) -> tuple[int, str]:
    """Velocidad máxima en km/h y de dónde sale: ``osm`` (etiqueta) o ``default`` (regla por país y tipo de vía)."""
    table = country_speeds(country, rules)
    text = (tags.get("maxspeed") or "").strip().lower()
    zone = text or (tags.get("maxspeed:type") or tags.get("source:maxspeed") or "").strip().lower()
    if text and text[0].isdigit():
        value = _number(text)
        if value and value > 0:
            if "mph" in text:
                value *= 1.609344
            elif "knots" in text:
                value *= 1.852
            return int(round(value)), "osm"
    if text == "walk":
        return 7, "osm"
    if ":" in zone:
        # «DE:urban», «FR:rural», «IT:zone30»: el límite general de ese país para esa zona.
        where, _, kind = zone.partition(":")
        local = country_speeds(where if len(where) == 2 else country, rules)
        digits = "".join(ch for ch in kind if ch.isdigit())
        if "zone" in kind and digits:
            return int(digits), "osm"
        for key in ("urban", "rural", "motorway", "living_street"):
            if key in kind:
                return int(local[key]), "osm"
        if kind in ("trunk", "nsl_single", "nsl_dual"):
            return int(local["rural"]), "osm"
    base = highway[:-5] if highway.endswith("_link") else highway
    if base in table and base not in ("urban", "rural", "motorway"):
        value = table[base]
    elif base == "motorway" or text == "none":
        value = table["motorway"]
    elif base in ("residential", "busway", "pedestrian"):
        value = table["urban"]
    else:
        value = table["urban"] if urban else table["rural"]
    if highway.endswith("_link"):
        value = min(value, LINK_SPEED)
    return int(value), "default"


def _allowed(tags: dict, keys: tuple[str, ...], default: bool) -> bool:
    """La etiqueta de acceso más específica manda; sin ninguna vale lo que se asume para el tipo de vía."""
    for key in keys:
        value = tags.get(key)
        if value is not None:
            return value not in _DENIED
    return default


def access(tags: dict, highway: str, is_road: bool) -> tuple[bool, bool, bool]:
    """Quién puede usar la vía: (autos, bicicletas, peatones)."""
    motorroad = tags.get("motorroad") == "yes"
    fast = highway in ("motorway", "motorway_link") or motorroad
    car = is_road and highway not in ("busway", "bus_guideway")
    if is_road:
        bicycle = not fast and highway != "busway"
    else:
        bicycle = highway in ("cycleway", "path")
    sidewalk = tags.get("sidewalk") or tags.get("sidewalk:both") or ""
    if fast or highway == "busway":
        foot = False
    elif highway in ("trunk", "trunk_link"):
        foot = sidewalk in ("both", "left", "right", "yes")
    elif sidewalk == "separate":
        foot = False  # la vereda está dibujada aparte: por ahí se camina
    else:
        foot = True
    return (
        _allowed(tags, ("motorcar", "motor_vehicle", "vehicle", "access"), car),
        _allowed(tags, ("bicycle", "vehicle", "access") if is_road else ("bicycle", "access"), bicycle),
        _allowed(tags, ("foot", "access"), foot),
    )


def lanes_of(tags: dict, highway: str, oneway: bool, rules: dict) -> tuple[int, int, int]:
    """Pistas: (total, en el sentido del tramo, en contra)."""
    rule = road_rule(rules, highway)
    if rule is None:
        return 0, 0, 0
    tagged = _number(tags.get("lanes"))
    lanes = int(tagged) if tagged and 1 <= tagged <= 12 else int(rule["lanes"])
    if not tagged and oneway and lanes >= 2 and "link" not in highway:
        lanes = max(1, lanes // 2 + (1 if lanes >= 3 else 0))  # una calzada de un par de sentido único
    if oneway:
        return lanes, lanes, 0
    forward, backward = _number(tags.get("lanes:forward")), _number(tags.get("lanes:backward"))
    if forward is not None and backward is not None:
        return lanes, int(forward), int(backward)
    if lanes <= 1:
        return 1, 1, 1  # una sola pista compartida por ambos sentidos
    if forward is not None:
        return lanes, int(forward), max(0, lanes - int(forward))
    if backward is not None:
        return lanes, max(0, lanes - int(backward)), int(backward)
    return lanes, lanes - lanes // 2, lanes // 2


def _width(tags: dict, highway: str, lanes: int, oneway: bool, is_road: bool, rules: dict) -> float:
    explicit = _number(tags.get("width"))
    if explicit and 0.8 <= explicit <= 40.0:
        return float(explicit)
    if not is_road:
        return float(rules["paths"].get(highway, 2.0))
    rule = road_rule(rules, highway)
    if _number(tags.get("lanes")):
        return max(3.0, lanes * float(rules["lane_width"]) + 0.6)
    width = float(rule["width"])
    return max(3.5, width * 0.7) if oneway and int(rule["lanes"]) >= 2 and "link" not in highway else width


def _clip(xy: np.ndarray, bounds: tuple[float, float, float, float]) -> list[tuple[np.ndarray, bool, bool]]:
    """Recorta una línea contra el rectángulo: [(puntos, cortada al inicio, cortada al final)]."""
    x0, y0, x1, y1 = bounds
    inside = (xy[:, 0] >= x0) & (xy[:, 0] <= x1) & (xy[:, 1] >= y0) & (xy[:, 1] <= y1)
    if inside.all():
        return [(xy, False, False)]
    pieces: list[tuple[np.ndarray, bool, bool]] = []
    current: list = []
    cut_start = False
    for a, b in zip(xy[:-1], xy[1:]):
        d = b - a
        t0, t1 = 0.0, 1.0
        ok = True
        for p, q in ((-d[0], a[0] - x0), (d[0], x1 - a[0]), (-d[1], a[1] - y0), (d[1], y1 - a[1])):
            if p == 0.0:
                if q < 0.0:
                    ok = False
                    break
                continue
            t = q / p
            if p < 0.0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
        if not ok or t0 > t1:
            if len(current) >= 2:
                pieces.append((np.array(current), cut_start, True))
            current = []
            continue
        start, end = a + d * t0, a + d * t1
        if t0 > 0.0 or not current:
            if len(current) >= 2:
                pieces.append((np.array(current), cut_start, True))
            current = [start]
            cut_start = t0 > 0.0
        current.append(end)
        if t1 < 1.0:
            pieces.append((np.array(current), cut_start, True))
            current = []
    if len(current) >= 2:
        pieces.append((np.array(current), cut_start, False))
    return pieces


def _thin(s: np.ndarray, z: np.ndarray, keep: np.ndarray, tolerance: float) -> np.ndarray:
    """Qué puntos del perfil se guardan: los obligados y los que hacen falta para no errar más que ``tolerance``."""
    keep = keep.copy()
    fixed = np.flatnonzero(keep)
    stack = [(int(a), int(b)) for a, b in zip(fixed[:-1], fixed[1:]) if b - a > 1]
    while stack:
        a, b = stack.pop()
        inner = np.arange(a + 1, b)
        line = z[a] + (z[b] - z[a]) * (s[inner] - s[a]) / max(s[b] - s[a], 1e-9)
        off = np.abs(z[inner] - line)
        worst = int(np.argmax(off))
        if off[worst] > tolerance:
            mid = int(inner[worst])
            keep[mid] = True
            if mid - a > 1:
                stack.append((a, mid))
            if b - mid > 1:
                stack.append((mid, b))
    return keep


def _span_heights(spans: list) -> list:
    """Puentes del modelo, con lo necesario para saber la altura del tablero: (eje, s, z, sobre el puente, vías, caja)."""
    out = []
    for span in spans or []:
        try:
            ids = {int(w.feature.osm_id) for w in span.ways}
            out.append((span.line, np.asarray(span.s), np.asarray(span.z), np.asarray(span.on_bridge, dtype=bool), ids, shapely.box(*span.line.bounds)))
        except AttributeError:
            continue
    return out


def _lifted(xy: np.ndarray, way_id: int, decks: list) -> tuple[np.ndarray, np.ndarray]:
    """Altura del tablero donde el tramo va sobre un puente o su rampa: (altura, ¿aplica?)."""
    z = np.zeros(len(xy))
    on = np.zeros(len(xy), dtype=bool)
    reach = shapely.box(*(xy.min(axis=0) - 1.0), *(xy.max(axis=0) + 1.0))
    points = shapely.points(xy)
    for line, s, deck, on_bridge, ids, bounds in decks:
        if not bounds.intersects(reach):
            continue
        near = shapely.distance(line, points) <= 0.5
        if not near.any():
            continue
        at = shapely.line_locate_point(line, points)
        if way_id not in ids:
            # No es una vía del puente: solo cuenta si es la calle que sirve de rampa, no la que pasa por debajo.
            near &= np.interp(at, s, on_bridge.astype(float)) < 0.5
            if near.sum() < 2:
                continue
        height = np.interp(at, s, deck)
        z = np.where(near & (~on | (height > z)), height, z)
        on |= near
    return z, on


def _clip_area(xy: np.ndarray, area) -> list[tuple[np.ndarray, bool, bool]]:
    """Como ``_clip``, pero contra un polígono cualquiera (el tramo de un corredor)."""
    line = shapely.LineString(xy)
    if shapely.covered_by(line, area):
        return [(xy, False, False)]
    cut = line.intersection(area)
    out = []
    for part in getattr(cut, "geoms", [cut]):
        if part.geom_type != "LineString" or part.length <= 0:
            continue
        pts = np.asarray(part.coords)
        out.append((pts, bool(np.abs(pts[0] - xy[0]).max() > 1e-6), bool(np.abs(pts[-1] - xy[-1]).max() > 1e-6)))
    return out


def _bind_controls(edges, streets, rows):
    """Map painted stop bars to a directed edge on their own way, including reverse one-ways."""
    bars = getattr(streets, "stop_lines", ())
    if not bars:
        return
    from .streets import signal_phases

    lights = [(r[3], r[4], r[5], j, phase) for r, (j, phase) in zip(rows, signal_phases(rows))]
    by_way = {}
    for edge in edges:
        if edge["car"] and edge["in_model"] and not edge["bridge"]:
            by_way.setdefault(edge["osm_id"], []).append(edge)
    for way, kind, x, y, dx, dy, cx, cy in bars:
        best = None
        for edge in by_way.get(way, ()):
            distance = 0.0
            for a, b in zip(edge["points"], edge["points"][1:]):
                u, v = b[0] - a[0], a[2] - b[2]
                size = math.dist(a, b)
                square = u*u + v*v
                if square > 1e-8:
                    t = max(0., min(1., ((x - a[0])*u + (y + a[2])*v) / square))
                    error = math.hypot(x - a[0] - t*u, y + a[2] - t*v)
                    dot = dx*u + dy*v
                    forward = dot > 0
                    if (error < 0.4 and abs(dot) > 0.5 * math.sqrt(square)
                            and (forward or not edge["oneway"]) and (best is None or error < best[0])):
                        best = error, edge, forward, distance + t*size
                distance += size
        if best is None:
            continue
        _, edge, forward, at = best
        bar = {"kind": kind, "forward": forward, "s": round(at, 2)}
        if kind == "traffic_signals":
            candidates = [(math.hypot(px-cx, py-cy), -abs(dx*math.cos(axis) + dy*math.sin(axis)), j, phase)
                          for px, py, axis, j, phase in lights if math.hypot(px-cx, py-cy) < 0.6]
            if not candidates:
                continue
            _, _, bar["signal"], bar["phase"] = min(candidates)
        edge.setdefault("controls", []).append(bar)


def _street_objects(streets, rules, hf, nodes, edges, clip):
    """Positions in Godot space. Resolve only on the crossed way, never on a nearby overpass."""
    from .rules import country_style
    from .signs import plate_faces

    def positions(points, lift):
        xy = np.asarray(points)
        heights = hf.sample(xy[:, 0], xy[:, 1]) + lift
        return [[round(float(x), 2), round(float(h), 2), round(float(-y), 2)] for (x, y), h in zip(points, heights)]

    rows = getattr(streets, "signs", [])
    signs = []
    if rows:
        bases = positions([(r[0], r[1]) for r in rows], 0.0)
        for row, pos, (shape, text) in zip(rows, bases, plate_faces(rows, rules)):
            signs.append({"position": pos, "yaw": round(float(row[2]), 5), "kind": row[3], "shape": shape, "text": text})
    crossings = []
    painted = getattr(streets, "crosswalks", [])
    if painted:
        colour = country_style(rules).get("crosswalk_colour", "white")
        by_way = {}
        for edge in edges:
            if edge["kind"] == "road" and edge["in_model"] and not edge["bridge"]:
                by_way.setdefault(edge["osm_id"], set()).update((edge["from"], edge["to"]))
        for way, x, y, cx, cy, ends, yaw, kind, depth, controlled in painted:
            if clip is not None and not clip.covers(shapely.Point(x, y)):
                continue
            matches = [(math.hypot(nodes[n]["position"][0]-x, nodes[n]["position"][2]+y), n)
                       for n in by_way.get(way, ()) if nodes[n]["crossing"]]
            distance, node = min(matches, default=(math.inf, -1))
            if distance > 1.05:
                node = -1
            pos, left, right = positions([(cx, cy), *ends], ROAD_LIFT)
            crossings.append({"way": way, "node": node, "position": pos, "ends": [left, right], "yaw": round(yaw, 5),
                              "style": kind, "colour": colour, "depth": depth, "width": round(math.dist(*ends), 2),
                              "signalised": controlled, "signal": nodes[node]["signal"] if node >= 0 else -1, "phase": -1})
    return crossings, signs


def build(osm: dict, proj, bounds: tuple[float, float, float, float], hf, rules: dict, country: str = "", urban: bool = True, streets=None,
          clip=None) -> dict:  # fmt: skip
    """Arma el grafo a partir de la respuesta de Overpass. ``streets`` (opcional) aporta puentes y semáforos del modelo.

    Con ``clip`` (un polígono) el grafo se corta en ese contorno en vez de en el rectángulo ``bounds``.
    """
    if clip is not None:
        bounds = tuple(float(v) for v in clip.bounds)
    # Los pasillos interiores (estaciones, galerías) no se dibujan, pero suelen ser lo que une dos barrios a pie.
    car_classes, path_classes = set(rules["roads"]), set(rules["paths"]) | {"corridor"}
    ways: dict[int, dict] = {}
    marks: dict[tuple, dict] = {}  # nodos de OSM que parten las vías: semáforos y cruces peatonales
    use_ids = True
    for el in osm.get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") == "node" and tags.get("highway") in ("traffic_signals", "crossing"):
            marks[("n", int(el.get("id", 0)))] = marks[("c", round(el["lat"], 7), round(el["lon"], 7))] = tags
        if el.get("type") != "way" or not el.get("geometry"):
            continue
        highway = tags.get("highway", "")
        if highway not in car_classes and highway not in path_classes:
            continue
        if tags.get("area") == "yes" and highway not in _WALK_AREAS:
            continue
        ways[int(el.get("id", 0))] = el
        if len(el.get("nodes") or []) != len(el["geometry"]):
            use_ids = False  # sin identificadores de nodo, dos vías se unen donde comparten coordenadas

    # ---- vértices de cada vía y cuántas veces se usa cada uno
    chains: list[tuple[dict, list, np.ndarray]] = []
    uses: dict = {}
    for way_id in sorted(ways):
        el = ways[way_id]
        tags = el.get("tags") or {}
        run_keys: list = []
        run_pts: list = []
        runs = []
        for index, point in enumerate(el["geometry"]):
            if point is None:
                runs.append((run_keys, run_pts))
                run_keys, run_pts = [], []
                continue
            key = ("n", int(el["nodes"][index])) if use_ids else ("c", round(point["lat"], 7), round(point["lon"], 7))
            if run_keys and run_keys[-1] == key:
                continue
            run_keys.append(key)
            run_pts.append((point["lat"], point["lon"]))
        runs.append((run_keys, run_pts))
        for keys, pts in runs:
            if len(keys) < 2:
                continue
            x, y = proj.to_local([p[0] for p in pts], [p[1] for p in pts])
            xy = np.column_stack([x, y]).astype(np.float64)
            if tags.get("oneway") in ("-1", "reverse"):
                keys, xy = keys[::-1], xy[::-1]  # el tramo siempre va en el sentido en que se circula
            chains.append((el, keys, xy))
            for index, key in enumerate(keys):
                uses[key] = uses.get(key, 0) + (2 if index in (0, len(keys) - 1) else 1)

    # ---- tramos entre nodos compartidos, recortados al mapa
    parent: dict = {}

    def find(key):
        while parent.get(key, key) != key:
            parent[key] = parent.get(parent[key], parent[key])
            key = parent[key]
        return key

    pieces: list[dict] = []
    cuts = 0
    for el, keys, xy in chains:
        last = 0
        for index in range(1, len(keys)):
            if index < len(keys) - 1 and uses[keys[index]] < 2 and keys[index] not in marks:
                continue
            for part, cut_a, cut_b in _clip_area(xy[last : index + 1], clip) if clip is not None else _clip(xy[last : index + 1], bounds):
                a, b = keys[last], keys[index]
                if cut_a:
                    cuts += 1
                    a = ("b", cuts)
                if cut_b:
                    cuts += 1
                    b = ("b", cuts)
                part = np.array(part)[np.concatenate([[True], np.abs(np.diff(part, axis=0)).sum(axis=1) > 1e-9])]
                length = float(np.linalg.norm(np.diff(part, axis=0), axis=1).sum()) if len(part) > 1 else 0.0
                if length < MIN_EDGE:
                    if a != b:
                        parent[find(a)] = find(b)
                    continue
                pieces.append({"el": el, "a": a, "b": b, "xy": part})
            last = index

    # ---- nodos
    index_of: dict = {}
    node_xy: list = []
    node_key: list = []
    for piece in pieces:
        for end, point in (("a", piece["xy"][0]), ("b", piece["xy"][-1])):
            key = find(piece[end])
            if key not in index_of:
                index_of[key] = len(node_xy)
                node_xy.append(point)
                node_key.append(key)
            piece[end] = index_of[key]
            # Tras fundir nodos casi pegados, el tramo termina exactamente en su nodo.
            piece["xy"][0 if end == "a" else -1] = node_xy[index_of[key]]
    count = len(node_xy)
    node_pos = np.array(node_xy, dtype=np.float64).reshape(-1, 2)
    decks = _span_heights(getattr(streets, "spans", None))

    described: dict[int, dict] = {}

    def info(el: dict) -> dict:
        cached = described.get(id(el))
        if cached is None:
            tags = el.get("tags") or {}
            highway = tags["highway"]
            is_road = highway in car_classes
            tunnel = tags.get("tunnel") not in (None, "no", "building_passage")
            covered = tags.get("covered") == "yes" or tags.get("tunnel") == "building_passage"
            try:
                layer = int(float(tags.get("layer", "0")))
            except ValueError:
                layer = 0
            bridge = tags.get("bridge") not in (None, "no")
            indoor = highway == "corridor" or tags.get("indoor") not in (None, "no")
            cached = {"tags": tags, "highway": highway, "is_road": is_road, "tunnel": tunnel, "covered": covered, "layer": layer, "bridge": bridge, "indoor": indoor,
                      "in_model": not (tunnel or covered or indoor or layer < 0 or tags.get("footway") in ("sidewalk", "crossing"))}  # fmt: skip
            described[id(el)] = cached
        return cached

    # ---- alturas de los nodos: terreno, tablero de puente o, bajo tierra, lo que resulte entre las bocas del túnel
    ground = np.asarray(hf.sample(node_pos[:, 0], node_pos[:, 1]), dtype=np.float64) if count else np.zeros(0)
    lift = np.full(count, PATH_LIFT)
    deck_z = np.full(count, -np.inf)
    only_tunnel = np.ones(count, dtype=bool)
    for piece in pieces:
        meta = info(piece["el"])
        ends = [piece["a"], piece["b"]]
        if meta["is_road"]:
            lift[ends] = ROAD_LIFT
        if not meta["tunnel"]:
            only_tunnel[ends] = False
            if decks:
                z, on = _lifted(piece["xy"][[0, -1]], int(piece["el"].get("id", 0)), decks)
                for end, height, applies in zip(ends, z, on):
                    if applies:
                        deck_z[end] = max(deck_z[end], height)
    node_z = np.where(np.isfinite(deck_z), deck_z, ground + lift)
    buried = np.flatnonzero(only_tunnel)
    if len(buried):
        links: dict[int, list] = {int(n): [] for n in buried}
        for piece in pieces:
            length = max(float(np.linalg.norm(np.diff(piece["xy"], axis=0), axis=1).sum()), 0.1)
            for a, b in ((piece["a"], piece["b"]), (piece["b"], piece["a"])):
                if a in links and a != b:
                    links[a].append((b, 1.0 / length))
        for _ in range(60):
            for node, around in links.items():
                if around:
                    node_z[node] = sum(node_z[other] * weight for other, weight in around) / sum(weight for _, weight in around)

    # ---- semáforos del modelo: qué nodo corresponde a cada cruce
    signal_of = np.full(count, -1, dtype=int)
    axis_of: dict[int, float] = {}
    rows = list((getattr(streets, "props", None) or {}).get("traffic_lights") or [])
    if rows and count and all(len(row) >= 6 for row in rows):
        from .streets import signal_phases

        for row, (junction, _) in zip(rows, signal_phases(rows)):
            axis_of.setdefault(junction, float(row[5]))  # el primer poste del cruce fija el rumbo de la fase 0
            distance = np.hypot(node_pos[:, 0] - row[3], node_pos[:, 1] - row[4])
            nearest = int(np.argmin(distance))
            if distance[nearest] <= 0.5:
                signal_of[nearest] = junction

    def phase(node: int, dx: float, dy: float) -> int:
        if signal_of[node] < 0:
            return -1
        turn = abs((math.atan2(dy, dx) - axis_of[int(signal_of[node])] + math.pi / 2) % math.pi - math.pi / 2)
        return 1 if turn > math.pi / 4 else 0

    # ---- tramos
    model_lines = {}
    for row in getattr(streets, "lines", None) or []:
        if isinstance(row, dict) and "id" in row:
            model_lines.setdefault(row["id"], row)
    edges: list[dict] = []
    degree = np.zeros(count, dtype=int)
    for piece in pieces:
        el, xy = piece["el"], piece["xy"]
        meta = info(el)
        tags, highway, is_road = meta["tags"], meta["highway"], meta["is_road"]
        way_id = int(el.get("id", 0))
        a, b = piece["a"], piece["b"]
        if len(xy) > 2:
            thin = np.asarray(shapely.LineString(xy).simplify(0.15).coords)
            xy = thin if len(thin) >= 2 else xy
        if meta["tunnel"]:
            seg = np.linalg.norm(np.diff(xy, axis=0), axis=1)
            s = np.concatenate([[0.0], np.cumsum(seg)])
            z = node_z[a] + (node_z[b] - node_z[a]) * s / max(s[-1], 1e-9)
        else:
            dense = np.asarray(shapely.LineString(xy).segmentize(PROFILE_STEP).coords)
            # Los vértices de la vía se conservan; los agregados para medir el relieve, solo si hacen falta.
            original = {(round(float(px), 6), round(float(py), 6)) for px, py in xy}
            keep = np.array([(round(float(px), 6), round(float(py), 6)) in original for px, py in dense])
            keep[[0, -1]] = True
            z = np.asarray(hf.sample(dense[:, 0], dense[:, 1]), dtype=np.float64) + (ROAD_LIFT if is_road else PATH_LIFT)
            if decks:
                high, on = _lifted(dense, way_id, decks)
                z = np.where(on, high, z)
            z[0], z[-1] = node_z[a], node_z[b]
            seg = np.linalg.norm(np.diff(dense, axis=0), axis=1)
            s = np.concatenate([[0.0], np.cumsum(seg)])
            keep = _thin(s, z, keep, PROFILE_TOLERANCE)
            xy, z = dense[keep], z[keep]
        points = [[round(float(px), 2), round(float(pz), 2), round(float(-py), 2)] for (px, py), pz in zip(xy, z)]
        length = float(sum(math.dist(p, q) for p, q in zip(points[:-1], points[1:])))
        roundabout = tags.get("junction") in ("roundabout", "circular")
        oneway_tag = tags.get("oneway")
        # Una rotonda o una autopista son de sentido único aunque la etiqueta no lo diga.
        oneway = oneway_tag in ("yes", "1", "true", "-1", "reverse") or (oneway_tag is None and (tags.get("junction") == "roundabout" or highway == "motorway"))
        lanes, forward, backward = lanes_of(tags, highway, oneway, rules)
        car, bicycle, foot = access(tags, highway, is_road)
        speed, speed_source = max_speed(tags, highway, country, urban, rules) if is_road else (0, "")
        drawn = model_lines.get(way_id) if meta["in_model"] else None
        edge = {
            "id": len(edges),
            "from": int(a),
            "to": int(b),
            "length": round(length, 2),
            "highway": highway,
            "kind": "road" if is_road else "path",
            "name": tags.get("name", ""),
            "osm_id": way_id,
            "width": round(float(drawn["width"]) if drawn and drawn.get("width") else _width(tags, highway, lanes, oneway, is_road, rules), 2),
            "lanes": lanes,
            "lanes_forward": forward,
            "lanes_backward": backward,
            "oneway": bool(oneway),
            "maxspeed": speed,
            "maxspeed_source": speed_source,
            "bridge": bool(meta["bridge"]),
            "tunnel": bool(meta["tunnel"]),
            "in_model": bool(meta["in_model"]),
            "car": bool(car),
            "bicycle": bool(bicycle),
            "foot": bool(foot),
            "points": points,
        }
        # The graph follows traffic on reversed one-ways, unlike OSM's way direction.
        if is_road:
            for direction, opposite in (("forward", "backward"), ("backward", "forward")):
                source = opposite if oneway_tag in ("-1", "reverse") else direction
                raw = tags.get(f"maxspeed:{source}")
                if raw and (direction == "forward" or not oneway):
                    limit, origin = max_speed({"maxspeed": raw}, highway, country, urban, rules)
                    if origin == "osm" and limit > 0:
                        edge[f"maxspeed_{direction}"] = limit
        # Lo que sigue solo aparece cuando aplica, para no engordar el archivo.
        optional = {"ref": tags.get("ref", ""), "subtype": tags.get("service", "") if is_road else tags.get("footway", ""),
                    "roundabout": bool(roundabout), "covered": bool(meta["covered"]), "indoor": bool(meta["indoor"]), "layer": meta["layer"]}  # fmt: skip
        edge.update({key: value for key, value in optional.items() if value})
        if oneway and (tags.get("oneway:bicycle") == "no" or any(str(tags.get(k, "")).startswith("opposite") for k in ("cycleway", "cycleway:left", "cycleway:right", "cycleway:both"))):
            edge["oneway_bicycle"] = False  # a contramano en bicicleta está permitido
        if tags.get("driving_side") in ("left", "right") and tags["driving_side"] != rules.get("driving_side"):
            edge["driving_side"] = tags["driving_side"]  # tramo donde se cambia de lado (pasos de frontera)
        if signal_of[a] >= 0 or signal_of[b] >= 0:
            first, final = piece["xy"][1] - piece["xy"][0], piece["xy"][-1] - piece["xy"][-2]
            edge["signal_phase"] = [phase(a, first[0], first[1]), phase(b, final[0], final[1])]
        edges.append(edge)
        degree[a] += 1
        degree[b] += 1

    _bind_controls(edges, streets, rows)
    crossing = np.zeros(count, dtype=bool)
    for index, key in enumerate(node_key):
        tags = marks.get(key)
        crossing[index] = bool(tags) and (tags.get("highway") == "crossing" or tags.get("crossing") not in (None, "no"))
    nodes = [
        {
            "id": index,
            "position": [round(float(node_pos[index, 0]), 2), round(float(node_z[index]), 2), round(float(-node_pos[index, 1]), 2)],
            "junction": bool(degree[index] >= 3),
            "boundary": node_key[index][0] == "b",
            "signal": int(signal_of[index]),
            "crossing": bool(crossing[index]),
        }
        for index in range(count)
    ]
    crosswalks, signs = _street_objects(streets, rules, hf, nodes, edges, clip)
    for walk in crosswalks:
        if walk["signal"] >= 0:
            walk["phase"] = phase(walk["node"], math.cos(walk["yaw"]), math.sin(walk["yaw"]))
    return {
        "crosswalks": crosswalks,
        "signs": signs,
        "version": VERSION,
        "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro; origen en el punto elegido",
        "country": country,
        "driving_side": rules.get("driving_side", "right"),
        "bounds": [round(float(v), 2) for v in bounds],
        "speeds": country_speeds(country, rules),
        "stats": statistics(nodes, edges),
        "nodes": nodes,
        "edges": edges,
        "attribution": "© colaboradores de OpenStreetMap (ODbL)",
    }


def export(path, graph: dict) -> dict:
    """Escribe el grafo en su propio archivo y devuelve la ficha que va en el .json principal."""
    import json
    from pathlib import Path

    path = Path(path)
    path.write_text(json.dumps(graph, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {"file": path.name, "version": graph["version"], "file_mb": round(path.stat().st_size / 1e6, 3), **graph["stats"]}


def components(count: int, edges: list[dict]) -> list[int]:
    """Componente conexa de cada nodo (sin mirar sentidos): 0 es la que suma más metros de vías."""
    parent = list(range(count))

    def find(n: int) -> int:
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n

    for edge in edges:
        a, b = find(edge["from"]), find(edge["to"])
        if a != b:
            parent[a] = b
    roots = [find(n) for n in range(count)]
    sizes: dict[int, float] = {root: 0.0 for root in roots}
    for edge in edges:
        sizes[roots[edge["from"]]] += edge["length"]
    order = {root: rank for rank, (root, _) in enumerate(sorted(sizes.items(), key=lambda item: (-item[1], item[0])))}
    return [order[root] for root in roots]


def statistics(nodes: list[dict], edges: list[dict]) -> dict:
    """Resumen del grafo: tamaño, conexión y cuánto hay para cada tipo de usuario."""
    comp = components(len(nodes), edges)
    total = sum(edge["length"] for edge in edges)
    main = sum(edge["length"] for edge in edges if comp[edge["from"]] == 0)
    return {
        "nodes": len(nodes),
        "edges": len(edges),
        "length_m": round(total, 1),
        "junctions": sum(1 for node in nodes if node["junction"]),
        "boundary_nodes": sum(1 for node in nodes if node["boundary"]),
        "signal_nodes": sum(1 for node in nodes if node["signal"] >= 0),
        "components": (max(comp) + 1) if comp else 0,
        "largest_component_share": round(main / total, 4) if total > 0 else 0.0,
        "car_m": round(sum(e["length"] for e in edges if e["car"]), 1),
        "bicycle_m": round(sum(e["length"] for e in edges if e["bicycle"]), 1),
        "foot_m": round(sum(e["length"] for e in edges if e["foot"]), 1),
        "bridge_edges": sum(1 for e in edges if e["bridge"]),
        "tunnel_edges": sum(1 for e in edges if e["tunnel"]),
        "indoor_edges": sum(1 for e in edges if e.get("indoor")),
    }


def check(graph: dict) -> list[str]:
    """Problemas de consistencia del grafo (lista vacía si está bien). Sirve para pruebas y para validar mapas reales."""
    problems: list[str] = []
    nodes, edges = graph["nodes"], graph["edges"]
    x0, y0, x1, y1 = graph["bounds"]
    used = set()
    for index, node in enumerate(nodes):
        if node["id"] != index:
            problems.append(f"nodo {index}: su id es {node['id']}")
        x, _, z = node["position"]
        if not (x0 - 0.02 <= x <= x1 + 0.02 and y0 - 0.02 <= -z <= y1 + 0.02):
            problems.append(f"nodo {index}: fuera del mapa")
        elif node["boundary"] and min(x - x0, x1 - x, -z - y0, y1 + z) > 0.02:
            problems.append(f"nodo {index}: marcado como borde pero está adentro")
    for index, edge in enumerate(edges):
        if edge["id"] != index:
            problems.append(f"tramo {index}: su id es {edge['id']}")
        if not (0 <= edge["from"] < len(nodes) and 0 <= edge["to"] < len(nodes)):
            problems.append(f"tramo {index}: extremo que no es un nodo")
            continue
        used.update((edge["from"], edge["to"]))
        if edge["length"] <= 0 or len(edge["points"]) < 2:
            problems.append(f"tramo {index}: largo cero")
        for end, point in ((edge["from"], edge["points"][0]), (edge["to"], edge["points"][-1])):
            if math.dist(point, nodes[end]["position"]) > 0.03:
                problems.append(f"tramo {index}: no empieza o termina en su nodo {end}")
        if edge["oneway"] and edge["lanes_backward"]:
            problems.append(f"tramo {index}: sentido único con pistas en contra")
    for index in range(len(nodes)):
        if index not in used:
            problems.append(f"nodo {index}: sin tramos")
    return problems
