"""Detalles de la ciudad que OSM dibuja y que el modelo todavía no tenía.

Todo sale de etiquetas de OpenStreetMap, con la misma regla en cualquier país:

* ``amenity=parking``: las líneas de cada puesto, donde se estacionan los autos;
* ``leisure=pitch``: la cancha con sus líneas según ``sport`` (fútbol, básquetbol, tenis), arcos, aros o red,
  y el color de la carpeta si no es pasto;
* ``leisure=playground``: columpio, resbalín y balancín;
* ``landuse=cemetery``: lápidas en filas;
* ``amenity=fountain``: una pileta con agua y un surtidor;
* ``historic=memorial``/``monument`` y ``tourism=artwork``: estatua sobre pedestal, obelisco o estela.

Cada cosa es geometría ya puesta en su lugar (no copias): son pocas y casi todas distintas.
"""

from __future__ import annotations

import json
import math
import zlib

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from . import layers, props
from .fetch import FetchError, Fetcher
from .geo import Projection
from .gltf import MeshBuilder
from .osm import OVERPASS_URLS, Feature, _complete, _relation_polygons
from .streetlife import lot_spots, parking_aisles

DETAILS_QUERY = """[out:json][timeout:40][bbox:{s},{w},{n},{e}];
(
  relation["leisure"="track"]["sport"~"athletics|running"]["type"="multipolygon"];
  node["traffic_calming"];
  node["railway"~"^(level_crossing|crossing|subway_entrance)$"];
  node["emergency"="fire_hydrant"];
  node["amenity"="fountain"];
  way["amenity"="fountain"];
  node["historic"~"^(memorial|monument)$"];
  node["tourism"="artwork"];
  node["man_made"~"^(video_wall|mast|tower|water_tower|chimney|flagpole|communications_tower)$"];
  way["man_made"~"^(water_tower|chimney|tower)$"];
  way["generator:source"="solar"];
  way["power"="generator"]["generator:method"="photovoltaic"];
);
out geom;"""

PAINT_WIDTH = 0.1
PAINT_LIFT = 0.12  # sobre el pavimento o el pasto
STONE = (0.52, 0.51, 0.49)
DARK_STONE = (0.42, 0.42, 0.41)
BRONZE = (0.36, 0.3, 0.2)
METAL = (0.5, 0.52, 0.55)
RED_METAL = (0.72, 0.18, 0.14)
YELLOW = (0.86, 0.68, 0.12)
BLUE = (0.18, 0.36, 0.7)
WOOD = (0.55, 0.4, 0.26)
WHITE = (0.93, 0.93, 0.9)
COURTS = {  # superficie -> color de la carpeta (sin la etiqueta, según el deporte)
    "clay": (0.72, 0.4, 0.26), "acrylic": (0.24, 0.42, 0.55), "hard": (0.24, 0.42, 0.55), "asphalt": (0.32, 0.33, 0.34),
    "concrete": (0.6, 0.6, 0.58), "tartan": (0.66, 0.26, 0.2), "artificial_turf": (0.24, 0.5, 0.25),
}  # fmt: skip
MAX_HEADSTONES = 3000


def _hash(value: int, salt: int) -> float:
    return (zlib.crc32(f"{value}:{salt}".encode()) & 0xFFFFFFFF) / 0xFFFFFFFF


def fetch_details(fetcher: Fetcher, south: float, west: float, north: float, east: float, proj: Projection) -> list[Feature]:
    """Detalles sueltos de OSM (lomos de toro, pasos a nivel, grifos, fuentes, monumentos, torres, paneles solares).

    Consulta aparte y opcional: si no sale, el mapa se hace igual, sin ellos."""
    query = DETAILS_QUERY.format(s=f"{south:.6f}", w=f"{west:.6f}", n=f"{north:.6f}", e=f"{east:.6f}")
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            # Offline snapshots from before the stadium selectors remain usable.
            query = "".join(line for line in query.splitlines(keepends=True)
                            if not line.startswith('  relation["leisure"="track"]')).replace("video_wall|mast", "mast")
            key = "overpass:" + query
            if fetcher._read_cache(key, _complete) is None:
                return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=45.0, check=_complete))
    except (FetchError, ValueError, AttributeError):
        return []
    out = []
    for el in data.get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") == "relation" and tags.get("leisure") == "track":
            for track in _relation_polygons(el, proj):
                out.append(Feature("running_track", track, tags, int(el["id"])))
            continue
        kind = detail_kind(tags)
        if kind is None:
            continue
        if el.get("type") == "node" and "lat" in el:
            x, y = proj.to_local(el["lat"], el["lon"])
            out.append(Feature(kind, Point(float(x), float(y)), tags, int(el.get("id", 0))))
        elif el.get("type") == "way" and el.get("geometry"):
            pts = [tuple(float(v) for v in proj.to_local(p["lat"], p["lon"])) for p in el["geometry"]]
            if len(pts) >= 4 and pts[0] == pts[-1]:
                poly = Polygon(pts)
                if poly.is_valid and poly.area > 0.5:
                    out.append(Feature(kind, poly, tags, int(el.get("id", 0))))
    return out


def detail_kind(tags: dict) -> str | None:
    if "traffic_calming" in tags and tags["traffic_calming"] not in ("no", "island", "choker", "chicane"):
        return "calming"
    if tags.get("railway") == "subway_entrance":
        return "subway_entrance"
    if tags.get("railway") in ("level_crossing", "crossing"):
        return "level_crossing"
    if tags.get("emergency") == "fire_hydrant":
        return "hydrant"
    if tags.get("amenity") == "fountain":
        return "fountain"
    if tags.get("historic") in ("memorial", "monument") or tags.get("tourism") == "artwork":
        return "monument"
    if tags.get("man_made") == "video_wall":
        return "video_wall"
    if tags.get("man_made") in ("mast", "tower", "water_tower", "chimney", "flagpole", "communications_tower"):
        return "tower"
    if tags.get("generator:source") == "solar" or tags.get("generator:method") == "photovoltaic":
        return "solar"
    return None


# ----------------------------------------------------------------------------------------- pintura


def _seg(a, b, width: float = PAINT_WIDTH):
    line = LineString([tuple(a), tuple(b)])
    return line.buffer(width / 2, cap_style="flat") if line.length > 1e-3 else Polygon()


def _ring(centre, radius: float, width: float = PAINT_WIDTH, start: float = 0.0, end: float = 2 * math.pi):
    t = np.linspace(start, end, max(8, int(abs(end - start) * radius * 4)))
    pts = np.column_stack([centre[0] + radius * np.cos(t), centre[1] + radius * np.sin(t)])
    return LineString(pts).buffer(width / 2, cap_style="flat")


def parking_lines(poly: Polygon, bay: float = 2.6, deep: float = 5.0, aisles=None) -> list:
    """Líneas de los puestos de una playa, en los mismos lugares donde ``lot_spots`` estaciona los autos."""
    out = []
    for x, y, yaw in lot_spots(poly, bay, deep, aisles=aisles):
        v = np.array([math.cos(yaw), math.sin(yaw)])
        u = np.array([-v[1], v[0]])
        c = np.array([x, y])
        for side in (-1.0, 1.0):
            a = c + u * side * bay / 2 - v * deep / 2
            out.append(_seg(a, a + v * deep))
        back = c - v * deep / 2
        out.append(_seg(back - u * bay / 2, back + u * bay / 2))
    return out


def _frame(poly: Polygon):
    """Centro, eje largo, eje corto y medidas del rectángulo que contiene a ``poly``."""
    box = poly.minimum_rotated_rectangle
    if box.geom_type != "Polygon":
        return None
    c = np.asarray(box.exterior.coords)[:4]
    e0, e1 = c[1] - c[0], c[3] - c[0]
    if np.linalg.norm(e0) < np.linalg.norm(e1):
        e0, e1 = e1, e0
    length, width = float(np.linalg.norm(e0)), float(np.linalg.norm(e1))
    if width < 1e-3:
        return None
    return c.mean(axis=0), e0 / length, e1 / width, length, width


def pitch_layout(poly: Polygon, tags: dict) -> tuple[list, list, tuple | None]:
    """Líneas pintadas, objetos ((tipo, x, y, giro, escala)) y color de la carpeta de una cancha."""
    frame = _frame(poly)
    if frame is None:
        return [], [], None
    c, u, v, length, width = frame
    sport = str(tags.get("sport", "")).split(";")[0]
    surface = tags.get("surface")
    margin = 1.0 if min(length, width) > 12 else 0.4
    hl, hw = length / 2 - margin, width / 2 - margin
    if hl < 3 or hw < 2:
        return [], [], None
    P = lambda a, b: c + u * a + v * b  # noqa: E731
    lines = [_seg(P(-hl, -hw), P(hl, -hw)), _seg(P(hl, -hw), P(hl, hw)), _seg(P(hl, hw), P(-hl, hw)), _seg(P(-hl, hw), P(-hl, -hw))]
    things = []
    yaw = math.atan2(u[1], u[0])
    colour = COURTS.get(surface) if surface else None
    if sport in ("tennis", "padel"):
        colour = colour or COURTS["hard"]
        single = hw * 0.75
        lines += [_seg(P(-hl, -single), P(hl, -single)), _seg(P(-hl, single), P(hl, single))]
        service = hl * 0.54
        lines += [_seg(P(-service, -single), P(-service, single)), _seg(P(service, -single), P(service, single)), _seg(P(-service, 0), P(service, 0))]
        things.append(("net", *P(0, 0), yaw + math.pi / 2, hw + 0.5))
    elif sport in ("basketball", "netball"):
        colour = colour or (0.3, 0.42, 0.36)
        lines += [_seg(P(0, -hw), P(0, hw)), _ring(P(0, 0), min(1.8, hw * 0.3))]
        key_l, key_w = min(5.8, hl * 0.4), min(2.45, hw * 0.35)
        for end in (-1.0, 1.0):
            x0 = end * hl
            lines += [_seg(P(x0, -key_w), P(x0 - end * key_l, -key_w)), _seg(P(x0, key_w), P(x0 - end * key_l, key_w)),
                      _seg(P(x0 - end * key_l, -key_w), P(x0 - end * key_l, key_w))]  # fmt: skip
            lines.append(_ring(P(x0 - end * key_l, 0), key_w * 0.75))
            things.append(("hoop", *P(x0 + end * 0.3, 0), yaw + (0.0 if end > 0 else math.pi), 1.0))
    elif sport in ("soccer", "football", "rugby", "american_football", "multi", "futsal", "") or not sport:
        lines += [_seg(P(0, -hw), P(0, hw)), _ring(P(0, 0), min(9.15, hw * 0.3))]
        box_l, box_w = min(16.5, hl * 0.3), min(20.15, hw * 0.6)
        small_l, small_w = min(5.5, hl * 0.1), min(9.15, hw * 0.3)
        goal = min(7.32, hw * 0.35)
        for end in (-1.0, 1.0):
            x0 = end * hl
            for bl, bw in ((box_l, box_w), (small_l, small_w)):
                lines += [_seg(P(x0, -bw), P(x0 - end * bl, -bw)), _seg(P(x0, bw), P(x0 - end * bl, bw)), _seg(P(x0 - end * bl, -bw), P(x0 - end * bl, bw))]
            things.append(("goal", *P(x0, 0), yaw + (0.0 if end > 0 else math.pi), goal / 7.32))
        if surface in ("asphalt", "concrete", "artificial_turf"):
            colour = COURTS.get(surface)
    else:
        lines.append(_seg(P(0, -hw), P(0, hw)))
    return lines, things, colour


# ----------------------------------------------------------------------------------------- objetos


def _box(mesh: MeshBuilder, centre, yaw: float, half_u: float, half_v: float, z0: float, z1: float, colour) -> None:
    """Caja girada ``yaw`` con centro en planta ``centre``."""
    lo, hi = [-half_u, -half_v, z0], [half_u, half_v, z1]
    part = MeshBuilder()
    props.box_mesh(part, lo, hi, colour)
    _place(mesh, part, centre, yaw)


def _place(mesh: MeshBuilder, part: MeshBuilder, centre, yaw: float, z: float = 0.0) -> None:
    if part.empty:
        return
    pos, nrm, uv, col, idx = part.arrays()
    c, s = math.cos(yaw), math.sin(yaw)
    rot = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    pos = pos @ rot.T + np.array([centre[0], centre[1], z])
    mesh.add(pos, nrm @ rot.T, idx, uv, col)


def goal(scale: float = 1.0) -> MeshBuilder:
    """Arco de fútbol: dos postes y travesaño blancos, con la red atrás (en el eje local +x mira a la cancha)."""
    m = MeshBuilder()
    w, h, r = 3.66 * scale, 2.44 * min(1.0, scale * 1.2), 0.06
    for side in (-1.0, 1.0):
        props.tube(m, [[0, side * w, 0], [0, side * w, h]], r, 6, WHITE)
        props.tube(m, [[0, side * w, h], [0.9, side * w, 0]], 0.02, 4, (0.85, 0.85, 0.85))
    props.tube(m, [[0, -w, h], [0, w, h]], r, 6, WHITE)
    props.tube(m, [[0.9, -w, 0], [0.9, w, 0]], 0.02, 4, (0.85, 0.85, 0.85))
    return m


def hoop() -> MeshBuilder:
    """Aro de básquetbol: poste, brazo, tablero y aro a 3,05 m (el tablero mira hacia -x, a la cancha)."""
    m = MeshBuilder()
    props.tube(m, [[0.9, 0, 0], [0.9, 0, 3.4]], 0.07, 6, METAL)
    props.tube(m, [[0.9, 0, 3.3], [0.0, 0, 3.3]], 0.05, 6, METAL)
    props.box_mesh(m, [-0.05, -0.9, 2.95], [0.0, 0.9, 4.0], WHITE)
    t = np.linspace(0, 2 * math.pi, 13)
    ring = np.column_stack([-0.28 + 0.23 * np.cos(t), 0.23 * np.sin(t), np.full(len(t), 3.05)])
    props.tube(m, ring, 0.012, 4, RED_METAL)
    return m


def net(half: float) -> MeshBuilder:
    """Red de tenis entre dos postes, a lo largo del eje local y."""
    m = MeshBuilder()
    for side in (-1.0, 1.0):
        props.tube(m, [[0, side * half, 0], [0, side * half, 1.07]], 0.04, 6, METAL)
    props.box_mesh(m, [-0.01, -half, 0.05], [0.01, half, 0.95], (0.15, 0.15, 0.15))
    props.box_mesh(m, [-0.02, -half, 0.92], [0.02, half, 0.99], WHITE)
    return m


def swing() -> MeshBuilder:
    m = MeshBuilder()
    for side in (-1.0, 1.0):
        for lean in (-1.0, 1.0):
            props.tube(m, [[lean * 0.9, side * 1.6, 0], [0, side * 1.6, 2.3]], 0.05, 6, RED_METAL)
    props.tube(m, [[0, -1.6, 2.3], [0, 1.6, 2.3]], 0.05, 6, RED_METAL)
    for y in (-0.6, 0.6):
        for k in (-0.2, 0.2):
            props.tube(m, [[0, y + k, 2.3], [0, y + k, 0.45]], 0.01, 3, METAL)
        props.box_mesh(m, [-0.12, y - 0.24, 0.42], [0.12, y + 0.24, 0.46], (0.12, 0.12, 0.12))
    return m


def slide() -> MeshBuilder:
    m = MeshBuilder()
    props.box_mesh(m, [-0.5, -0.4, 1.4], [0.5, 0.4, 1.5], WOOD)
    for x in (-0.45, 0.45):
        for y in (-0.35, 0.35):
            props.tube(m, [[x, y, 0], [x, y, 1.5]], 0.04, 5, BLUE)
    for k in range(5):
        z = 0.3 * (k + 1)
        props.tube(m, [[-0.5, -0.3, z], [-0.5, 0.3, z]], 0.02, 4, METAL)
    ramp = [[0.5, -0.3, 1.45], [0.5, 0.3, 1.45], [3.0, 0.3, 0.3], [3.0, -0.3, 0.3]]
    m.add(ramp, np.array([0.42, 0.0, 0.9]), [0, 1, 2, 0, 2, 3, 0, 2, 1, 0, 3, 2], None, YELLOW)
    return m


def seesaw() -> MeshBuilder:
    m = MeshBuilder()
    props.box_mesh(m, [-0.15, -0.15, 0], [0.15, 0.15, 0.5], RED_METAL)
    props.box_mesh(m, [-1.8, -0.12, 0.48], [1.8, 0.12, 0.54], YELLOW)
    for x in (-1.5, 1.5):
        props.tube(m, [[x, -0.2, 0.54], [x, 0.2, 0.54]], 0.025, 4, METAL)
    return m


def headstone(seed: int) -> MeshBuilder:
    m = MeshBuilder()
    pick = _hash(seed, 3)
    tone = np.array(STONE if pick < 0.6 else DARK_STONE) * (0.9 + 0.2 * _hash(seed, 5))
    h = 0.6 + 0.5 * _hash(seed, 7)
    if pick < 0.75:
        props.box_mesh(m, [-0.08, -0.32, 0], [0.08, 0.32, h], tone)
    else:  # una cruz
        props.box_mesh(m, [-0.06, -0.06, 0], [0.06, 0.06, h + 0.3], tone)
        props.box_mesh(m, [-0.06, -0.28, h - 0.05], [0.06, 0.28, h + 0.07], tone)
    props.box_mesh(m, [-0.9, -0.38, 0], [0.12, 0.38, 0.08], tone * 0.95)  # la losa delante
    return m


def figure(height: float = 2.2, seed: int = 0, mesh: MeshBuilder | None = None, at=(0.0, 0.0, 0.0), colour=BRONZE,
           seated: bool = False) -> MeshBuilder:
    """Una figura humana de bronce: piernas, torso, brazos (uno a veces alzado), cuello y cabeza.

    ``seated``: a caballo, con las piernas abiertas a los lados."""
    m = mesh if mesh is not None else MeshBuilder()
    rng = np.random.default_rng(int(height * 100) + seed % 997)
    k = height / 1.8
    x, y, z = at
    hip = z + (0.0 if seated else 0.85 * k)
    if seated:
        for side in (-1, 1):
            props.tube(m, [[x, y + side * 0.12 * k, hip + 0.05 * k], [x + 0.12 * k, y + side * 0.32 * k, hip - 0.2 * k],
                           [x + 0.05 * k, y + side * 0.3 * k, hip - 0.6 * k]], [0.08 * k, 0.07 * k, 0.05 * k], 6, colour)
    else:
        step = 0.06 * k * (1 if _hash(seed, 17) < 0.5 else -1)
        for side in (-1, 1):
            props.tube(m, [[x + side * step, y + side * 0.1 * k, z], [x, y + side * 0.1 * k, hip]], [0.075 * k, 0.09 * k], 6, colour)
    props.tube(m, [[x, y, hip], [x, y, hip + 0.3 * k], [x, y, hip + 0.6 * k]], [0.17 * k, 0.15 * k, 0.19 * k], 8, colour)
    shoulder = hip + 0.58 * k
    props.tube(m, [[x, y - 0.22 * k, shoulder], [x, y + 0.22 * k, shoulder]], 0.075 * k, 6, colour)
    raised = _hash(seed, 19) < 0.4
    for side in (-1, 1):
        if raised and side > 0:
            path = [[x, y + 0.22 * k, shoulder], [x + 0.1 * k, y + 0.32 * k, shoulder + 0.3 * k], [x + 0.18 * k, y + 0.36 * k, shoulder + 0.6 * k]]
        else:
            path = [[x, y + side * 0.22 * k, shoulder], [x + 0.04 * k, y + side * 0.26 * k, shoulder - 0.28 * k],
                    [x + 0.14 * k, y + side * 0.24 * k, shoulder - 0.5 * k]]
        props.tube(m, path, [0.055 * k, 0.045 * k, 0.04 * k], 5, colour)
    props.tube(m, [[x, y, shoulder], [x, y, shoulder + 0.1 * k]], 0.06 * k, 6, colour)
    props.blob(m, [x, y, shoulder + 0.2 * k], [0.1 * k, 0.09 * k, 0.12 * k], rng, colour, lump=0.04)
    return m


def horse(mesh: MeshBuilder, at=(0.0, 0.0, 0.0), k: float = 1.0, seed: int = 0, colour=BRONZE) -> float:
    """Un caballo mirando a +x: cuerpo, cuatro patas (una delantera alzada a veces), cuello, cabeza y cola.
    Devuelve la altura del lomo, donde va el jinete."""
    x, y, z = at
    rng = np.random.default_rng(seed % 10_007)
    back = z + 1.45 * k
    props.blob(mesh, [x, y, back - 0.25 * k], [0.95 * k, 0.32 * k, 0.36 * k], rng, colour, lump=0.04)
    rearing = _hash(seed, 23) < 0.35
    for fx in (-0.7, 0.65):
        for side in (-1, 1):
            foot = [x + fx * k, y + side * 0.18 * k, z]
            if rearing and fx > 0 and side > 0:
                foot = [x + (fx + 0.35) * k, y + side * 0.18 * k, z + 0.75 * k]
            props.tube(mesh, [[x + fx * k, y + side * 0.18 * k, back - 0.45 * k], [foot[0] - 0.05 * k, foot[1], (foot[2] + back - 0.45 * k) / 2],
                              foot], [0.09 * k, 0.06 * k, 0.05 * k], 5, colour)
    props.tube(mesh, [[x + 0.75 * k, y, back - 0.2 * k], [x + 1.05 * k, y, back + 0.35 * k]], [0.2 * k, 0.13 * k], 6, colour)
    props.tube(mesh, [[x + 1.0 * k, y, back + 0.42 * k], [x + 1.45 * k, y, back + 0.15 * k]], [0.12 * k, 0.07 * k], 6, colour, cap=True)
    props.tube(mesh, [[x - 0.95 * k, y, back - 0.15 * k], [x - 1.15 * k, y, back - 0.75 * k]], [0.07 * k, 0.03 * k], 5, colour)
    return back


EQUESTRIAN_WORDS = ("equestrian", "ecuestre", "équestre", "equestre", "reiterstandbild", "ruiterstandbeeld", "konny")


def is_equestrian(tags: dict) -> bool:
    if tags.get("statue") == "equestrian" or tags.get("artwork_type") == "equestrian_statue" or tags.get("memorial:type") == "equestrian":
        return True
    text = " ".join(str(tags.get(k, "")) for k in ("name", "description", "artwork_subject", "subject", "statue")).lower()
    return any(w in text for w in EQUESTRIAN_WORDS)


def _stepped_base(m: MeshBuilder, half: float, steps: int, rise: float = 0.18, tread: float = 0.35) -> float:
    """Gradas de piedra bajo el pedestal: devuelve la altura de la última."""
    z = 0.0
    for i in range(steps):
        h = half + (steps - 1 - i) * tread
        props.box_mesh(m, [-h, -h, z], [h, h, z + rise], STONE if i % 2 == 0 else DARK_STONE)
        z += rise
    return z


def _chains(m: MeshBuilder, radius: float, posts: int, seed: int) -> None:
    """Postes de fierro con cadenas colgando entre ellos, alrededor del monumento."""
    pts = [(radius * math.cos(2 * math.pi * (i + 0.5) / posts), radius * math.sin(2 * math.pi * (i + 0.5) / posts)) for i in range(posts)]
    dark = (0.12, 0.12, 0.13)
    for i, (x, y) in enumerate(pts):
        props.tube(m, [[x, y, 0], [x, y, 0.75]], [0.07, 0.06], 6, dark, cap=True)
        nx, ny = pts[(i + 1) % posts]
        mid = [(x + nx) / 2, (y + ny) / 2, 0.45]
        props.tube(m, [[x, y, 0.68], mid, [nx, ny, 0.68]], 0.018, 4, dark)


PEDESTAL_MAX_AREA = 400.0  # una planta más grande que esto con una estatua adentro es un museo o un patio techado
BIG_STATUE = 5.0  # desde este alto una estatua se ve desde lejos y suele ir sobre su propio edificio-pedestal
STATUE_KINDS = ("statue", "colossal_statue")
LIGHT_MATERIALS = ("marble", "mármol", "marmol", "stone", "piedra", "granite", "granito", "concrete", "hormigón", "hormigon", "cement",
                   "iron", "hierro", "steel", "acero", "fiberglass", "fibreglass", "plaster", "yeso", "limestone", "soapstone", "white")  # fmt: skip
RELIGIOUS_WORDS = ("virgen", "virgin", "maria", "maría", "mary", "madonna", "notre-dame", "nossa senhora", "nuestra señora", "cristo", "christ",
                   "jesus", "jesús", "redentor", "redeemer", "sagrado corazón", "sacred heart", "saint", "san ", "santa ", "são ", "buddha", "buda",
                   "guanyin", "kannon", "inmaculada", "immaculate")  # fmt: skip


def statue_height(tags: dict) -> float:
    try:
        return float(str(tags.get("height", "")).replace(",", ".").split()[0])
    except (ValueError, IndexError):
        return 0.0


def big_statue(tags: dict) -> bool:
    """¿Estatua grande (``height`` de 5 m o más)? Esas van sobre su edificio-pedestal cuando su punto cae dentro de uno."""
    kind = tags.get("memorial") or tags.get("artwork_type") or ""
    return kind in STATUE_KINDS and statue_height(tags) >= BIG_STATUE and not is_equestrian(tags)


def statue_colour(tags: dict):
    """Color de una estatua: ``colour`` si viene; si es de piedra, hormigón o fierro pintado, clara; si no, bronce."""
    tagged = layers.parse_colour(tags.get("colour") or tags.get("color"))
    if tagged is not None:
        return tuple(float(v) for v in tagged)
    material = str(tags.get("material", "")).lower()
    if any(w in material for w in LIGHT_MATERIALS):
        return (0.82, 0.81, 0.78)
    return BRONZE


def robed_figure(height: float, seed: int, mesh: MeshBuilder, at=(0.0, 0.0, 0.0), colour=BRONZE, religious: bool = False) -> None:
    """Figura de túnica larga, como la de casi todas las estatuas colosales: manto que se ensancha hasta el pie, brazos
    (abiertos en cruz en las religiosas o uno alzado) y cabeza; mira a +x. Las religiosas llevan aureola."""
    x, y, z = at
    k = height / 1.8
    sides = 14 if height >= 8 else 10
    # El manto: de los pies a los hombros, más ancho abajo.
    props.tube(mesh, [[x, y, z], [x, y, z + 0.35 * k], [x, y, z + 0.9 * k], [x, y, z + 1.38 * k], [x, y, z + 1.5 * k]],
               [0.3 * k, 0.27 * k, 0.2 * k, 0.19 * k, 0.12 * k], sides, colour, cap=True)  # fmt: skip
    shoulder = z + 1.4 * k
    props.tube(mesh, [[x, y - 0.2 * k, shoulder], [x, y + 0.2 * k, shoulder]], 0.075 * k, 8, colour)
    open_arms = religious or _hash(seed, 41) < 0.5
    for side in (-1, 1):
        if open_arms:  # brazos abiertos, un poco hacia abajo y adelante
            path = [[x, y + side * 0.2 * k, shoulder], [x + 0.1 * k, y + side * 0.42 * k, shoulder - 0.12 * k],
                    [x + 0.18 * k, y + side * 0.6 * k, shoulder - 0.22 * k]]
        elif side > 0:  # un brazo alzado (antorcha, espada, bandera)
            path = [[x, y + 0.2 * k, shoulder], [x + 0.04 * k, y + 0.27 * k, shoulder + 0.3 * k], [x + 0.06 * k, y + 0.3 * k, shoulder + 0.62 * k]]
        else:
            path = [[x, y - 0.2 * k, shoulder], [x + 0.08 * k, y - 0.25 * k, shoulder - 0.3 * k], [x + 0.18 * k, y - 0.2 * k, shoulder - 0.5 * k]]
        props.tube(mesh, path, [0.07 * k, 0.06 * k, 0.05 * k], 6, colour, cap=True)
    props.tube(mesh, [[x, y, shoulder], [x, y, shoulder + 0.1 * k]], 0.055 * k, 6, colour)
    rng = np.random.default_rng(seed % 10_007)
    props.blob(mesh, [x, y, shoulder + 0.2 * k], [0.095 * k, 0.09 * k, 0.12 * k], rng, colour, lump=0.03)
    if religious:  # aureola de estrellas o corona: un anillo detrás de la cabeza
        ring = [[x - 0.06 * k, y + 0.16 * k * math.cos(a), shoulder + 0.22 * k + 0.16 * k * math.sin(a)] for a in np.linspace(0, 2 * math.pi, 13)]
        props.tube(mesh, ring, 0.018 * k, 5, colour)


def statue_on_roof(tags: dict, seed: int) -> dict:
    """Estatua grande sobre su edificio-pedestal: solo un zócalo bajo y la figura del alto de ``height``."""
    stone, bronze, lights = MeshBuilder(), MeshBuilder(), MeshBuilder()
    height = statue_height(tags)
    colour = statue_colour(tags)
    target = bronze if colour == BRONZE else stone
    plinth = max(0.4, height * 0.06)
    half = max(0.8, height * 0.16)
    props.box_mesh(stone, [-half, -half, 0.0], [half, half, plinth], STONE)
    text = " ".join(str(tags.get(k, "")) for k in ("name", "subject", "artwork_subject", "inscription", "loc_name")).lower()
    robed_figure(height - plinth, seed, target, (0.0, 0.0, plinth), colour, religious=any(w in text for w in RELIGIOUS_WORDS))
    for i in range(4):  # focos al pie, apuntando a la figura
        a = math.pi / 4 + i * math.pi / 2
        props.box_mesh(lights, [half * 0.8 * math.cos(a) - 0.15, half * 0.8 * math.sin(a) - 0.15, plinth],
                       [half * 0.8 * math.cos(a) + 0.15, half * 0.8 * math.sin(a) + 0.15, plinth + 0.1], (1.0, 0.85, 0.6))  # fmt: skip
    return {"stone": stone, "bronze": bronze, "lights": lights, "reach": half}


def monument_parts(tags: dict, seed: int) -> dict:
    """Las piezas de un monumento puntual: ``stone`` (pedestal, obelisco, gradas), ``bronze`` (figuras, placa, cadenas),
    ``lights`` (focos en el suelo que lo iluminan de noche) y ``reach`` (el radio que ocupa)."""
    stone, bronze, lights = MeshBuilder(), MeshBuilder(), MeshBuilder()
    kind = tags.get("memorial") or tags.get("artwork_type") or ""
    try:
        height = float(str(tags.get("height", "")).split()[0])
    except (ValueError, IndexError):
        height = 0.0
    named = bool(tags.get("name") or tags.get("inscription"))
    reach = 1.2
    front = 0.0  # la placa mira a +x
    equestrian = is_equestrian(tags) and kind not in ("obelisk", "column", "stone", "plaque")
    if equestrian:
        z = _stepped_base(stone, 2.0, 2)
        props.box_mesh(stone, [-1.6, -0.75, z], [1.6, 0.75, z + 2.6], STONE)
        props.box_mesh(stone, [-1.75, -0.9, z + 2.6], [1.75, 0.9, z + 2.85], DARK_STONE)
        k = max(1.0, (height - z - 2.85) / 3.2) if height else 1.15
        back = horse(bronze, (0.0, 0.0, z + 2.85), k, seed)
        figure(1.8 * k, seed, bronze, (-0.05 * k, 0.0, back), seated=True)
        top, half, reach = z + 2.85, 1.6, 3.6
        _chains(bronze, 3.1, 8, seed)
    elif tags.get("historic") == "monument" or kind in ("obelisk", "column"):
        h = height or 9.0
        z = _stepped_base(stone, 1.4, 3 if h >= 12 else 2)
        props.box_mesh(stone, [-1.1, -1.1, z], [1.1, 1.1, z + 0.4], DARK_STONE)
        props.box_mesh(stone, [-0.9, -0.9, z + 0.4], [0.9, 0.9, z + 2.0], STONE)
        props.box_mesh(stone, [-1.0, -1.0, z + 2.0], [1.0, 1.0, z + 2.2], DARK_STONE)
        base = z + 2.2
        if kind == "column":
            props.tube(stone, [[0, 0, base], [0, 0, h - 0.6]], [0.55, 0.45], 12, STONE, cap=False)
            props.box_mesh(stone, [-0.7, -0.7, h - 0.6], [0.7, 0.7, h - 0.3], DARK_STONE)  # el capitel
            figure(2.4, seed, bronze, (0.0, 0.0, h - 0.3))
        else:
            sq = np.array([[-0.6, -0.6], [0.6, -0.6], [0.6, 0.6], [-0.6, 0.6]])
            ring0 = np.column_stack([sq, np.full(4, base)])
            ring1 = np.column_stack([sq * 0.55, np.full(4, h - 1.0)])
            for i in range(4):
                j = (i + 1) % 4
                quad = [ring0[i], ring0[j], ring1[j], ring1[i]]
                n = np.cross(quad[1] - quad[0], quad[3] - quad[0])
                stone.add(quad, n / np.linalg.norm(n), [0, 1, 2, 0, 2, 3], None, STONE)
                tip = [ring1[i], ring1[j], [0.0, 0.0, h]]
                n = np.cross(np.subtract(tip[1], tip[0]), np.subtract(tip[2], tip[0]))
                stone.add(tip, n / np.linalg.norm(n), [0, 1, 2], None, STONE)
        top, half, reach = z + 2.0, 0.9, 2.8
        if h >= 8:
            _chains(bronze, 2.6, 8, seed)
    elif kind in ("statue", "bust", "sculpture") or tags.get("tourism") == "artwork":
        sculpture = kind == "sculpture" or (tags.get("tourism") == "artwork" and kind not in ("statue", "bust"))
        z = 0.0 if sculpture else _stepped_base(stone, 0.95, 1)
        base = z + (0.4 if sculpture else 1.6)
        props.box_mesh(stone, [-0.8, -0.8, z], [0.8, 0.8, z + 0.3], STONE)
        props.box_mesh(stone, [-0.6, -0.6, z + 0.3], [0.6, 0.6, base], STONE)
        if sculpture:
            rng = np.random.default_rng(seed % 10_000)
            props.blob(stone, [0, 0, base + 1.0], [0.6, 0.5, 1.0], rng, (0.5, 0.5, 0.52), lump=0.35)
        elif kind == "bust":
            props.box_mesh(stone, [-0.3, -0.3, base], [0.3, 0.3, base + 0.5], STONE)
            figure(1.6, seed, bronze, (0.0, 0.0, base + 0.5 - 0.85 * 1.6 / 1.8 - 0.58 * 1.6 / 1.8 + 0.05))
        elif height >= BIG_STATUE and kind in STATUE_KINDS:
            colour = statue_colour(tags)
            text = " ".join(str(tags.get(k, "")) for k in ("name", "subject", "artwork_subject", "inscription")).lower()
            robed_figure(height, seed, bronze if colour == BRONZE else stone, (0.0, 0.0, base), colour, religious=any(w in text for w in RELIGIOUS_WORDS))
        else:
            figure(height or 2.2, seed, bronze, (0.0, 0.0, base))
        top, half, reach = base, 0.6, 1.4
    elif kind == "plaque":
        return {"stone": stone, "bronze": bronze, "lights": lights, "reach": 0.0}  # una placa va en un muro: no se dibuja suelta
    else:  # memorial, estela, piedra
        props.box_mesh(stone, [-0.7, -0.4, 0], [0.7, 0.4, 0.2], STONE)
        props.box_mesh(stone, [-0.5, -0.12, 0.2], [0.5, 0.12, 1.4], DARK_STONE)
        if named:
            props.box_mesh(bronze, [-0.3, 0.12, 0.55], [0.3, 0.135, 1.0], BRONZE)
        return {"stone": stone, "bronze": bronze, "lights": lights, "reach": 1.0}
    if named or tags.get("historic"):  # la placa de bronce al frente del pedestal
        lo = top * 0.35
        props.box_mesh(bronze, [half, -min(0.45, half * 0.6), lo], [half + 0.03, min(0.45, half * 0.6), lo + 0.5], BRONZE)
    for i in range(4):  # focos empotrados en el suelo, uno por esquina, apuntando arriba
        a = math.pi / 4 + i * math.pi / 2
        x, y = (half + 0.7) * math.cos(a) * 1.2, (half + 0.7) * math.sin(a) * 1.2
        props.box_mesh(lights, [x - 0.12, y - 0.12, 0.0], [x + 0.12, y + 0.12, 0.08], (1.0, 0.85, 0.6))
    return {"stone": stone, "bronze": bronze, "lights": lights, "reach": reach}


def monument(tags: dict, seed: int) -> MeshBuilder:
    """Estatua sobre pedestal, obelisco o estela, según las etiquetas (todas las piezas en una malla)."""
    parts = monument_parts(tags, seed)
    m = MeshBuilder()
    for key in ("stone", "bronze"):
        if not parts[key].empty:
            pos, nrm, uv, col, idx = parts[key].arrays()
            m.add(pos, nrm, idx, uv, col)
    return m


def fountain_basin(mesh: MeshBuilder, water: MeshBuilder, poly: Polygon, z: float, seed: int) -> None:
    """Pileta: borde de piedra de 0,5 m, agua a 0,35 m y un surtidor al centro."""
    ring = shapely.geometry.polygon.orient(poly, 1.0)
    inner = ring.buffer(-0.35, join_style="mitre")
    if inner.is_empty:
        return
    rim = ring.difference(inner)
    verts, tri = layers.triangulate(rim) if not rim.is_empty else (np.zeros((0, 2)), [])
    if len(tri):
        mesh.add(np.column_stack([verts, np.full(len(verts), z + 0.5)]), layers.UP, tri, verts / 2.0, STONE)
    for line in [ring.exterior, *[getattr(inner, "exterior", None)]]:
        if line is None:
            continue
        xy = np.asarray(line.coords)
        outward = line is ring.exterior
        for a, b in zip(xy[:-1], xy[1:]):
            d = b - a
            n = np.array([d[1], -d[0], 0.0]) / max(1e-9, np.linalg.norm(d))
            if not outward:
                n = -n
            top, bottom = z + 0.5, (z - 0.1 if outward else z + 0.25)
            quad = [[*a, bottom], [*b, bottom], [*b, top], [*a, top]]
            idx = [0, 1, 2, 0, 2, 3] if outward else [0, 2, 1, 0, 3, 2]
            mesh.add(quad, n, idx, None, STONE)
    for piece in getattr(inner, "geoms", [inner]):
        verts, tri = layers.triangulate(piece)
        if len(tri):
            water.add(np.column_stack([verts, np.full(len(verts), z + 0.35)]), layers.UP, tri, verts / 6.0, None)
    c = poly.representative_point() if not poly.centroid.within(inner) else poly.centroid
    r = math.sqrt(poly.area / math.pi)
    tall = min(2.5, 0.6 + 0.3 * r)
    props.tube(mesh, [[c.x, c.y, z + 0.3], [c.x, c.y, z + tall]], [min(0.5, 0.15 * r), 0.12], 8, STONE, cap=True)
    props.tube(water, [[c.x, c.y, z + tall], [c.x, c.y, z + tall + 0.6]], [0.08, 0.02], 6, None, cap=True)


def headstone_spots(poly: Polygon, blocked, limit: int) -> list[tuple[float, float, float]]:
    """Filas de tumbas dentro de un cementerio: cada 1,6 m a lo largo y 2,6 m entre filas, con pasillos."""
    frame = _frame(poly)
    if frame is None or limit <= 0:
        return []
    c, u, v, length, width = frame
    inner = poly.buffer(-2.0)
    if inner.is_empty:
        return []
    shapely.prepare(inner)
    yaw = math.atan2(u[1], u[0])
    out = []
    for b in np.arange(-width / 2 + 1.5, width / 2 - 1.0, 2.6):
        if int(round((b + width / 2) / 2.6)) % 6 == 5:
            continue  # un pasillo cada cinco filas
        for a in np.arange(-length / 2 + 1.0, length / 2 - 0.8, 1.6):
            if int(round((a + length / 2) / 1.6)) % 12 == 11:
                continue
            p = c + u * a + v * b
            if not inner.contains(Point(*p)) or (blocked is not None and blocked.contains(Point(*p))):
                continue
            out.append((float(p[0]), float(p[1]), yaw))
            if len(out) >= limit:
                return out
    return out


def playground_spots(poly: Polygon, blocked) -> list[tuple[str, float, float, float]]:
    """Juegos dentro de una plaza de juegos: uno por cada 70 m², hasta cuatro, separados entre sí."""
    frame = _frame(poly)
    if frame is None:
        return []
    c, u, v, length, width = frame
    count = int(min(4, poly.area // 70))
    if count == 0:
        return []
    yaw = math.atan2(u[1], u[0])
    inner = poly.buffer(-2.0)
    kinds = ["swing", "slide", "seesaw", "swing"]
    out, taken = [], []
    steps = max(2, int(length // 4))
    for k in range(steps):
        if len(out) >= count:
            break
        a = -length / 2 + (k + 0.5) * length / steps
        p = c + u * a
        here = Point(*p)
        if inner.is_empty or not inner.contains(here.buffer(1.6)) or (blocked is not None and blocked.intersects(here.buffer(2.0))):
            continue
        if any(np.hypot(*(p - q)) < 4.0 for q in taken):
            continue
        out.append((kinds[len(out)], float(p[0]), float(p[1]), yaw))
        taken.append(p)
    return out


def build(features: list[Feature], details: list[Feature], hf, area, blocked=None, cell: float = 4.0, carriage=None, ground=None,
          pedestal_top=None, stone=None) -> dict:  # fmt: skip
    """Mallas de los detalles: ``objects`` (con color por vértice), ``paint`` (líneas blancas), ``courts`` (carpetas de
    color), ``water`` y ``keep_out`` (lo que ocupan, para no plantar ni poner muebles ahí). ``counts`` cuenta cada cosa.

    ``ground(xs, ys)`` da la altura del suelo pisable (con veredas); sin ella, la del terreno. ``pedestal_top(x, y)`` da
    la altura del techo del edificio-pedestal de una estatua grande (o None): ahí va la figura, no en el suelo."""
    ground = ground or hf.sample
    objects, paint_mesh, courts, water = MeshBuilder(), MeshBuilder(), MeshBuilder(), MeshBuilder()
    # Si el destino no distingue materiales se conserva el lote único.
    if stone is None:
        stone = objects
    bronze, uplights = MeshBuilder(), MeshBuilder()
    paint, taken = [], []
    counts = {"parking_lines": 0, "pitches": 0, "playgrounds": 0, "headstones": 0, "fountains": 0, "monuments": 0, "equestrian": 0}
    roads = [f for f in features if f.kind == "road" and f.geom.geom_type == "LineString"]
    road_tree = shapely.STRtree([f.geom for f in roads]) if roads else None
    bounds = area.bounds

    def z_at(x: float, y: float, r: float = 0.6) -> float:
        xs = np.array([x - r, x + r, x - r, x + r, x])
        ys = np.array([y - r, y - r, y + r, y + r, y])
        return float(np.min(ground(xs, ys)))

    def put(part: MeshBuilder, x: float, y: float, yaw: float, r: float = 0.6) -> None:
        _place(objects, part, (x, y), yaw, z_at(x, y, r) - 0.02)

    aisle_lines = parking_aisles(features)
    for f in features:
        if f.geom.geom_type != "Polygon" or not f.geom.intersects(area):
            continue
        tags = f.tags
        if tags.get("amenity") == "parking" and "building" not in tags and tags.get("parking") not in ("underground", "multi-storey"):
            pieces = parking_lines(f.geom, aisles=aisle_lines)
            if pieces:
                paint += pieces
                counts["parking_lines"] += 1
        elif tags.get("leisure") == "pitch":
            lines, things, colour = pitch_layout(f.geom, tags)
            if not lines:
                continue
            counts["pitches"] += 1
            paint += lines
            if colour is not None:
                layers.drape(courts, f.geom.intersection(area), hf, bounds, cell, PAINT_LIFT - 0.03, 4.0, list(colour))
            for kind, x, y, yaw, scale in things:
                part = goal(scale) if kind == "goal" else hoop() if kind == "hoop" else net(scale)
                put(part, x, y, yaw, 0.3)
                taken.append(Point(x, y).buffer(1.5))
        elif tags.get("leisure") == "playground":
            spots = playground_spots(f.geom, blocked)
            for kind, x, y, yaw in spots:
                put({"swing": swing, "slide": slide, "seesaw": seesaw}[kind](), x, y, yaw, 1.0)
                taken.append(Point(x, y).buffer(2.5))
            counts["playgrounds"] += int(bool(spots))
        elif tags.get("landuse") == "cemetery":
            left = MAX_HEADSTONES - counts["headstones"]
            spots = headstone_spots(f.geom.intersection(area) if not area.contains(f.geom) else f.geom, blocked, left)
            kinds = [headstone(k) for k in range(6)]
            for x, y, yaw in spots:
                part = kinds[int(_hash(int(x * 10) * 7919 + int(y * 10), 11) * 6)]
                _place(stone, part, (x, y), yaw, z_at(x, y, .4) - .02)
            counts["headstones"] += len(spots)
            if spots:
                taken.append(unary_union([Point(x, y).buffer(0.9) for x, y, _ in spots]))
    for f in details:
        if not area.intersects(f.geom):
            continue
        if blocked is not None and blocked.contains(f.geom.centroid):
            roof = pedestal_top(f.geom.x, f.geom.y) if pedestal_top is not None and f.kind == "monument" and big_statue(f.tags) else None
            if roof is None:
                continue  # dentro de un edificio: es una fuente o una estatua de interior
            parts = statue_on_roof(f.tags, f.osm_id)
            # Mira hacia donde el terreno baja más: una estatua en un cerro mira al valle, a la ciudad.
            angles = np.linspace(0, 2 * math.pi, 16, endpoint=False)
            reach = 80.0
            low = [z_at(f.geom.x + reach * math.cos(a), f.geom.y + reach * math.sin(a), 0.0) for a in angles]
            yaw = float(angles[int(np.argmin(low))])
            for key, target in (("stone", stone), ("bronze", bronze), ("lights", uplights)):
                if not parts[key].empty:
                    _place(target, parts[key], (f.geom.x, f.geom.y), yaw, roof)
            counts["monuments"] += 1
            counts["statues_on_pedestals"] = counts.get("statues_on_pedestals", 0) + 1
            continue
        if f.kind == "fountain":
            basin = f.geom if f.geom.geom_type == "Polygon" else f.geom.buffer(2.0, quad_segs=6)
            if carriage is not None and carriage.intersects(basin):
                continue
            z = min(z_at(p[0], p[1], 0.0) for p in np.asarray(basin.exterior.coords)) - 0.02
            fountain_basin(stone, water, basin, z, f.osm_id)
            taken.append(basin.buffer(0.3))
            counts["fountains"] += 1
        elif f.kind == "monument" and f.geom.geom_type == "Point":
            if carriage is not None and carriage.contains(f.geom):
                continue
            parts = monument_parts(f.tags, f.osm_id)
            if parts["stone"].empty and parts["bronze"].empty:
                continue
            yaw = _hash(f.osm_id, 13) * 2 * math.pi
            road = _nearest_road(f.geom, roads, road_tree, 40.0) if roads else None
            if road is not None:  # la placa y la figura miran a la calle más cercana
                near = road[0].geom.interpolate(road[0].geom.project(f.geom))
                yaw = math.atan2(near.y - f.geom.y, near.x - f.geom.x)
            z = z_at(f.geom.x, f.geom.y, max(0.6, parts["reach"] * 0.6)) - 0.02
            for key, target in (("stone", stone), ("bronze", bronze), ("lights", uplights)):
                if not parts[key].empty:
                    _place(target, parts[key], (f.geom.x, f.geom.y), yaw, z)
            taken.append(f.geom.buffer(parts["reach"] + 0.4))
            counts["monuments"] += 1
            if is_equestrian(f.tags):
                counts["equestrian"] += 1
    if paint:
        layers.drape(paint_mesh, unary_union(paint).intersection(area), hf, bounds, cell, PAINT_LIFT, 1.0, [0.95, 0.95, 0.92])
    keep_out = unary_union(taken) if taken else None
    return {"objects": objects, "paint": paint_mesh, "courts": courts, "water": water, "keep_out": keep_out, "counts": counts,
            "bronze": bronze, "uplights": uplights}


# ------------------------------------------------------------------------- calle y tránsito (grupo B)

BUMP_LENGTH = 3.6  # a lo largo de la calle
BUMP_HEIGHT = 0.08
CALMING_KINDS = {"bump", "hump", "table", "cushion", "yes", "dip", "rumble_strip", "speed_bump", "speed_hump", "speed_table"}
HYDRANT_RED = (0.75, 0.12, 0.1)
SUBWAY_BLUE = (0.1, 0.2, 0.5)
NAME_REACH = 1.2  # distancia del poste al borde de la calzada


def _nearest_road(point: Point, roads: list, tree, reach: float = 6.0):
    """(vía, dirección unitaria en ese punto) de la calle más cercana a ``point``, o None."""
    if tree is None:
        return None
    hits = tree.query(point.buffer(reach))
    if not len(hits):
        return None
    best = min(hits, key=lambda i: roads[i].geom.distance(point))
    line = roads[best].geom
    if line.distance(point) > reach:
        return None
    d = line.project(point)
    a, b = line.interpolate(max(0.0, d - 1.0)), line.interpolate(min(line.length, d + 1.0))
    v = np.array([b.x - a.x, b.y - a.y])
    n = np.linalg.norm(v)
    return (roads[best], v / n) if n > 1e-6 else None


def _road_half(f: Feature, rules: dict | None) -> float:
    from .streets import classify_way

    way = classify_way(f, rules) if rules is not None else None
    if way is None:
        return 3.0
    return max(0.8, way.edge(1.0), way.edge(-1.0))


def bump(width: float, sections: int = 8) -> MeshBuilder:
    """Lomo de toro de ``width`` metros a lo ancho (eje local y) y perfil de coseno a lo largo (eje x), con franjas
    amarillas y negras pintadas encima."""
    m = MeshBuilder()
    xs = np.linspace(-BUMP_LENGTH / 2, BUMP_LENGTH / 2, sections + 1)
    zs = BUMP_HEIGHT * 0.5 * (1 + np.cos(np.pi * xs / (BUMP_LENGTH / 2)))
    stripes = max(2, int(width / 0.6))
    ys = np.linspace(-width / 2, width / 2, stripes + 1)
    for k in range(stripes):
        colour = YELLOW if k % 2 == 0 else (0.12, 0.12, 0.12)
        y0, y1 = ys[k], ys[k + 1]
        pos = [[x, y, z] for x, z in zip(xs, zs) for y in (y0, y1)]
        idx = []
        for s in range(sections):
            a, b, c, d = 2 * s, 2 * s + 1, 2 * s + 2, 2 * s + 3
            idx += [a, c, b, b, c, d]
        slope = np.gradient(zs, xs)
        nrm = np.array([[-g, 0.0, 1.0] for g in slope for _ in (0, 1)])
        m.add(pos, nrm / np.linalg.norm(nrm, axis=1, keepdims=True), idx, None, colour)
    return m


def crossbuck() -> MeshBuilder:
    """Cruz de San Andrés sobre un poste: dos tablas blancas con borde rojo, cruzadas a 2,4 m (la cara mira a -x)."""
    m = MeshBuilder()
    props.tube(m, [[0.05, 0, 0], [0.05, 0, 2.9]], 0.045, 6, METAL)
    for sign in (-1.0, 1.0):
        a = math.radians(35) * sign
        for k, (r0, r1) in enumerate(((-0.6, -0.2), (-0.2, 0.2), (0.2, 0.6))):
            colour = RED_METAL if k != 1 else WHITE
            c0, c1 = np.array([0.0, math.cos(a) * r0, 2.4 + math.sin(a) * r0]), np.array([0.0, math.cos(a) * r1, 2.4 + math.sin(a) * r1])
            along = (c1 - c0) / np.linalg.norm(c1 - c0)
            up = np.array([0.0, -along[2], along[1]]) * 0.11
            x = -0.01 * (sign + 2)
            quad = [c0 - up + [x, 0, 0], c1 - up + [x, 0, 0], c1 + up + [x, 0, 0], c0 + up + [x, 0, 0]]
            m.add(quad, np.array([-1.0, 0.0, 0.0]), [0, 2, 1, 0, 3, 2], None, colour)
            m.add(quad, np.array([1.0, 0.0, 0.0]), [0, 1, 2, 0, 2, 3], None, (0.5, 0.5, 0.5))
    return m


def hydrant(colour=HYDRANT_RED) -> MeshBuilder:
    m = MeshBuilder()
    props.tube(m, [[0, 0, -0.05], [0, 0, 0.12]], 0.14, 8, colour)
    props.tube(m, [[0, 0, 0.12], [0, 0, 0.62]], 0.11, 8, colour)
    props.tube(m, [[0, 0, 0.62], [0, 0, 0.78]], [0.12, 0.05], 8, colour, cap=True)
    for ang in (0.0, math.pi):
        props.tube(m, [[0, 0, 0.45], [0.18 * math.cos(ang), 0.18 * math.sin(ang), 0.45]], 0.045, 6, colour, cap=True)
    props.tube(m, [[0, 0, 0.4], [0, -0.2, 0.4]], 0.06, 6, colour, cap=True)
    return m


def subway_totem() -> MeshBuilder:
    """Poste de acceso al metro: columna con un cubo azul arriba, con el borde blanco."""
    m = MeshBuilder()
    props.tube(m, [[0, 0, 0], [0, 0, 2.7]], 0.06, 8, METAL)
    props.box_mesh(m, [-0.32, -0.32, 2.7], [0.32, 0.32, 3.34], WHITE)
    props.box_mesh(m, [-0.34, -0.28, 2.74], [0.34, 0.28, 3.3], SUBWAY_BLUE)
    props.box_mesh(m, [-0.28, -0.34, 2.74], [0.28, 0.34, 3.3], SUBWAY_BLUE)
    return m


def subway_doorway() -> MeshBuilder:
    """Acceso al metro en una fachada (mira hacia +x): vano oscuro con marco y el letrero azul encima."""
    m = MeshBuilder()
    props.box_mesh(m, [0.0, -1.2, 0.0], [0.05, 1.2, 2.5], (0.04, 0.04, 0.05))  # el vano
    for y in (-1.3, 1.2):
        props.box_mesh(m, [0.0, y, 0.0], [0.12, y + 0.1, 2.6], METAL)
    props.box_mesh(m, [0.0, -1.3, 2.5], [0.12, 1.3, 2.6], METAL)
    props.box_mesh(m, [0.0, -1.05, 2.75], [0.5, 1.05, 3.25], WHITE)
    props.box_mesh(m, [0.02, -1.0, 2.8], [0.52, 1.0, 3.2], SUBWAY_BLUE)
    return m


def facade_spot(point: Point, built, roads: list, tree):
    """El punto de la fachada más cercano a ``point`` y la normal hacia afuera, que mira a la calle si se puede."""
    from shapely.ops import nearest_points

    polys = [g for g in getattr(built, "geoms", [built]) if g.distance(point) < 0.5]
    if not polys:
        return None
    poly = min(polys, key=lambda g: g.distance(point))
    edge = nearest_points(poly.exterior, point)[0]
    hit = _nearest_road(point, roads, tree, 60.0) if tree is not None else None
    if hit is not None:
        road_point = hit[0].geom.interpolate(hit[0].geom.project(point))
        # Si la calle está a la vista, la puerta va en el muro más cercano a ella.
        toward_road = nearest_points(poly.exterior, road_point)[0]
        if toward_road.distance(point) < 25.0:
            edge = toward_road
    at = poly.exterior.project(edge)
    a, b = poly.exterior.interpolate(max(0.0, at - 0.5)), poly.exterior.interpolate(min(poly.exterior.length, at + 0.5))
    d = np.array([b.x - a.x, b.y - a.y])
    if np.linalg.norm(d) < 1e-6:
        return None
    d /= np.linalg.norm(d)
    outward = np.array([d[1], -d[0]])
    if poly.contains(Point(edge.x + outward[0] * 0.3, edge.y + outward[1] * 0.3)):
        outward = -outward
    return (edge.x + outward[0] * 0.02, edge.y + outward[1] * 0.02), outward


def colour_of(tags: dict, default):
    named = {"red": (0.75, 0.12, 0.1), "yellow": (0.88, 0.72, 0.1), "green": (0.2, 0.5, 0.25), "blue": (0.15, 0.3, 0.65),
             "white": (0.9, 0.9, 0.88), "silver": (0.7, 0.72, 0.74), "grey": (0.5, 0.5, 0.5), "gray": (0.5, 0.5, 0.5),
             "orange": (0.9, 0.45, 0.1), "black": (0.12, 0.12, 0.12)}  # fmt: skip
    return named.get(str(tags.get("colour", "")).lower(), default)


FOLD = str.maketrans({"ð": "d", "Ð": "D", "þ": "th", "Þ": "Th", "ß": "ss", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "œ": "oe",
                      "Œ": "OE", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ı": "i", "’": "'", "–": "-"})  # fmt: skip


def display_name(tags: dict) -> str | None:
    """Nombre de la calle tal como cabe en la letra de las placas (latina, sin tildes); si no es latino, el que OSM da en
    inglés o internacional. ``None`` si no hay ninguno escribible."""
    import unicodedata

    for key in ("name", "name:en", "int_name", "name:latin"):
        raw = tags.get(key)
        if not raw:
            continue
        text = unicodedata.normalize("NFKD", str(raw).translate(FOLD))
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
        if text.isascii() and text.strip():
            return text.strip()
    return None


def street_junctions(features: list[Feature], area, limit: int = 300) -> list[tuple[float, float, list]]:
    """Esquinas donde se juntan dos calles con nombre distinto: (x, y, [(nombre, dirección de salida, vía), …])."""
    named: dict[tuple, dict[str, tuple]] = {}
    for f in features:
        if f.kind != "road" or f.geom.geom_type != "LineString" or not f.tags.get("name"):
            continue
        if f.tags.get("highway") in ("footway", "path", "steps", "cycleway", "pedestrian", "service", "track", "bridleway", "corridor"):
            continue
        if f.tags.get("tunnel") or f.tags.get("bridge") or f.tags.get("layer", "0") not in ("0", ""):
            continue
        xy = np.asarray(f.geom.coords)
        for k, p in enumerate(xy):
            key = (round(float(p[0]), 2), round(float(p[1]), 2))
            q = xy[k + 1] if k + 1 < len(xy) else xy[k - 1]
            v = q - p
            n = np.linalg.norm(v)
            if n < 1e-6:
                continue
            label = display_name(f.tags)
            if label is None:
                continue
            here = named.setdefault(key, {})
            here.setdefault(label, (v / n, f))
    out = []
    for (x, y), names in named.items():
        if len(names) < 2 or not area.contains(Point(x, y)):
            continue
        out.append((x, y, [(name, d, f) for name, (d, f) in sorted(names.items())[:2]]))
    out.sort(key=lambda j: _hash(int(j[0] * 10) * 7919 + int(j[1] * 10), 17))
    return out[:limit]


def name_posts(features: list[Feature], area, rules, carriage, built) -> list[tuple[float, float, list[tuple[float, str]]]]:
    """Postes de nombre de calle en una esquina por cruce: (x, y, [(giro de la placa, nombre), …])."""
    out = []
    for x, y, pair in street_junctions(features, area):
        (na, da, fa), (nb, db, fb) = pair
        ha, hb = _road_half(fa, rules), _road_half(fb, rules)
        for sa, sb in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            p = np.array([x, y]) + sa * da * (hb + NAME_REACH) + sb * db * (ha + NAME_REACH)
            here = Point(*p)
            if not area.contains(here) or (carriage is not None and carriage.distance(here) < 0.6) or (built is not None and built.distance(here) < 0.5):
                continue
            out.append((float(p[0]), float(p[1]), [(math.atan2(da[1], da[0]), na), (math.atan2(db[1], db[0]), nb)]))
            break
    return out


def build_street(features: list[Feature], details: list[Feature], hf, area, rules=None, carriage=None, built=None, ground_at=None) -> dict:
    """Lomos de toro, cruces de San Andrés, grifos y accesos al metro (``objects``) y postes con el nombre de las
    calles (``names``, para ``signs.name_blades``)."""
    objects = MeshBuilder()
    counts = {"speed_bumps": 0, "level_crossings": 0, "hydrants": 0, "subway_entrances": 0}
    entrances = []  # (x, y, z, hacia dónde mira el letrero (unitario), en una fachada, el acceso de OSM)
    roads = [f for f in features if f.kind == "road" and f.geom.geom_type == "LineString" and not f.tags.get("tunnel")]
    tree = shapely.STRtree([f.geom for f in roads]) if roads else None
    rails = [f.geom for f in features if f.kind == "rail" and f.geom.geom_type == "LineString"]
    rail_tree = shapely.STRtree(rails) if rails else None
    taken = []

    def ground(x: float, y: float) -> float:
        return float((ground_at or hf.sample)(np.array([x]), np.array([y]))[0])

    def kerb(p: Point, push: float = 0.4) -> Point | None:
        """Si ``p`` cae en la calzada, lo lleva a la vereda más cercana."""
        if carriage is None or not carriage.contains(p):
            return p
        edge = carriage.boundary.interpolate(carriage.boundary.project(p))
        v = np.array([edge.x - p.x, edge.y - p.y])
        n = np.linalg.norm(v)
        if n > 6.0 or n < 1e-6:
            return None
        q = Point(edge.x + v[0] / n * push, edge.y + v[1] / n * push)
        return None if carriage.contains(q) else q

    def toward_street(p: Point) -> np.ndarray:
        """Hacia la calle más cercana (unitario): para que el letrero mire a quien pasa."""
        target = None
        if carriage is not None and not carriage.is_empty:
            target = carriage.boundary.interpolate(carriage.boundary.project(p))
        elif tree is not None:
            line = roads[int(tree.nearest(p))].geom
            target = line.interpolate(line.project(p))
        if target is not None:
            v = np.array([target.x - p.x, target.y - p.y])
            if np.linalg.norm(v) > 1e-3:
                return v / np.linalg.norm(v)
        return np.array([0.0, 1.0])

    for f in details:
        if f.geom.geom_type != "Point" or not area.contains(f.geom):
            continue
        if built is not None and built.contains(f.geom):
            continue
        if f.kind == "calming" and f.tags.get("traffic_calming") in CALMING_KINDS:
            hit = _nearest_road(f.geom, roads, tree, 3.0)
            if hit is None or hit[0].tags.get("highway") in ("footway", "path", "cycleway", "steps", "pedestrian"):
                continue
            way, d = hit
            width = 2 * _road_half(way, rules) - 0.4
            _place(objects, bump(width), (f.geom.x, f.geom.y), math.atan2(d[1], d[0]), ground(f.geom.x, f.geom.y) - 0.01)
            counts["speed_bumps"] += 1
        elif f.kind == "level_crossing" and not ((rules or {}).get("details", {}).get("_level_crossings_drawn") and f.tags.get("railway") == "level_crossing"):
            hit = _nearest_road(f.geom, roads, tree, 4.0)
            if hit is None:
                continue
            way, d = hit
            half = _road_half(way, rules)
            track = 2.5
            if rail_tree is not None:  # la vía cruza: la cruz va antes de los rieles, del lado de quien llega
                near = rail_tree.query(f.geom.buffer(3.0))
                track = 2.5 + (1.5 * (len(near) - 1) if len(near) > 1 else 0.0)
            for k, toward in enumerate((d, -d)):
                right = np.array([toward[1], -toward[0]])
                p = np.array([f.geom.x, f.geom.y]) - toward * (track + 1.0) + right * (half + 0.7)
                if (carriage is not None and carriage.contains(Point(*p))) or (built is not None and built.contains(Point(*p))):
                    continue
                _place(objects, crossbuck(), p, math.atan2(-toward[1], -toward[0]) + math.pi, ground(*p) - 0.02)
                taken.append(Point(*p).buffer(0.5))
            counts["level_crossings"] += 1
        elif f.kind == "hydrant" and f.tags.get("fire_hydrant:type", "pillar") in ("pillar", "wall", ""):
            p = kerb(f.geom)
            if p is None:
                continue
            _place(objects, hydrant(colour_of(f.tags, HYDRANT_RED)), (p.x, p.y), _hash(f.osm_id, 19) * 2 * math.pi, ground(p.x, p.y))
            taken.append(p.buffer(0.4))
            counts["hydrants"] += 1
    for f in details:
        if f.kind == "subway_entrance" and f.geom.geom_type == "Point" and area.contains(f.geom):
            if built is not None and built.buffer(0.3).contains(f.geom):
                # Dentro de un edificio: el acceso queda marcado en su fachada, hacia la calle.
                spot = facade_spot(f.geom, built, roads, tree)
                if spot is None:
                    continue
                (fx, fy), outward = spot
                _place(objects, subway_doorway(), (fx, fy), math.atan2(outward[1], outward[0]), ground(fx, fy))
                entrances.append((fx, fy, ground(fx, fy), np.asarray(outward, dtype=float), True, f))
                taken.append(Point(fx, fy).buffer(1.5))
                counts["subway_entrances"] += 1
                counts["subway_doorways"] = counts.get("subway_doorways", 0) + 1
                continue
            p = kerb(f.geom, 0.8)
            if p is None:
                continue
            p = Point(p.x + 1.2 * math.cos(_hash(f.osm_id, 23) * 6.28), p.y + 1.2 * math.sin(_hash(f.osm_id, 23) * 6.28))
            if carriage is not None and carriage.contains(p):
                continue
            _place(objects, subway_totem(), (p.x, p.y), 0.0, ground(p.x, p.y))
            entrances.append((p.x, p.y, ground(p.x, p.y), toward_street(p), False, f))
            taken.append(p.buffer(0.5))
            counts["subway_entrances"] += 1
    names = name_posts(features, area, rules, carriage, built)
    taken += [Point(x, y).buffer(0.4) for x, y, _ in names]
    counts["street_names"] = len(names)
    return {"objects": objects, "names": names, "keep_out": unary_union(taken) if taken else None, "counts": counts, "entrances": entrances}


# ------------------------------------------------------------------------------- estructuras (grupo C)

BRICK = (0.5, 0.25, 0.18)
CONCRETE = (0.66, 0.65, 0.62)
PANEL = (0.08, 0.1, 0.18)
PANEL_FRAME = (0.7, 0.72, 0.74)
STEP_RISE = 0.16
MAX_PANELS = 4000


def _height(tags: dict, default: float) -> float:
    try:
        value = float(str(tags.get("height", "")).replace("m", "").split()[0])
        return value if 2.0 <= value <= 400.0 else default
    except (ValueError, IndexError):
        return default


def lattice(height: float, base: float, top: float, banded: bool) -> MeshBuilder:
    """Torre de celosía de tres patas que se angosta, con riostras cada pocos metros (franjas rojas y blancas si
    ``banded``, como las que se ven desde un avión)."""
    m = MeshBuilder()
    legs = [np.array([math.cos(a), math.sin(a)]) for a in (0.0, 2.094, 4.189)]
    step = max(3.0, height / 14)
    levels = np.arange(0.0, height + 1e-6, step)
    def at(k: int, z: float):  # noqa: E306
        r = base + (top - base) * z / height
        return np.array([*(legs[k] * r), z])
    for k in range(3):
        for z0, z1 in zip(levels[:-1], levels[1:]):
            colour = (RED_METAL if int(z0 / height * 7) % 2 == 0 else WHITE) if banded else METAL
            props.tube(m, [at(k, z0), at(k, z1)], 0.06 + 0.04 * (1 - z0 / height), 4, colour)
            props.tube(m, [at(k, z1), at((k + 1) % 3, z1)], 0.03, 3, colour)
            props.tube(m, [at(k, z0), at((k + 1) % 3, z1)], 0.025, 3, colour)
    props.tube(m, [[0, 0, height], [0, 0, height + max(2.0, height * 0.08)]], 0.05, 4, METAL)
    return m


def structure(tags: dict, radius: float | None, seed: int) -> MeshBuilder:
    """Torre, mástil, chimenea, estanque elevado o asta según ``man_made`` (y ``tower:type``)."""
    m = MeshBuilder()
    kind = tags.get("man_made")
    tower_type = tags.get("tower:type", "")
    if kind == "flagpole":
        h = _height(tags, 9.0)
        props.tube(m, [[0, 0, 0], [0, 0, h]], [0.07, 0.035], 6, WHITE, cap=True)
        tone = [(0.75, 0.12, 0.12), (0.12, 0.25, 0.6), (0.15, 0.5, 0.25), (0.95, 0.95, 0.95)][int(_hash(seed, 29) * 4)]
        flag = [[0.04, 0, h - 1.0], [1.6, 0, h - 1.0], [1.6, 0, h - 0.05], [0.04, 0, h - 0.05]]
        m.add(flag, np.array([0.0, -1.0, 0.0]), [0, 1, 2, 0, 2, 3, 0, 2, 1, 0, 3, 2], None, tone)
    elif kind in ("mast", "communications_tower") or (kind == "tower" and tower_type in ("communication", "telecommunication", "lattice", "")
                                                       and tags.get("tower:construction") in ("lattice", "guyed_lattice", None)):  # fmt: skip
        h = _height(tags, 30.0 if kind == "mast" else 45.0)
        r = radius or (1.2 if kind == "mast" else 3.0)
        m = lattice(h, r, max(0.4, r * 0.25), h >= 45)
    elif kind == "chimney":
        h = _height(tags, 40.0)
        r = min(radius or 2.0, h / 8)
        props.tube(m, [[0, 0, -0.3], [0, 0, h * 0.97]], [r, r * 0.6], 14, BRICK)
        props.tube(m, [[0, 0, h * 0.97], [0, 0, h]], r * 0.66, 14, (0.15, 0.13, 0.12), cap=True)
    elif kind == "water_tower":
        h = _height(tags, 25.0)
        r = radius or 5.0
        props.tube(m, [[0, 0, -0.3], [0, 0, h * 0.72]], [r * 0.3, r * 0.25], 12, CONCRETE)
        props.tube(m, [[0, 0, h * 0.68], [0, 0, h * 0.74], [0, 0, h * 0.97], [0, 0, h]], [r * 0.3, r, r, r * 0.5], 16, CONCRETE, cap=True)
    else:  # torre de hormigón (mirador, campanario suelto, torre de agua sin datos…)
        h = _height(tags, 20.0)
        r = radius or 2.5
        props.tube(m, [[0, 0, -0.3], [0, 0, h]], [r, r * 0.8], 12, CONCRETE, cap=True)
    return m


def _panel_rows(poly: Polygon, z: float, ground, facing: float, tilt: float, gap: float, limit: int) -> MeshBuilder:
    """Filas de paneles de 1,7 m inclinados ``tilt`` y mirando a ``facing`` (rumbo), separadas ``gap`` (de fondo)."""
    m = MeshBuilder()
    if poly.is_empty or limit <= 0:
        return m
    shapely.prepare(poly)
    f = np.array([math.cos(facing), math.sin(facing)])  # hacia donde mira el panel
    s = np.array([-f[1], f[0]])
    c = np.array(poly.centroid.coords[0])
    r = math.sqrt(poly.area) + max(poly.bounds[2] - poly.bounds[0], poly.bounds[3] - poly.bounds[1])
    depth = 1.7 * math.cos(tilt)
    rise = 1.7 * math.sin(tilt)
    count = 0
    for a in np.arange(-r, r, gap):
        for b in np.arange(-r, r, 1.05):
            p = c + f * a + s * b
            if not poly.contains(Point(*p).buffer(0.9)):
                continue
            base = z if ground is None else float(ground(np.array([p[0]]), np.array([p[1]]))[0]) + 0.6
            lo, hi = p + f * depth / 2, p - f * depth / 2  # el borde bajo, hacia donde mira
            quad = [[*(lo - s * 0.5), base], [*(lo + s * 0.5), base], [*(hi + s * 0.5), base + rise], [*(hi - s * 0.5), base + rise]]
            n = np.array([*(f * math.sin(tilt)), math.cos(tilt)])
            m.add(quad, n, [0, 1, 2, 0, 2, 3], None, PANEL)
            m.add(quad, -n, [0, 2, 1, 0, 3, 2], None, PANEL_FRAME)
            for e in (lo, hi):  # patas
                top = base if e is lo else base + rise
                foot = top - (0.6 if ground is not None else 0.35) - (rise if e is hi else 0.0)
                props.tube(m, [[*e, foot], [*e, top]], 0.025, 3, PANEL_FRAME)
            count += 1
            if count >= limit:
                return m
    return m


def steps(line: LineString, width: float, ground) -> MeshBuilder:
    """Escalera al aire libre (``highway=steps``): peldaños de ~16 cm que suben con el terreno a lo largo de la vía."""
    m = MeshBuilder()
    length = line.length
    if length < 1.5:
        return m
    s = np.linspace(0.0, length, max(2, int(length / 0.5) + 1))
    pts = np.array([line.interpolate(v).coords[0] for v in s])
    z = ground(pts[:, 0], pts[:, 1])
    rise = float(z[-1] - z[0])
    if abs(rise) < 0.5:
        return m
    count = max(2, int(round(abs(rise) / STEP_RISE)))
    edges = np.linspace(0.0, length, count + 1)
    z0 = float(z[0])
    for k in range(count):
        a, b = edges[k], edges[k + 1]
        mid = line.interpolate((a + b) / 2)
        p0, p1 = line.interpolate(a), line.interpolate(b)
        yaw = math.atan2(p1.y - p0.y, p1.x - p0.x)
        top = z0 + rise * (k + 1) / count if rise > 0 else z0 + rise * k / count
        under = float(np.min(ground(np.array([p0.x, p1.x, mid.x]), np.array([p0.y, p1.y, mid.y])))) - 0.3
        _box(m, (mid.x, mid.y), yaw, (b - a) / 2 + 0.01, width / 2, under, top, CONCRETE)
    return m


def build_structures(details: list[Feature], features: list[Feature], hf, area, records=None, ground=None, south: bool = False,
                     blocked=None) -> dict:  # fmt: skip
    """Torres, mástiles, chimeneas, estanques elevados y astas (``objects``), paneles solares (``panels``) y escaleras
    al aire libre (``steps``). ``south``: el sol queda al sur (hemisferio norte), y los paneles miran hacia allá."""
    ground = ground or hf.sample
    objects, panels, stairs = MeshBuilder(), MeshBuilder(), MeshBuilder()
    counts = {"towers": 0, "solar_roofs": 0, "solar_farms": 0, "outdoor_steps": 0}
    taken = []
    roofs = [r for r in (records or []) if r.get("top") is not None and not r.get("skip")]
    roof_tree = shapely.STRtree([r["poly"] for r in roofs]) if roofs else None
    facing = -math.pi / 2 if south else math.pi / 2
    left = MAX_PANELS
    for f in details:
        if not area.intersects(f.geom):
            continue
        if f.kind == "tower":
            if "building" in f.tags and f.geom.geom_type != "Point":
                continue  # ya es un edificio
            c = f.geom.centroid
            if f.geom.geom_type == "Point" and blocked is not None and blocked.contains(c) and f.tags.get("man_made") not in ("mast", "flagpole"):
                continue
            radius = math.sqrt(f.geom.area / math.pi) if f.geom.geom_type == "Polygon" else None
            z = float(np.min(ground(np.array([c.x - 0.5, c.x + 0.5, c.x]), np.array([c.y, c.y, c.y + 0.5]))))
            roof = None
            if roof_tree is not None and f.geom.geom_type == "Point":
                hits = [roofs[i] for i in roof_tree.query(c) if roofs[i]["poly"].contains(c)]
                if hits:  # un mástil o un asta sobre un edificio: sobre su techo plano
                    roof = max(hits, key=lambda r: r["top"])
                    if roof.get("rise", 0) > 0 or f.tags.get("man_made") not in ("mast", "flagpole", "communications_tower", "tower"):
                        continue
                    z = roof["top"]
            _place(objects, structure(f.tags, radius, f.osm_id), (c.x, c.y), _hash(f.osm_id, 31) * 2 * math.pi, z)
            taken.append(c.buffer((radius or 1.5) + 0.5))
            counts["towers"] += 1
        elif f.kind == "solar" and f.geom.geom_type == "Polygon" and left > 0:
            poly = f.geom.intersection(area)
            hits = [roofs[i] for i in roof_tree.query(poly)] if roof_tree is not None else []
            # Un techo, o los escalones de un mismo edificio en una cuesta, que cubren la mayor parte del arreglo.
            hits = [(r, r["poly"].intersection(poly).area) for r in hits]
            hits = [(r, a) for r, a in hits if a > 0.1 * poly.area]
            if sum(a for _, a in hits) > 0.5 * poly.area:
                flat = [r for r, _ in hits if r.get("rise", 0) <= 0]
                if not flat:
                    continue  # techo inclinado: los paneles irían pegados a sus aguas (no se dibujan)
                part = MeshBuilder()
                for roof in flat:
                    rows = _panel_rows(poly.intersection(roof["poly"].buffer(-0.8)), roof["top"] + 0.35, None, facing, math.radians(12), 2.2,
                                       left - part.triangle_count // 4)  # fmt: skip
                    if not rows.empty:
                        pos, nrm, uv, col, idx = rows.arrays()
                        part.add(pos, nrm, idx, uv, col)
                counts["solar_roofs"] += 1
            elif f.tags.get("location", "") not in ("roof", "rooftop") and poly.area > 30:
                part = _panel_rows(poly.buffer(-1.0), 0.0, ground, facing, math.radians(25), 4.5, left)
                counts["solar_farms"] += 1
                taken.append(poly)
            else:
                continue
            left -= part.triangle_count // 4 if not part.empty else 0
            if not part.empty:
                pos, nrm, uv, col, idx = part.arrays()
                panels.add(pos, nrm, idx, uv, col)
    for f in features:
        if f.kind != "road" or f.tags.get("highway") != "steps" or f.geom.geom_type != "LineString":
            continue
        if f.tags.get("tunnel") or f.tags.get("bridge") or f.tags.get("indoor") == "yes" or f.tags.get("layer", "0") not in ("0", ""):
            continue
        line = f.geom.intersection(area)
        if line.geom_type != "LineString" or (blocked is not None and blocked.intersects(line.interpolate(0.5, normalized=True))):
            continue
        try:
            width = float(str(f.tags.get("width", "2")).split()[0])
        except ValueError:
            width = 2.0
        part = steps(line, min(6.0, max(1.0, width)), ground)
        if not part.empty:
            pos, nrm, uv, col, idx = part.arrays()
            stairs.add(pos, nrm, idx, uv, col)
            counts["outdoor_steps"] += 1
    return {"objects": objects, "panels": panels, "steps": stairs, "keep_out": unary_union(taken) if taken else None, "counts": counts}


# -------------------------------------------------------------------------- números de casa (grupo D)

PLAQUE_HEIGHT = 2.3  # sobre la vereda
PLAQUE_OUT = 0.12  # separada del muro, para que no se hunda en molduras


def _ascii(text: str) -> str | None:
    import unicodedata

    text = "".join(ch for ch in unicodedata.normalize("NFKD", str(text).translate(FOLD)) if not unicodedata.combining(ch)).strip()
    return text if text and text.isascii() and len(text) <= 8 else None


def house_numbers(osm: dict | None, records: list, proj, roads: list, ground) -> list[tuple[float, float, float, float, str]]:
    """Placas con el número de cada casa (``addr:housenumber`` del edificio o de un punto en él): (x, y, z, rumbo, texto).

    Va en el muro: donde OSM pone la puerta (un punto en el contorno), o si no, en el muro que mira a la calle más
    cercana, a un lado de su centro, a 2,3 m del suelo."""
    usable = [r for r in records if not r.get("skip") and r.get("height", 0) >= 2.5 and r["feat"].kind == "building"]
    if not usable:
        return []
    tree = shapely.STRtree([r["poly"] for r in usable])
    wanted: dict[int, list] = {}  # índice del edificio -> [(número, punto o None)]
    for i, r in enumerate(usable):
        text = _ascii(r["feat"].tags.get("addr:housenumber", "")) if r["feat"].tags.get("addr:housenumber") else None
        if text:
            wanted.setdefault(i, []).append((text, None))
    for el in (osm or {}).get("elements", []):
        tags = el.get("tags") or {}
        if el.get("type") != "node" or "addr:housenumber" not in tags or "lat" not in el or "building" in tags:
            continue
        text = _ascii(tags["addr:housenumber"])
        if text is None:
            continue
        x, y = proj.to_local(el["lat"], el["lon"])
        p = Point(float(x), float(y))
        hits = [int(j) for j in tree.query(p.buffer(2.0))]
        if not hits:
            continue
        j = min(hits, key=lambda k: usable[k]["poly"].distance(p))
        if usable[j]["poly"].distance(p) > 2.0:
            continue
        on_wall = usable[j]["poly"].exterior.distance(p) < 1.5  # la puerta: el punto va en el contorno
        wanted.setdefault(j, []).append((text, p if on_wall else None))
    lines = [f.geom for f in roads if f.geom.geom_type == "LineString" and f.tags.get("highway") not in ("steps", "corridor")]
    road_tree = shapely.STRtree(lines) if lines else None
    rows = []
    for j, numbers in wanted.items():
        poly = shapely.geometry.polygon.orient(usable[j]["poly"], 1.0)
        ring = np.asarray(poly.exterior.coords)
        seen = set()
        for text, at in numbers:
            if text in seen:
                continue
            seen.add(text)
            if at is not None:
                d = poly.exterior.project(at)
                k = int(np.searchsorted(np.cumsum(np.linalg.norm(np.diff(ring, axis=0), axis=1)), d))
                k = min(k, len(ring) - 2)
                spot = np.array(poly.exterior.interpolate(d).coords[0])
            else:
                edges = [(k, np.linalg.norm(ring[k + 1] - ring[k])) for k in range(len(ring) - 1)]
                edges = [(k, n) for k, n in edges if n >= 2.5] or edges
                if road_tree is not None:
                    centre = poly.centroid
                    near = lines[int(road_tree.nearest(centre))]
                    k = min(edges, key=lambda e: near.distance(Point(*(ring[e[0]] + ring[e[0] + 1]) / 2)))[0]
                else:
                    k = max(edges, key=lambda e: e[1])[0]
                a, b = ring[k], ring[k + 1]
                length = np.linalg.norm(b - a)
                spot = a + (b - a) * (0.5 + min(0.3, 1.4 / max(length, 1e-6)))  # junto a la puerta, a un lado del centro
            a, b = ring[k], ring[k + 1]
            along = (b - a) / max(1e-9, np.linalg.norm(b - a))
            out = np.array([along[1], -along[0]])  # el contorno va antihorario: afuera queda a la derecha
            p = spot + out * PLAQUE_OUT
            z = float(ground(np.array([spot[0] + out[0] * 0.6]), np.array([spot[1] + out[1] * 0.6]))[0]) + PLAQUE_HEIGHT
            rows.append((float(p[0]), float(p[1]), z, math.atan2(out[1], out[0]), text))
    return rows


# ----------------------------------------------------------------------------------- oclusores (grupo D)

OCCLUDER_MIN_HEIGHT = 5.0
OCCLUDER_MIN_AREA = 40.0
OCCLUDER_INSET = 0.4  # dentro de los muros: un oclusor nunca tapa lo que el muro deja ver


def occluders(records: list) -> MeshBuilder:
    """Caja simple de cada edificio grande, metida un poco dentro de sus muros, del piso al alero. Godot la importa
    como oclusor (sufijo ``-occonly``): lo que queda detrás de una manzana no se dibuja."""
    m = MeshBuilder()
    for r in records:
        if r.get("skip") or r.get("top") is None or r.get("height", 0) < OCCLUDER_MIN_HEIGHT or r["poly"].area < OCCLUDER_MIN_AREA:
            continue
        if r.get("volume") or r.get("min_height", 0) > 0:
            continue  # voladizos y pasos elevados: por debajo se ve
        if r.get("iconic") == "stadium" or r["poly"].interiors:
            continue  # La caja maciza ocultaría la cancha o el patio.
        inset = max(OCCLUDER_INSET, r.get("occluder_inset", 0.0))  # dejar libres las terrazas profundas
        shape = r["poly"].simplify(0.5).buffer(-inset, join_style="mitre")
        pieces = [p for p in layers.polygons_of(shape) if p.area >= OCCLUDER_MIN_AREA / 2]
        if not pieces:
            continue
        z0 = float(r.get("ref", 0.0)) + 0.3
        z1 = float(r["top"]) - float(r.get("rise", 0.0)) - 0.2
        if z1 - z0 < 2.0:
            continue
        for poly in pieces:
            poly = shapely.geometry.polygon.orient(Polygon(poly.exterior), 1.0)  # sin patios: el oclusor es macizo
            xy = np.asarray(poly.exterior.coords)[:-1]
            n = len(xy)
            pos = np.vstack([np.column_stack([xy, np.full(n, z0)]), np.column_stack([xy, np.full(n, z1)])])
            idx = []
            for k in range(n):
                j = (k + 1) % n
                idx += [k, j, n + j, k, n + j, n + k]
            verts, tri = layers.triangulate(poly)
            m.add(pos, layers.UP, idx)
            if len(tri):
                m.add(np.column_stack([verts, np.full(len(verts), z1)]), layers.UP, tri)
    return m
