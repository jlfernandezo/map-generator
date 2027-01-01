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
* entre los autos, la mezcla de ``mapgen.vehicles``: sedanes, hatchbacks, SUV, pickups, furgones, motos y taxis
  según el tipo de vía, la zona (más furgones y camiones en zonas comerciales e industriales) y el país; los
  buses con el color de su recorrido si OSM lo anota (``colour`` de la relación);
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
import shapely.ops

from . import vehicle_boxes, vehicles

# Largo y ancho de cada tipo de vehículo (ver ``mapgen.vehicles``).
SIZES = vehicles.SIZES
BUS_ROUTES = ("bus", "trolleybus", "minibus", "share_taxi")
SKIP_SERVICE = {"parking_aisle", "driveway", "drive-through", "parking", "emergency_access"}
BUMPER_GAP = 1.4  # metros entre vehículos detenidos en cola (más un poco según el largo, ver ``min_gap``)
FOLLOW_GAP = 2.5  # metros entre vehículos andando (más medio largo del mayor de los dos, ver ``min_gap``)
STOP_SETBACK = 1.0  # metros entre la línea de detención y el cruce o el paso peatonal
CROSSWALK = 3.0  # largo de un paso peatonal en el sentido de la calle
MAX_GRADE = 0.15  # más pendiente que esto en un tramo es un tablero o una rampa mal ubicados: sin vehículos
MIN_LANE, MAX_LANE = 2.5, 3.6
PARKED_SIZE = (4.6, 1.9)  # caja de un auto estacionado, para que el tránsito no lo pise
PARKED_SHIFT = 1.2  # cuánto puede correrse hacia el eje un vehículo para no pisar uno estacionado
CLEAR_MARGIN = 0.25  # holgura mínima (m) entre las cajas de dos vehículos, o de un vehículo y un obstáculo
JUNCTION_REACH = 40.0  # tope (m) de la zona de un cruce medida a lo largo de cada calle


def min_gap(length: float, stopped: bool) -> float:
    """Separación mínima (m) entre un vehículo y el de adelante en la misma pista, según el largo del mayor de los
    dos: en cola, poco más que el espacio entre parachoques; andando, la distancia de seguimiento crece con el largo."""
    return BUMPER_GAP + 0.05 * length if stopped else FOLLOW_GAP + 0.5 * length


def _hash(*values) -> float:
    return (zlib.crc32(":".join(str(v) for v in values).encode()) & 0xFFFFFF) / 0xFFFFFF


def _base(highway: str) -> str:
    return highway[:-5] if highway.endswith("_link") else highway


# ------------------------------------------------------------------ modelos


def model(kind: str, colour: int, livery: str | None = None, curb_side: int = -1, detail: str = "full", liveries=None) -> dict:
    """Mallas del vehículo ``kind`` (sedan, hatch, suv, pickup, taxi, van, moto, bus, truck) en el color ``colour``."""
    return vehicles.build(kind, colour, livery, curb_side, detail, liveries)


def model_key(kind: str, colour: int, livery: str | None = None, curb_side: int = -1) -> str:
    """Nombre del modelo (y del ``.glb`` propio que lo reemplaza con ``--models``): car_sedan_2, bus_1, truck_3…"""
    return vehicles.model_key(kind, colour, livery, curb_side)


def colours(kind: str) -> int:
    return vehicles.paint_count(kind)


# ------------------------------------------------------------------ recorridos de bus

BUS_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
relation["type"="route"]["route"~"^({routes})$"];
out body;"""


def bus_ways(data: dict) -> dict[int, int]:
    """Cuántos recorridos de bus pasan por cada vía, según las relaciones ``route=bus`` de una respuesta de Overpass."""
    return bus_routes(data)[0]


def bus_routes(data: dict) -> tuple[dict[int, int], dict[int, tuple[str, ...]]]:
    """Por cada vía: cuántos recorridos de bus pasan y los colores («#rrggbb») que OSM anota en ellos
    (``colour`` del recorrido o, si falta, ``network:colour``), para pintar los buses con su librea."""
    counts: dict[int, int] = {}
    tones: dict[int, set] = {}
    for el in (data or {}).get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") != "relation" or tags.get("route") not in BUS_ROUTES:
            continue
        tone = vehicles.normalize_colour(tags.get("colour") or tags.get("network:colour"))
        for member in {int(m["ref"]) for m in el.get("members") or [] if m.get("type") == "way" and "ref" in m}:
            counts[member] = counts.get(member, 0) + 1
            if tone:
                tones.setdefault(member, set()).add(tone)
    return counts, {way: tuple(sorted(found)) for way, found in tones.items()}


def fetch_bus_ways(fetcher, south: float, west: float, north: float, east: float) -> dict[int, int]:
    """Consulta aparte y opcional: si no sale (sin red y sin caché), los buses se reparten solo por tipo de vía."""
    return fetch_bus_routes(fetcher, south, west, north, east)[0]


def fetch_bus_routes(fetcher, south: float, west: float, north: float, east: float) -> tuple[dict[int, int], dict[int, tuple[str, ...]]]:
    """Como ``fetch_bus_ways``, más los colores de los recorridos por vía (ver ``bus_routes``)."""
    from .fetch import FetchError
    from .osm import OVERPASS_URLS, _complete

    query = BUS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}", routes="|".join(BUS_ROUTES))
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return {}, {}
        return bus_routes(json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete)))
    except (FetchError, ValueError, AttributeError, OSError):
        return {}, {}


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


def junction_zones(graph: dict) -> list[tuple[float, float, float, list[tuple[int, object]]]]:
    """Zonas de los cruces: por cada nodo donde llegan tres o más calles (sin contar entradas a garajes), su
    posición, su alcance y la franja de calzada de cada calle que llega, desde el nodo hasta donde puede tocar a
    otra (en una unión en ángulo cerrado las calzadas se pisan por más metros).

    Un vehículo no puede quedar sobre la franja de otra calle del cruce: así nadie queda detenido dentro del
    cruce ni montado sobre la calle con la que se une la suya."""
    nodes, edges = graph["nodes"], graph["edges"]
    arms: list[list[tuple[int, np.ndarray, float]]] = [[] for _ in nodes]
    for e in edges:
        if e.get("kind") != "road" or _minor(e) or e["from"] == e["to"] or len(e.get("points") or ()) < 2:
            continue
        xy, _, _ = _polyline(e)
        width = float(e.get("width") or max(1, int(e.get("lanes") or 1)) * 3.3)
        arms[e["from"]].append((e["id"], xy, width))
        arms[e["to"]].append((e["id"], xy[::-1], width))
    out = []
    for node, here in enumerate(arms):
        if len(here) < 3:
            continue
        centre = here[0][1][0]
        heads = []
        for _, xy, _ in here:
            line = shapely.LineString(xy)
            p = line.interpolate(min(5.0, line.length))
            d = np.array([p.x - centre[0], p.y - centre[1]])
            heads.append(d / max(np.linalg.norm(d), 1e-9))
        widest = max(w for _, _, w in here)
        reach = widest / 2.0 + 2.0
        for i in range(len(here)):
            for j in range(i + 1, len(here)):
                cos = float(np.clip(heads[i] @ heads[j], -1.0, 1.0))
                if cos > -0.5:  # menos de 120°: las dos calzadas se pisan cerca del nodo
                    sin = math.sqrt(max(0.0, 1.0 - cos * cos))
                    reach = max(reach, (here[i][2] + here[j][2]) / 2.0 / max(sin, 0.25) + 2.0)
        reach = min(reach, JUNCTION_REACH)
        strips = []
        for eid, xy, width in here:
            line = shapely.LineString(xy)
            piece = shapely.ops.substring(line, 0.0, min(reach, line.length)) if line.length > reach else line
            strip = piece.buffer(width / 2.0, cap_style="flat", quad_segs=2)
            shapely.prepare(strip)
            strips.append((eid, strip))
        out.append((float(centre[0]), float(centre[1]), reach, strips))
    return out


def graph_decks(graph: dict) -> list:
    """Tableros de los puentes del grafo (calles y pasarelas), con la altura de su calzada: un vehículo de otra
    calle no puede quedar metido bajo una losa que baja hasta él (la rampa de un paso sobre nivel vecino)."""
    out = []
    for e in graph["edges"]:
        if e.get("bridge") and not e.get("tunnel") and len(e.get("points") or ()) >= 2:
            xy, z, _ = _polyline(e)
            width = float(e.get("width") or max(1, int(e.get("lanes") or 1)) * 3.3)
            out.append(vehicle_boxes.Deck(xy, z, width / 2.0 + 0.5, edge=int(e["id"])))
    return out


def in_junction(v: dict, zones: list) -> bool:
    """Si la planta del vehículo ``v`` pisa la franja de otra calle de un cruce cercano."""
    length, width = SIZES[v["kind"]]
    foot = None
    for x, y, reach, strips in zones:
        if math.hypot(v["x"] - x, v["y"] - y) > reach + length:
            continue
        if foot is None:
            # Un poco más chica que el vehículo: rozar el borde de la franja (la pintura) no cuenta.
            foot = shapely.Polygon(_footprint(v["x"], v["y"], v["dx"], v["dy"], length - 0.4, width - 0.4))
        if any(eid != v["edge"] and strip.intersects(foot) for eid, strip in strips):
            return True
    return False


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
         tile: float | None = None, parked=None, obstacles=None, decks=None, stats: dict | None = None, zones=None,
         route_colours: dict[int, tuple] | None = None) -> list[dict]:  # fmt: skip
    """Vehículos sobre las pistas del grafo: lista de dicts con posición (x, y en el plano local; z la del grafo),
    giro, tipo, color, tramo, sentido, pista, desplazamiento, metro a lo largo del tramo y si está detenido.

    ``routes`` dice cuántos recorridos de bus pasan por cada vía (osm_id); ``way_tags`` aporta etiquetas que el grafo
    no guarda (``hgv``, pistas de bus). Con ``area`` solo quedan los que caen dentro; con ``carriage`` (la calzada
    del modelo) se descartan los que asomarían fuera de ella. ``tile`` fija el lado de la tesela para el tope.
    ``parked`` son puestos de estacionamiento [(x, y, giro)] en la calzada: quien circula por la pista de afuera
    se corre hacia el eje para no pisarlos, o no aparece. ``zones`` son [(polígono, uso)] de ``landuse`` comercial,
    de tiendas o industrial (cambian la mezcla, ver ``mapgen.vehicles``); ``route_colours``, los colores de los
    recorridos de bus por vía (osm_id): el bus lleva esa librea (``livery`` en el dict).

    Al final, una revisión con cajas orientadas (``mapgen.vehicle_boxes``) quita los vehículos que tocan a otro, a
    un obstáculo fijo de ``obstacles`` (cajas de autos estacionados de verdad, paraderos) o a la losa de uno de los
    tableros de ``decks``. Tampoco quedan vehículos dentro de un cruce ni asomando fuera de ``area``. En ``stats``
    (si se da) se suman los que se quitaron por cada causa."""
    rule = rules["traffic"]
    routes = routes or {}
    way_tags = way_tags or {}
    left_default = graph.get("driving_side", "right") == "left"
    nodes, edges = graph["nodes"], graph["edges"]
    scale = float(rule.get("scale", 1.0))
    density = rule["density"]
    queue_max = int(rule.get("queue", 6))
    fleet = vehicles.Fleet(rules)
    zone_at = vehicles.zone_finder(zones)
    route_colours = route_colours or {}
    zone_of: dict[int, str] = {}

    def zone(edge: dict) -> str:
        if edge["id"] not in zone_of:
            xy, _, s = _polyline(edge)
            mid = _at(xy, np.zeros(len(xy)), s, float(s[-1]) / 2.0) if len(xy) > 1 else (0.0, 0.0)
            zone_of[edge["id"]] = zone_at(float(mid[0]), float(mid[1])) if len(xy) > 1 else ""
        return zone_of[edge["id"]]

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
                ahead = 0.0  # largo del vehículo de adelante en la pista (0: no hay, o es una línea de detención)
                for k in range(10_000):
                    stopped = pending > 0
                    head = front - (min_gap(ahead, True) if stopped and ahead else 0.0 if stopped else max(gap, min_gap(ahead, False) if ahead else 0.0))
                    passed = [zone[0] for zone in spans if zone[2] and head <= zone[0] < front]
                    if passed and not stopped:
                        # Un semáforo en rojo entre el vehículo de adelante y este: la cola empieza en su línea de detención.
                        front, ahead = max(passed), 0.0
                        pending = 1 + int(_hash(*key, "cola", round(front)) * queue_max * min(1.0, per_km / 8.0))
                        continue
                    edge_here, _, _ = run.part(travel(min(max(head - 2.0, 0.0), total)))
                    bus_share, truck_share = mix(edge_here, way_tags.get(edge_here["osm_id"], {}), rule, routes.get(edge_here["osm_id"], 0), bool(routes))
                    kind, colour, livery = fleet.pick((*key, "v", k), edge_here["highway"], zone(edge_here), bus_share, truck_share,
                                                      route_colours.get(edge_here["osm_id"], ()))  # fmt: skip
                    length = SIZES[kind][0]
                    if ahead:
                        # Separación según el largo de los dos: detrás de un bus (o siendo uno) se deja más espacio.
                        head = min(head, front - min_gap(max(length, ahead), stopped))
                    rear = head - length
                    if rear < begin:
                        break
                    inside = [zone for zone in spans if zone[0] < head and zone[1] > rear]
                    if inside:
                        # Quedaría sobre un cruce o un paso peatonal: se detiene antes, en cola si ahí hay rojo.
                        start, _, is_red = min(inside)
                        front, ahead = start, 0.0
                        pending = 1 + int(_hash(*key, "cola", round(start)) * queue_max * min(1.0, per_km / 8.0)) if is_red else 0
                        gap = 0.0 if is_red else mean_gap * _hash(*key, "tras", round(start))
                        continue
                    v = _vehicle(run, travel(head - length / 2.0), along_run, lane, offset, kind, colour, stopped)
                    if livery:
                        v["livery"] = livery
                    (queued if stopped else flowing).append(v)
                    front, ahead = rear, length
                    if stopped:
                        pending -= 1
                        gap = 0.0 if pending else 4.0 + mean_gap * _hash(*key, "fin", k)
                    else:
                        gap = max(6.0, mean_gap * (0.35 + 1.3 * _hash(*key, "hueco", k)))

    candidates: list[dict] = []
    parked_polys: list = []
    grid: dict[tuple[int, int], list[int]] = {}
    road_area = None
    if carriage is not None and not carriage.is_empty:
        road_area = carriage.buffer(0.3, quad_segs=2)
        shapely.prepare(road_area)
    if area is not None:
        shapely.prepare(area)

    def hits_parked(poly, cell) -> bool:
        near = [i for a in (-1, 0, 1) for b in (-1, 0, 1) for i in grid.get((cell[0] + a, cell[1] + b), [])]
        return any(parked_polys[i].intersects(poly) for i in near)

    # Autos estacionados en la calzada (franjas junto a la solera): obstáculos que la pista de afuera esquiva.
    for x, y, yaw, *_ in parked or []:
        grid.setdefault((int(x // 16.0), int(y // 16.0)), []).append(len(parked_polys))
        parked_polys.append(shapely.Polygon(_footprint(x, y, math.cos(yaw), math.sin(yaw), PARKED_SIZE[0], PARKED_SIZE[1])))
    junctions = junction_zones(graph)
    removed = {"carriage": 0, "junction": 0, "border": 0}
    for v in queued + flowing:
        length, width = SIZES[v["kind"]]
        if area is not None and not shapely.contains_xy(area, v["x"], v["y"]):
            continue
        cell = (int(v["x"] // 16.0), int(v["y"] // 16.0))
        # Si la pista choca con un auto estacionado, el vehículo se corre hacia el eje (hasta ``PARKED_SHIFT``).
        shifts = [0.0] + ([s * PARKED_SHIFT for s in (0.5, 1.0)] if parked_polys and v["offset"] else [])
        for shift in shifts:
            toward = -math.copysign(shift, v["offset"]) if shift else 0.0
            x, y = v["x"] + v["dy"] * toward, v["y"] - v["dx"] * toward
            poly = shapely.Polygon(_footprint(x, y, v["dx"], v["dy"], length + 0.6, width + 0.2))
            if shift == shifts[-1] or not hits_parked(poly, cell):
                break
        if shift:
            v.update(x=x, y=y, offset=round(v["offset"] + toward, 2))
        foot = _footprint(v["x"], v["y"], v["dx"], v["dy"], length, width - 0.3)
        if road_area is not None and not v["bridge"] and not shapely.contains_xy(road_area, foot[:, 0], foot[:, 1]).all():
            removed["carriage"] += 1
            continue  # asomaría a la vereda o a un bandejón (los tableros de puente se dibujan aparte y no cuentan)
        if in_junction(v, junctions):
            removed["junction"] += 1
            continue  # dentro del cruce, o sobre la otra calle en una unión en ángulo cerrado
        if area is not None and not shapely.contains_xy(area, foot[:, 0], foot[:, 1]).all():
            # Asoma a la parte vecina del mapa: allá no se sabe de él y podría quedar otro encima. Solo enteros adentro.
            removed["border"] += 1
            continue
        candidates.append(v)

    # Revisión final con cajas orientadas de todo lo que hay en la escena: vehículos entre sí (también de pistas y
    # calles distintas, en curvas y uniones), autos estacionados, paraderos y tableros de puentes vecinos.
    fixed = [vehicle_boxes.box(x, y, yaw, PARKED_SIZE[0], PARKED_SIZE[1], "parked") for x, y, yaw, *_ in parked or []]
    fixed += list(obstacles or [])
    movers = [vehicle_boxes.box(v["x"], v["y"], v["yaw"], *SIZES[v["kind"]], v["kind"], v["z"], v["bridge"], v["edge"]) for v in candidates]
    keep, clash = vehicle_boxes.resolve(movers, fixed, [*graph_decks(graph), *(decks or [])], margin=CLEAR_MARGIN)
    kept = [v for v, ok_ in zip(candidates, keep) if ok_]
    if stats is not None:
        stats.update({key: stats.get(key, 0) + n for key, n in {**removed, **clash}.items()})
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
    limit = edge.get("maxspeed_forward" if along_run != rev else "maxspeed_backward") or edge.get("maxspeed") or 30
    speed = 0.0 if stopped else round(float(limit) / 3.6 * (0.6 + 0.3 * _hash(edge["id"], lane, round(d))), 1)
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


def on_deck(vehicle, spans):
    """La cota del eje puede superar a la de una pista en ladera sin que haya puente."""
    if vehicle.get("bridge"):
        return True
    x, y = vehicle["x"], vehicle["y"]
    for span in spans:
        if span.kind == "road" and shapely.contains_xy(span.footprint(), x, y) and abs(span.height(x, y) - vehicle["z"]) < 0.5:
            return True  # rampa sobre la prolongación de la calle a nivel
    return False


def obstructed_stalls(graph, spots, shapes):
    """Indices of synthetic parked vehicles covering a moving lane, including driveway mouths."""
    if not spots:
        return set()
    footprints = [
        shapely.Polygon(vehicle_boxes.box(x, y, yaw, *SIZES[kind]).corners())
        for (x, y, yaw), (kind, _) in zip(spots, shapes)
    ]
    index = shapely.STRtree(footprints)
    blocked = set()
    for edge in graph["edges"]:
        if not edge["in_model"] or edge.get("bridge") or not (edge["car"] or edge["highway"] == "busway"):
            continue
        # Local streets often share space with curb parking. Keep these
        # stalls and exclude obstructed streets from discretionary turns.
        if edge["highway"] in ("residential", "living_street", "unclassified", "track"):
            continue
        line = shapely.LineString([(x, -z) for x, _, z in edge["points"]])
        left = edge.get("driving_side", graph.get("driving_side")) == "left"
        if not len(index.query(line, predicate="dwithin", distance=edge["width"] + 2)):
            continue
        for forward in (True, False):
            offsets = lane_offsets(edge, forward, left)
            if offsets and edge["highway"] == "service" and edge["lanes"] == 1:
                offsets = [0.0]
            for offset in offsets:
                centre = line.offset_curve(-offset if forward else offset) if offset else line
                blocked.update(index.query(centre, predicate="dwithin", distance=1.05))
    return blocked
