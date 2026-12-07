"""Tránsito: autos, buses, camiones y furgones circulando por las pistas de las calles.

Los vehículos salen del grafo de calles (``mapgen.roadgraph``), que ya trae lo necesario: pistas por sentido,
sentido único, lado por el que se conduce, semáforos con sus fases, cruces peatonales, túneles y puentes con la
altura del tablero. Así cada vehículo queda en una pista real, mirando hacia donde se circula, y el ``.json``
dice en qué tramo, sentido, pista y metro va, para que el juego lo siga moviendo por el mismo grafo.

Reglas generales, iguales en cualquier ciudad:

* la densidad depende de la jerarquía de la vía (autopista y troncal llenas, pasaje casi vacío);
* los buses van donde pasan recorridos de bus (relaciones ``route=bus`` de OSM), en vías ``busway`` y en las
  que tienen pistas de bus; sin recorridos conocidos, unos pocos en las avenidas;
* los camiones, en las vías grandes y nunca donde ``hgv=no``;
* nada en túneles, pasos cubiertos, rotondas, estacionamientos ni sobre cruces y pasos peatonales;
* ante un semáforo en rojo, una cola detenida antes de la línea de detención.

Todo es determinista: la misma vía da siempre los mismos vehículos.
"""

from __future__ import annotations

import json
import math
import zlib

import numpy as np
import shapely

from .gltf import MeshBuilder
from .streetlife import CAR_COLOURS, CAR_SHAPES, GLASS, TYRE, _prism, car

# Largo y ancho de cada tipo de vehículo (los autos, los de ``streetlife``).
SIZES = {**{shape: (spec[0], spec[1]) for shape, spec in CAR_SHAPES.items()}, "bus": (12.0, 2.55), "truck": (7.6, 2.4)}
BUS_COLOURS = [(0.86, 0.86, 0.83), (0.7, 0.1, 0.1), (0.9, 0.68, 0.1), (0.12, 0.3, 0.6), (0.14, 0.45, 0.26), (0.9, 0.42, 0.08)]
TRUCK_COLOURS = [(0.88, 0.88, 0.86), (0.12, 0.22, 0.48), (0.62, 0.08, 0.08), (0.2, 0.2, 0.22)]
BOX_COLOURS = [(0.92, 0.92, 0.9), (0.8, 0.8, 0.78), (0.55, 0.57, 0.6)]
CAR_MIX = (("sedan", 0.45), ("hatch", 0.35), ("van", 0.2))  # proporción de cada forma entre los autos
BUS_ROUTES = ("bus", "trolleybus", "minibus", "share_taxi")
SKIP_SERVICE = {"parking_aisle", "driveway", "drive-through", "parking", "emergency_access"}
BUMPER_GAP = 1.6  # metros entre vehículos detenidos en cola
STOP_SETBACK = 1.0  # metros entre la línea de detención y el cruce o el paso peatonal
CROSSWALK = 3.0  # largo de un paso peatonal en el sentido de la calle
MAX_GRADE = 0.15  # más pendiente que esto en un tramo es un tablero o una rampa mal ubicados: sin vehículos
MIN_LANE, MAX_LANE = 2.5, 3.6
PARKED_SIZE = (4.6, 1.9)  # caja de un auto estacionado, para que el tránsito no lo pise
PARKED_SHIFT = 1.2  # cuánto puede correrse hacia el eje un vehículo para no pisar uno estacionado


def _hash(*values) -> float:
    return (zlib.crc32(":".join(str(v) for v in values).encode()) & 0xFFFFFF) / 0xFFFFFF


def _base(highway: str) -> str:
    return highway[:-5] if highway.endswith("_link") else highway


# ------------------------------------------------------------------ modelos


def _wheels(m: MeshBuilder, xs, width: float, radius: float) -> None:
    ring = [(radius * math.cos(a), radius + radius * math.sin(a)) for a in np.arange(8) * math.pi / 4 + math.pi / 8]
    for x in xs:
        for side in (-1, 1):
            y = side * (width / 2 - 0.14)
            _prism(m, [(x + px, pz) for px, pz in ring], y - 0.14, y + 0.14, TYRE)


def bus(colour_index: int) -> dict:
    """Bus urbano de 12 m: caja con franja de ventanas, parabrisas y dos ejes. Mira hacia +x."""
    length, width = SIZES["bus"]
    half = length / 2
    paint = BUS_COLOURS[colour_index % len(BUS_COLOURS)]
    m = MeshBuilder()
    _prism(m, [(-half, 0.38), (half, 0.38), (half, 2.95), (half - 0.15, 3.1), (-half + 0.1, 3.1), (-half, 3.0)], -width / 2, width / 2, paint)
    # Ventanas laterales y parabrisas: un vidrio apenas más ancho que la caja.
    _prism(m, [(-half + 0.5, 1.2), (half + 0.02, 1.0), (half + 0.02, 2.6), (-half + 0.5, 2.6)], -width / 2 - 0.02, width / 2 + 0.02, GLASS)
    _prism(m, [(-1.6, 3.1), (1.6, 3.1), (1.5, 3.32), (-1.5, 3.32)], -width / 2 + 0.35, width / 2 - 0.35, (0.32, 0.33, 0.35))  # equipo de clima
    _wheels(m, (-half + 2.9, half - 2.6), width, 0.5)
    return {"paint": m}


def truck(colour_index: int) -> dict:
    """Camión de reparto: cabina, chasis y caja de carga. Mira hacia +x."""
    length, width = SIZES["truck"]
    half = length / 2
    cab = TRUCK_COLOURS[colour_index % len(TRUCK_COLOURS)]
    box = BOX_COLOURS[colour_index % len(BOX_COLOURS)]
    m = MeshBuilder()
    _prism(m, [(-half, 0.5), (half - 0.1, 0.5), (half - 0.1, 0.95), (-half, 0.95)], -width / 2 + 0.15, width / 2 - 0.15, (0.12, 0.12, 0.13))
    _prism(m, [(-half, 0.95), (half - 1.95, 0.95), (half - 1.95, 3.45), (-half, 3.45)], -width / 2, width / 2, box)
    _prism(m, [(half - 1.85, 0.6), (half, 0.6), (half, 1.55), (half - 0.25, 2.65), (half - 1.85, 2.75)], -width / 2 + 0.05, width / 2 - 0.05, cab)
    _prism(m, [(half - 0.4, 1.6), (half + 0.02, 1.55), (half - 0.24, 2.55), (half - 0.55, 2.58)], -width / 2 + 0.15, width / 2 - 0.15, GLASS)
    _wheels(m, (-half + 1.7, half - 1.2), width, 0.48)
    return {"paint": m}


def model(kind: str, colour: int) -> dict:
    """Mallas del vehículo ``kind`` (sedan, hatch, van, bus, truck) en el color ``colour``."""
    if kind == "bus":
        return bus(colour)
    if kind == "truck":
        return truck(colour)
    return car(kind, colour)


def model_key(kind: str, colour: int) -> str:
    """Nombre del modelo (y del ``.glb`` propio que lo reemplaza con ``--models``): car_sedan_2, bus_1, truck_3…"""
    return f"{kind}_{colour + 1}" if kind in ("bus", "truck") else f"car_{kind}_{colour + 1}"


def colours(kind: str) -> int:
    return len(BUS_COLOURS) if kind == "bus" else len(TRUCK_COLOURS) if kind == "truck" else len(CAR_COLOURS)


# ------------------------------------------------------------------ recorridos de bus

BUS_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
relation["type"="route"]["route"~"^({routes})$"];
out body;"""


def bus_ways(data: dict) -> dict[int, int]:
    """Cuántos recorridos de bus pasan por cada vía, según las relaciones ``route=bus`` de una respuesta de Overpass."""
    out: dict[int, int] = {}
    for el in (data or {}).get("elements", []):
        if el.get("type") != "relation" or (el.get("tags") or {}).get("route") not in BUS_ROUTES:
            continue
        for member in {int(m["ref"]) for m in el.get("members") or [] if m.get("type") == "way" and "ref" in m}:
            out[member] = out.get(member, 0) + 1
    return out


def fetch_bus_ways(fetcher, south: float, west: float, north: float, east: float) -> dict[int, int]:
    """Consulta aparte y opcional: si no sale (sin red y sin caché), los buses se reparten solo por tipo de vía."""
    from .fetch import FetchError
    from .osm import OVERPASS_URLS, _complete

    query = BUS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}", routes="|".join(BUS_ROUTES))
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return {}
        return bus_ways(json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete)))
    except (FetchError, ValueError, AttributeError, OSError):
        return {}


# ------------------------------------------------------------------ dónde van


def drivable(edge: dict) -> bool:
    """Si en el tramo puede verse un vehículo circulando: una calle dibujada en el modelo, a la vista y sin rotonda."""
    if edge.get("kind") != "road" or not edge.get("in_model", True):
        return False
    if edge.get("tunnel") or edge.get("covered") or edge.get("indoor") or edge.get("layer", 0) < 0 or edge.get("roundabout"):
        return False
    if edge["highway"] == "service" and edge.get("subtype", "") in SKIP_SERVICE:
        return False
    return bool(edge.get("car")) or edge["highway"] == "busway"


def _share(table: dict, highway: str) -> float:
    base = _base(highway)
    value = float(table.get(highway, table.get(base, 0.0)))
    return value


def mix(edge: dict, tags: dict, rule: dict, routes: int, known_routes: bool) -> tuple[float, float]:
    """Fracción de buses y de camiones en un tramo."""
    highway = edge["highway"]
    if highway == "busway" or not edge.get("car"):
        return 1.0, 0.0  # solo buses: vía exclusiva
    if routes:
        bus_share = min(0.45, float(rule["bus_share_route"]) * (1.0 + 0.25 * (min(routes, 5) - 1)))
    elif known_routes:
        bus_share = 0.0  # se sabe por dónde pasan los buses, y por aquí no
    else:
        bus_share = _share(rule["bus_share"], highway)
    if any(key in tags for key in ("lanes:bus", "bus:lanes", "lanes:psv", "psv:lanes", "busway", "busway:both", "busway:left", "busway:right")):
        bus_share = max(bus_share, float(rule["bus_share_route"]))
    hgv = tags.get("hgv") or tags.get("goods") or ""
    if hgv in ("no", "destination", "delivery") or tags.get("maxweight") in ("3.5", "3,5"):
        truck_share = 0.0 if hgv == "no" else 0.02
    elif hgv == "designated":
        truck_share = 0.25
    else:
        truck_share = _share(rule["truck_share"], highway)
    return bus_share, truck_share


def _pick(edge: dict, key, bus_share: float, truck_share: float) -> tuple[str, int]:
    roll = _hash(*key, 1)
    if roll < bus_share:
        kind = "bus"
    elif roll < bus_share + truck_share:
        kind = "truck"
    else:
        pick, acc = _hash(*key, 2), 0.0
        kind = CAR_MIX[-1][0]
        for shape, share in CAR_MIX:
            acc += share
            if pick < acc:
                kind = shape
                break
    return kind, int(_hash(*key, 3) * colours(kind)) % colours(kind)


def _polyline(edge: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Eje del tramo en planta (x este, y norte), su altura y la distancia acumulada."""
    pts = np.asarray(edge["points"], dtype=np.float64)
    xy = np.column_stack([pts[:, 0], -pts[:, 2]])
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))])
    return xy, pts[:, 1], s


def _at(xy: np.ndarray, z: np.ndarray, s: np.ndarray, where: float) -> tuple[float, float, float, float, float]:
    """Punto del eje a ``where`` metros del inicio: (x, y, altura, dx, dy) con (dx, dy) unitario."""
    k = int(np.clip(np.searchsorted(s, where, side="right") - 1, 0, len(s) - 2))
    seg = max(s[k + 1] - s[k], 1e-9)
    t = float(np.clip((where - s[k]) / seg, 0.0, 1.0))
    d = (xy[k + 1] - xy[k]) / seg
    p = xy[k] + (xy[k + 1] - xy[k]) * t
    return float(p[0]), float(p[1]), float(z[k] + (z[k + 1] - z[k]) * t), float(d[0]), float(d[1])


def lane_offsets(edge: dict, forward: bool, left_hand: bool) -> list[float]:
    """Desplazamiento lateral (m, + hacia la derecha de quien circula) del centro de cada pista de un sentido.

    La pista 0 es la más cercana al eje (la rápida); la última, la de la vereda."""
    lanes = int(edge.get("lanes_forward" if forward else "lanes_backward") or 0)
    if lanes <= 0:
        return []
    total = max(1, int(edge.get("lanes") or 1))
    width = float(edge.get("width") or total * 3.3)
    lane = float(np.clip(width / total, MIN_LANE, MAX_LANE))
    side = -1.0 if left_hand else 1.0
    if edge.get("oneway"):
        # Calzada entera para un sentido: pistas repartidas en torno al eje, la 0 al lado contrario de la vereda.
        return [side * (k - (lanes - 1) / 2.0) * lane for k in range(lanes)]
    if total == 1:
        return [side * min(width / 4.0, 1.4)]  # una sola pista compartida: cada sentido se carga a su lado
    return [side * (k + 0.5) * lane for k in range(lanes)]


def _minor(edge: dict) -> bool:
    """Entradas a garajes y pasillos de estacionamiento: no cortan la calle a la que salen."""
    return edge.get("kind") == "road" and edge["highway"] == "service" and edge.get("subtype", "") in SKIP_SERVICE


def _signature(edge: dict, reverse: bool) -> tuple:
    forward, backward = int(edge.get("lanes_forward") or 0), int(edge.get("lanes_backward") or 0)
    if reverse:
        forward, backward = backward, forward
    return (_base(edge["highway"]), forward, backward, bool(edge.get("oneway")), round(float(edge.get("width") or 0.0)), edge.get("driving_side", ""))


def _node_kinds(graph: dict, ok: list[bool]) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[list[int]]]:
    """Por nodo: ancho de la calle más ancha, si lo toca una vía peatonal, cuántas calles que importan lo tocan
    (sin contar entradas a garajes) y los tramos con vehículos que llegan a él."""
    nodes, edges = graph["nodes"], graph["edges"]
    widest = np.zeros(len(nodes))
    walks = np.zeros(len(nodes), dtype=bool)
    roads = np.zeros(len(nodes), dtype=int)
    incident: list[list[int]] = [[] for _ in nodes]
    for e in edges:
        for n in {e["from"], e["to"]}:
            if e["kind"] != "road":
                walks[n] = True
            elif not _minor(e):
                widest[n] = max(widest[n], float(e.get("width") or 0.0))
                roads[n] += 1 if e["from"] != e["to"] else 2
            if ok[e["id"]]:
                incident[n].append(e["id"])
    return widest, walks, roads, incident


def _runs(graph: dict, ok: list[bool], roads: np.ndarray, incident: list[list[int]]) -> list[list[tuple[int, bool]]]:
    """Tramos encadenados donde la calle sigue igual (mismo tipo, pistas y ancho) a través de nodos sin cruce:
    [(tramo, recorrido al revés)]. Así un paso peatonal a media cuadra no corta la calle en pedazos."""
    edges = graph["edges"]
    used = [False] * len(edges)

    def through(node: int, came: int, reverse_came: bool) -> tuple[int, bool] | None:
        if roads[node] != 2 or len(incident[node]) != 2:
            return None
        other = incident[node][0] if incident[node][1] == came else incident[node][1]
        if other == came or used[other]:
            return None
        e = edges[other]
        reverse = e["to"] == node  # se recorre desde ``node`` hacia afuera
        if e["from"] == e["to"] or _signature(e, reverse) != _signature(edges[came], reverse_came):
            return None
        return other, reverse

    out = []
    for start in range(len(edges)):
        if not ok[start] or used[start]:
            continue
        used[start] = True
        run = [(start, False)]
        # Hacia adelante desde el final del tramo, y hacia atrás desde su inicio.
        while True:
            eid, rev = run[-1]
            tail = edges[eid]["from"] if rev else edges[eid]["to"]
            step = through(tail, eid, rev)
            if step is None:
                break
            used[step[0]] = True
            run.append(step)
        while True:
            eid, rev = run[0]
            head = edges[eid]["to"] if rev else edges[eid]["from"]
            step = through(head, eid, not rev)
            if step is None:
                break
            used[step[0]] = True
            run.insert(0, (step[0], not step[1]))
        out.append(run)
    return out


def _footprint(x: float, y: float, dx: float, dy: float, length: float, width: float) -> np.ndarray:
    ux, uy, vx, vy = dx * length / 2, dy * length / 2, -dy * width / 2, dx * width / 2
    return np.array([[x + ux + vx, y + uy + vy], [x + ux - vx, y + uy - vy], [x - ux - vx, y - uy - vy], [x - ux + vx, y - uy + vy]])


class _Run:
    """Una cadena de tramos vista como una sola línea: eje, altura y dónde empieza cada tramo."""

    def __init__(self, graph: dict, run: list[tuple[int, bool]]):
        edges = graph["edges"]
        xy_parts, z_parts, self.parts, self.nodes = [], [], [], []
        at = 0.0
        for k, (eid, rev) in enumerate(run):
            exy, ez, es = _polyline(edges[eid])
            if rev:
                exy, ez = exy[::-1], ez[::-1]
            length = float(es[-1])
            self.parts.append((edges[eid], rev, at, at + length))
            e = edges[eid]
            first, last = (e["to"], e["from"]) if rev else (e["from"], e["to"])
            if k == 0:
                self.nodes.append((first, 0.0))
            self.nodes.append((last, at + length))
            xy_parts.append(exy if k == 0 else exy[1:])
            z_parts.append(ez if k == 0 else ez[1:])
            at += length
        self.xy, self.z = np.vstack(xy_parts), np.concatenate(z_parts)
        self.s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(self.xy, axis=0), axis=1))])
        self.length = at
        self.edge = self.parts[0][0]

    def part(self, d: float) -> tuple[dict, bool, float]:
        """Tramo en el metro ``d`` de la cadena, si va al revés y el metro dentro del tramo (desde su nodo «from»)."""
        for edge, rev, a, b in self.parts:
            if d <= b or edge is self.parts[-1][0]:
                local = float(np.clip(d - a, 0.0, b - a))
                return edge, rev, (b - a) - local if rev else local
        raise AssertionError


def plan(graph: dict, rules: dict, routes: dict[int, int] | None = None, way_tags: dict[int, dict] | None = None, area=None, carriage=None,
         tile: float | None = None, parked=None) -> list[dict]:  # fmt: skip
    """Vehículos sobre las pistas del grafo: lista de dicts con posición (x, y en el plano local; z la del grafo),
    giro, tipo, color, tramo, sentido, pista, desplazamiento, metro a lo largo del tramo y si está detenido.

    ``routes`` dice cuántos recorridos de bus pasan por cada vía (osm_id); ``way_tags`` aporta etiquetas que el grafo
    no guarda (``hgv``, pistas de bus). Con ``area`` solo quedan los que caen dentro; con ``carriage`` (la calzada
    del modelo) se descartan los que asomarían fuera de ella. ``tile`` fija el lado de la tesela para el tope.
    ``parked`` son puestos de estacionamiento [(x, y, giro)] en la calzada: quien circula por la pista de afuera
    se corre hacia el eje para no pisarlos, o no aparece."""
    rule = rules["traffic"]
    routes = routes or {}
    way_tags = way_tags or {}
    left_default = graph.get("driving_side", "right") == "left"
    nodes, edges = graph["nodes"], graph["edges"]
    scale = float(rule.get("scale", 1.0))
    density = rule["density"]
    queue_max = int(rule.get("queue", 6))

    ok = []
    for e in edges:
        good = drivable(e)
        if good and e.get("bridge"):
            # Un tablero con saltos de altura es un puente mal ubicado: mejor sin vehículos.
            _, z, s = _polyline(e)
            good = not np.any(np.abs(np.diff(z)) > MAX_GRADE * np.maximum(np.diff(s), 1.0))
        ok.append(good)
    widest, walks, roads, incident = _node_kinds(graph, ok)

    def clearance(node: int, end: bool) -> float:
        """Metros libres a cada lado de un nodo: cruces de calles, pasos peatonales y semáforos."""
        n = nodes[node]
        if n.get("boundary"):
            return 0.0
        crossing = bool(walks[node] or n.get("crossing") or n.get("signal", -1) >= 0)
        if end and roads[node] != 2:
            # Cruce de calles (o fin de calle): la mitad de la más ancha y, con paso peatonal o semáforo, el paso entero.
            return widest[node] / 2.0 + STOP_SETBACK + (CROSSWALK if crossing else 0.0)
        return CROSSWALK / 2.0 + STOP_SETBACK if crossing else 0.0

    def red(node: int, phase: int) -> bool:
        signal = int(nodes[node].get("signal", -1))
        return phase >= 0 and signal >= 0 and phase != int(_hash("verde", signal) < 0.5)

    queued: list[dict] = []
    flowing: list[dict] = []
    for chain in _runs(graph, ok, roads, incident):
        run = _Run(graph, chain)
        edge = run.edge
        per_km = _share(density, edge["highway"]) * scale * (0.6 if edge["highway"].endswith("_link") else 1.0)
        if per_km <= 0 or run.length < 4.0:
            continue
        left_hand = edge.get("driving_side", "left" if left_default else "right") == "left"
        # Zonas libres a lo largo de la cadena: (desde, hasta, nodo, ¿es el final?).
        zones = []
        for k, (node, at) in enumerate(run.nodes):
            end = k in (0, len(run.nodes) - 1)
            c = clearance(node, end)
            if c > 0:
                zones.append((at - c, at + c, node, k))
        for along_run in (True, False):
            # Pistas de la cadena en este sentido: las del primer tramo según cómo se recorre.
            first_edge, first_rev = edge, chain[0][1]
            offsets = lane_offsets(first_edge, along_run != first_rev, left_hand)
            if not offsets:
                continue
            total = run.length

            def travel(d: float) -> float:
                return d if along_run else total - d

            # En el sentido de la marcha: zonas como (desde, hasta) en metros recorridos, y si hay rojo al final.
            spans = []
            for lo, hi, node, k in zones:
                a, b = sorted((travel(lo), travel(hi)))
                stop_red = False
                if 0 < k < len(run.nodes) - 1 or (k == len(run.nodes) - 1) == along_run:
                    # Semáforo al que se llega: fase del tramo que entra al nodo en el sentido de la marcha.
                    edge_in, rev_in, *_ = run.parts[k - 1] if along_run else run.parts[k] if k < len(run.parts) else run.parts[-1]
                    at_to = (not rev_in) if along_run else rev_in  # el nodo es el «to» del tramo que entra
                    phases = edge_in.get("signal_phase") or [-1, -1]
                    stop_red = red(node, phases[1] if at_to else phases[0])
                spans.append((a, b, stop_red))
            spans.sort()
            begin = max([b for a, b, _ in spans if a <= 0.0] + [0.0])
            for lane, offset in enumerate(offsets):
                key = (edge["osm_id"], edge["id"], int(along_run), lane)
                mean_gap = 1000.0 / per_km
                front = total  # metro (en el sentido de la marcha) que el próximo vehículo no puede pasar
                pending = 0  # vehículos que faltan en la cola detenida que se está armando
                gap = mean_gap * _hash(*key, "inicio")
                for k in range(10_000):
                    stopped = pending > 0
                    head = front - (0.0 if stopped else gap)
                    passed = [zone[0] for zone in spans if zone[2] and head <= zone[0] < front]
                    if passed and not stopped:
                        # Un semáforo en rojo entre el vehículo de adelante y este: la cola empieza en su línea de detención.
                        front = max(passed)
                        pending = 1 + int(_hash(*key, "cola", round(front)) * queue_max * min(1.0, per_km / 8.0))
                        continue
                    edge_here, _, _ = run.part(travel(min(max(head - 2.0, 0.0), total)))
                    bus_share, truck_share = mix(edge_here, way_tags.get(edge_here["osm_id"], {}), rule, routes.get(edge_here["osm_id"], 0), bool(routes))
                    kind, colour = _pick(edge_here, (*key, "v", k), bus_share, truck_share)
                    length = SIZES[kind][0]
                    rear = head - length
                    if rear < begin:
                        break
                    inside = [zone for zone in spans if zone[0] < head and zone[1] > rear]
                    if inside:
                        # Quedaría sobre un cruce o un paso peatonal: se detiene antes, en cola si ahí hay rojo.
                        start, _, is_red = min(inside)
                        front = start
                        pending = 1 + int(_hash(*key, "cola", round(start)) * queue_max * min(1.0, per_km / 8.0)) if is_red else 0
                        gap = 0.0 if is_red else mean_gap * _hash(*key, "tras", round(start))
                        continue
                    v = _vehicle(run, travel(head - length / 2.0), along_run, lane, offset, kind, colour, stopped)
                    (queued if stopped else flowing).append(v)
                    if stopped:
                        pending -= 1
                        front = rear - BUMPER_GAP
                        gap = 0.0 if pending else 4.0 + mean_gap * _hash(*key, "fin", k)
                    else:
                        front = rear
                        gap = max(6.0, mean_gap * (0.35 + 1.3 * _hash(*key, "hueco", k)))

    kept: list[dict] = []
    boxes: list = []
    grid: dict[tuple[int, int], list[int]] = {}
    road_area = None
    if carriage is not None and not carriage.is_empty:
        road_area = carriage.buffer(0.3, quad_segs=2)
        shapely.prepare(road_area)
    if area is not None:
        shapely.prepare(area)
    def hits(poly, cell, parked_only: bool) -> bool:
        near = [i for a in (-1, 0, 1) for b in (-1, 0, 1) for i in grid.get((cell[0] + a, cell[1] + b), [])]
        return any(boxes[i].intersects(poly) for i in near if not parked_only or i < parked_boxes)

    # Autos estacionados en la calzada (franjas junto a la solera): obstáculos que la pista de afuera esquiva.
    for x, y, yaw in parked or []:
        grid.setdefault((int(x // 16.0), int(y // 16.0)), []).append(len(boxes))
        boxes.append(shapely.Polygon(_footprint(x, y, math.cos(yaw), math.sin(yaw), PARKED_SIZE[0], PARKED_SIZE[1])))
    parked_boxes = len(boxes)
    for v in queued + flowing:
        length, width = SIZES[v["kind"]]
        if area is not None and not shapely.contains_xy(area, v["x"], v["y"]):
            continue
        cell = (int(v["x"] // 16.0), int(v["y"] // 16.0))
        # Si la pista choca con un auto estacionado, el vehículo se corre hacia el eje (hasta ``PARKED_SHIFT``).
        shifts = [0.0] + ([s * PARKED_SHIFT for s in (0.5, 1.0)] if parked_boxes and v["offset"] else [])
        for shift in shifts:
            toward = -math.copysign(shift, v["offset"]) if shift else 0.0
            x, y = v["x"] + v["dy"] * toward, v["y"] - v["dx"] * toward
            poly = shapely.Polygon(_footprint(x, y, v["dx"], v["dy"], length + 0.6, width + 0.2))
            if shift == shifts[-1] or not hits(poly, cell, True):
                break
        if shift:
            v.update(x=x, y=y, offset=round(v["offset"] + toward, 2))
        foot = _footprint(v["x"], v["y"], v["dx"], v["dy"], length, width - 0.3)
        if road_area is not None and not v["bridge"] and not shapely.contains_xy(road_area, foot[:, 0], foot[:, 1]).all():
            continue  # asomaría a la vereda o a un bandejón (los tableros de puente se dibujan aparte y no cuentan)
        if hits(poly, cell, False):
            continue  # dos calles que se juntan, una vía dibujada dos veces o un auto estacionado: uno solo
        grid.setdefault(cell, []).append(len(boxes))
        boxes.append(poly)
        kept.append(v)
    return cap(kept, float(tile or rule.get("tile", 250.0)), int(rule.get("per_tile", 150)), int(rule.get("max", 1500)))


def _vehicle(run: _Run, d: float, along_run: bool, lane: int, offset: float, kind: str, colour: int, stopped: bool) -> dict:
    """Vehículo con su centro en el metro ``d`` de la cadena, en el sentido de la cadena o en contra."""
    x, y, height, dx, dy = _at(run.xy, run.z, run.s, d)
    if not along_run:
        dx, dy = -dx, -dy
    x, y = x + dy * offset, y - dx * offset  # derecha de la marcha: (dy, -dx)
    ahead = _at(run.xy, run.z, run.s, float(np.clip(d + 2.0, 0.0, run.length)))[2] - _at(run.xy, run.z, run.s, float(np.clip(d - 2.0, 0.0, run.length)))[2]
    grade = (ahead / 4.0) * (1.0 if along_run else -1.0)  # pendiente en el sentido de la marcha (dz por metro)
    edge, rev, local = run.part(d)
    speed = 0.0 if stopped else round(float(edge.get("maxspeed") or 30) / 3.6 * (0.6 + 0.3 * _hash(edge["id"], lane, round(d))), 1)
    return {"x": x, "y": y, "z": height, "dx": dx, "dy": dy, "yaw": math.atan2(dy, dx), "kind": kind, "colour": colour, "edge": int(edge["id"]),
            "forward": along_run != rev, "lane": lane, "offset": round(offset, 2), "s": round(local, 2), "stopped": stopped, "speed": speed,
            "bridge": bool(edge.get("bridge")), "grade": round(float(grade), 4)}  # fmt: skip



def cap(vehicles: list[dict], tile: float, per_tile: int, total: int) -> list[dict]:
    """Tope por tesela y tope general: se quedan primero los detenidos en cola y luego un sorteo fijo del resto."""
    tile = max(tile, 1.0)

    def rank(v: dict) -> tuple:
        return (not v["stopped"], _hash(v["edge"], v["forward"], v["lane"], v["s"]))

    cells: dict[tuple[int, int], list[dict]] = {}
    for v in vehicles:
        cells.setdefault((int(math.floor(v["x"] / tile)), int(math.floor(v["y"] / tile))), []).append(v)
    out = [v for group in cells.values() for v in sorted(group, key=rank)[: max(0, per_tile)]]
    if len(out) > total:
        out = sorted(out, key=rank)[: max(0, total)]
    return sorted(out, key=lambda v: (v["edge"], not v["forward"], v["lane"], v["s"]))
