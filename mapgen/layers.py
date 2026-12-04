"""Construcción de las capas del modelo: terreno, edificios, calles, agua y árboles."""

from __future__ import annotations

import math
import zlib

import mapbox_earcut as earcut
import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .gltf import MeshBuilder
from .osm import Feature, parse_length
from .terrain import HeightField
from .textures import FACADE_BAYS, FACADE_FLOORS

UP = np.array([0.0, 0.0, 1.0], dtype=np.float32)


# ---------------------------------------------------------------- utilidades


def polygons_of(geom) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 0.05 else []
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(polygons_of(g))
    return out


def triangulate(poly: Polygon) -> tuple[np.ndarray, np.ndarray]:
    """Polígono (con agujeros) -> (vértices Nx2, índices de triángulos, antihorarios)."""
    poly = orient(poly, 1.0)
    rings = [np.asarray(poly.exterior.coords)[:-1]]
    rings += [np.asarray(r.coords)[:-1] for r in poly.interiors if len(r.coords) >= 4]
    verts = np.concatenate(rings).astype(np.float64)
    ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    idx = earcut.triangulate_float64(verts, ends).reshape(-1, 3)
    if len(idx):
        a, b, c = verts[idx[:, 0]], verts[idx[:, 1]], verts[idx[:, 2]]
        cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        idx = idx[np.abs(cross) > 1e-9]
        flip = cross[np.abs(cross) > 1e-9] < 0
        idx[flip] = idx[flip][:, ::-1]
    return verts, idx.reshape(-1)


def split_by_grid(geom, bounds: tuple[float, float, float, float], cell: float) -> list[Polygon]:
    """Corta una geometría en piezas de a lo más ``cell`` metros de lado."""
    pieces: list[Polygon] = []

    def recurse(g, x0, y0, x1, y1):
        g = shapely.clip_by_rect(g, x0, y0, x1, y1)
        if g.is_empty:
            return
        w, h = x1 - x0, y1 - y0
        if w <= cell * 1.001 and h <= cell * 1.001:
            pieces.extend(polygons_of(g))
        elif w >= h:
            mid = x0 + max(1, round(w / cell / 2)) * cell if w > 2.5 * cell else (x0 + x1) / 2
            recurse(g, x0, y0, mid, y1)
            recurse(g, mid, y0, x1, y1)
        else:
            mid = y0 + max(1, round(h / cell / 2)) * cell if h > 2.5 * cell else (y0 + y1) / 2
            recurse(g, x0, y0, x1, mid)
            recurse(g, x0, mid, x1, y1)

    recurse(geom, *bounds)
    return pieces


def _hash01(value: int, salt: int = 0) -> float:
    return (zlib.crc32(f"{value}:{salt}".encode()) & 0xFFFFFF) / 0xFFFFFF


class Chunk:
    """Una baldosa cuadrada del mapa, con su propia textura satelital."""

    def __init__(self, cx: int, cy: int, x0: float, y0: float, x1: float, y1: float, material: int):
        self.cx, self.cy = cx, cy
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.material = material

    @property
    def name(self) -> str:
        return f"{self.cx}_{self.cy}"

    def uv(self, x, y) -> np.ndarray:
        u = (np.asarray(x) - self.x0) / (self.x1 - self.x0)
        v = (self.y1 - np.asarray(y)) / (self.y1 - self.y0)
        return np.stack([u, v], axis=-1)


# -------------------------------------------------------------------- terreno


def build_terrain(hf: HeightField, chunk: Chunk, i0: int, i1: int, j0: int, j1: int) -> MeshBuilder:
    """Malla del terreno para las celdas [i0, i1] x [j0, j1] de la grilla."""
    xs = hf.x0 + np.arange(i0, i1 + 1) * hf.dx
    ys = hf.y0 + np.arange(j0, j1 + 1) * hf.dy
    gx, gy = np.meshgrid(xs, ys)
    gz = hf.heights[j0 : j1 + 1, i0 : i1 + 1]
    dzdy, dzdx = np.gradient(hf.heights, hf.dy, hf.dx)
    nrm = np.stack([-dzdx[j0 : j1 + 1, i0 : i1 + 1], -dzdy[j0 : j1 + 1, i0 : i1 + 1], np.ones_like(gz)], axis=-1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    w, h = i1 - i0 + 1, j1 - j0 + 1
    ii, jj = np.meshgrid(np.arange(w - 1), np.arange(h - 1))
    a = (jj * w + ii).ravel()
    b, c, d = a + 1, a + w + 1, a + w
    idx = np.stack([a, b, c, a, c, d], axis=1).ravel()
    mesh = MeshBuilder()
    mesh.add(
        np.stack([gx, gy, gz], axis=-1).reshape(-1, 3),
        nrm.reshape(-1, 3),
        idx,
        chunk.uv(gx.ravel(), gy.ravel()),
    )
    return mesh


def drape(mesh: MeshBuilder, geom, hf: HeightField, bounds, cell: float, offset: float, uv_scale: float, color=None):
    """Apoya polígonos sobre el terreno, cortados para seguir su relieve."""
    for piece in split_by_grid(geom, bounds, cell):
        verts, idx = triangulate(piece)
        if not len(idx):
            continue
        z = hf.sample(verts[:, 0], verts[:, 1]) + offset
        mesh.add(np.column_stack([verts, z]), UP, idx, verts / uv_scale, color)


# ------------------------------------------------------------------ edificios

LEVEL_HEIGHT = 3.2
DEFAULT_LEVELS = {
    "house": 2, "detached": 2, "semidetached_house": 2, "terrace": 2, "bungalow": 1, "residential": 3,
    "apartments": 6, "commercial": 3, "retail": 2, "office": 8, "industrial": 2, "warehouse": 2,
    "garage": 1, "garages": 1, "shed": 1, "hut": 1, "roof": 1, "kiosk": 1, "carport": 1, "church": 4,
    "cathedral": 7, "school": 3, "university": 4, "hospital": 6, "hotel": 8, "supermarket": 2,
    "train_station": 3, "stadium": 6, "civic": 3, "public": 3, "government": 4,
}  # fmt: skip
INDUSTRIAL = {"industrial", "warehouse", "garage", "garages", "shed", "hangar", "carport", "roof", "barn", "service"}
OFFICE = {"office", "commercial", "hotel", "government"}
WALL_PALETTE = np.array(
    [
        [0.93, 0.90, 0.84], [0.88, 0.84, 0.76], [0.84, 0.78, 0.68], [0.90, 0.88, 0.86], [0.80, 0.76, 0.72],
        [0.86, 0.72, 0.60], [0.74, 0.56, 0.46], [0.82, 0.82, 0.80], [0.92, 0.86, 0.72], [0.78, 0.80, 0.78],
    ],
    dtype=np.float32,
)  # fmt: skip
NAMED_COLOURS = {
    "white": "#f2f2ee", "black": "#2a2a2a", "grey": "#9a9a9a", "gray": "#9a9a9a", "red": "#a8483c",
    "brown": "#7a5a44", "yellow": "#e2c86a", "beige": "#dccfb4", "blue": "#5a7aa6", "green": "#6a8a62",
    "orange": "#d08a4a", "pink": "#e0b0b0", "cream": "#ece2c6", "silver": "#c0c4c8", "tan": "#cdb088",
}  # fmt: skip


def parse_colour(value: str | None) -> np.ndarray | None:
    if not value:
        return None
    value = NAMED_COLOURS.get(value.strip().lower(), value.strip())
    if value.startswith("#") and len(value) in (4, 7):
        digits = value[1:]
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        try:
            rgb = np.array([int(digits[i : i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0
        except ValueError:
            return None
        return rgb**2.2  # sRGB -> lineal, que es lo que espera COLOR_0
    return None


def building_heights(tags: dict, osm_id: int, area: float) -> tuple[float, float]:
    """(altura sobre el suelo, altura mínima) en metros, con valores razonables si OSM no los trae."""
    min_height = parse_length(tags.get("min_height")) or 0.0
    if not min_height and tags.get("building:min_level"):
        min_height = (parse_length(tags["building:min_level"]) or 0.0) * LEVEL_HEIGHT
    height = parse_length(tags.get("height")) or parse_length(tags.get("building:height"))
    if height is None:
        levels = parse_length(tags.get("building:levels"))
        if levels is not None:
            height = max(1.0, levels) * LEVEL_HEIGHT + 0.6
        else:
            kind = tags.get("building") or tags.get("building:part") or "yes"
            base = DEFAULT_LEVELS.get(kind)
            if base is None:
                # Sin datos: se estima por la superficie de la planta.
                base = 1 if area < 40 else 2 if area < 250 else 3 if area < 1200 else 4
            # Variación determinista para que la ciudad no quede pareja.
            height = (base + (_hash01(osm_id) - 0.3) * 0.8) * LEVEL_HEIGHT
    return max(height, min_height + 2.0, 2.5), max(0.0, min_height)


def facade_style(tags: dict, height: float) -> str:
    kind = tags.get("building") or tags.get("building:part") or "yes"
    if kind in INDUSTRIAL:
        return "industrial"
    if kind in OFFICE or height > 40:
        return "office"
    return "residential"


def filter_building_parts(features: list[Feature]) -> list[Feature]:
    """Si un edificio está modelado con ``building:part``, se usan las partes y no el contorno."""
    parts = [f for f in features if f.kind == "building_part"]
    buildings = [f for f in features if f.kind == "building"]
    if not parts:
        return buildings
    tree = shapely.STRtree([p.geom for p in parts])
    kept = []
    for b in buildings:
        covered = 0.0
        for i in tree.query(b.geom, predicate="intersects"):
            covered += b.geom.intersection(parts[int(i)].geom).area
        if covered < 0.5 * b.geom.area:
            kept.append(b)
    return kept + parts


def _wall_runs(ring: np.ndarray) -> list[list[int]]:
    """Agrupa aristas consecutivas casi colineales, para repartir ventanas por muro."""
    n = len(ring)
    d = np.roll(ring, -1, axis=0) - ring
    ang = np.arctan2(d[:, 1], d[:, 0])
    turn = np.abs((ang - np.roll(ang, 1) + np.pi) % (2 * np.pi) - np.pi)  # giro al entrar a cada arista
    corners = np.nonzero(turn > math.radians(25))[0]
    if len(corners) == 0:
        return [list(range(n))]
    runs = []
    for k, start in enumerate(corners):
        end = corners[(k + 1) % len(corners)]
        run, i = [], int(start)
        while True:
            run.append(i)
            i = (i + 1) % n
            if i == end:
                break
        runs.append(run)
    return runs


def add_walls(mesh: MeshBuilder, poly: Polygon, base: float, top: float, ref: float, colour, osm_id: int, style: str):
    bay_width = 3.4 if style != "office" else 3.0
    floors = max(1, round((top - ref) / LEVEL_HEIGHT))
    u_shift = int(_hash01(osm_id, 1) * FACADE_BAYS)
    v_shift = int(_hash01(osm_id, 2) * FACADE_FLOORS)
    v_top = v_shift / FACADE_FLOORS
    v_per_m = floors / max(0.1, top - ref) / FACADE_FLOORS
    v_base = v_top + (top - base) * v_per_m
    poly = orient(poly, 1.0)
    for line in [poly.exterior, *poly.interiors]:
        ring = np.asarray(line.coords)[:-1]
        if len(ring) < 3:
            continue
        nxt = np.roll(ring, -1, axis=0)
        lengths = np.linalg.norm(nxt - ring, axis=1)
        for run in _wall_runs(ring):
            total = float(lengths[run].sum())
            if total < 0.05:
                continue
            if style == "industrial":
                u0, u_per_m = 0.0, 1.0 / 6.0
            elif total >= 2.4:
                bays = max(1, round(total / bay_width))
                u0, u_per_m = u_shift / FACADE_BAYS, bays / total / FACADE_BAYS
            else:  # muro corto: solo la franja sin ventana
                u0, u_per_m = 0.02 / FACADE_BAYS, 0.05 / total / FACADE_BAYS
            along = 0.0
            for i in run:
                length = float(lengths[i])
                if length < 1e-4:
                    continue
                p0, p1 = ring[i], nxt[i]
                normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
                ua, ub = u0 + along * u_per_m, u0 + (along + length) * u_per_m
                along += length
                mesh.add(
                    [[p0[0], p0[1], base], [p1[0], p1[1], base], [p1[0], p1[1], top], [p0[0], p0[1], top]],
                    normal,
                    [0, 1, 2, 0, 2, 3],
                    [[ua, v_base], [ub, v_base], [ub, v_top], [ua, v_top]],
                    colour,
                )


def building_colour(tags: dict, osm_id: int, style: str) -> np.ndarray:
    tagged = parse_colour(tags.get("building:colour") or tags.get("building:color"))
    if tagged is not None:
        return tagged
    if style == "office":
        tint = 0.82 + 0.18 * _hash01(osm_id, 3)
        return np.array([tint, tint, min(1.0, tint + 0.04)], dtype=np.float32)
    return WALL_PALETTE[int(_hash01(osm_id, 3) * len(WALL_PALETTE)) % len(WALL_PALETTE)]


# --------------------------------------------------------------------- calles

ROAD_WIDTHS = {
    "motorway": 14.0, "trunk": 12.0, "primary": 11.0, "secondary": 9.0, "tertiary": 8.0,
    "motorway_link": 7.0, "trunk_link": 7.0, "primary_link": 6.5, "secondary_link": 6.0, "tertiary_link": 6.0,
    "residential": 6.5, "unclassified": 6.5, "living_street": 5.5, "service": 3.8, "road": 6.0,
    "busway": 6.5, "track": 3.0,
}  # fmt: skip
PATH_WIDTHS = {"pedestrian": 5.0, "footway": 2.0, "path": 1.6, "cycleway": 2.2, "steps": 2.2, "bridleway": 2.0}


def road_width(tags: dict) -> tuple[str, float] | None:
    """('road' | 'path', ancho en metros), o ``None`` si la vía no se dibuja."""
    kind = tags.get("highway", "")
    if tags.get("tunnel") in ("yes", "building_passage") or tags.get("covered") == "yes":
        return None
    try:
        if float(tags.get("layer", "0")) < 0:
            return None
    except ValueError:
        pass
    explicit = parse_length(tags.get("width"))
    if kind in ROAD_WIDTHS:
        width = ROAD_WIDTHS[kind]
        lanes = parse_length(tags.get("lanes"))
        if lanes:
            width = max(3.0, lanes * 3.3 + 0.6)
        if explicit and 2.0 <= explicit <= 40.0:
            width = explicit
        return "road", width
    if kind in PATH_WIDTHS:
        width = explicit if explicit and 0.8 <= explicit <= 20.0 else PATH_WIDTHS[kind]
        return "path", width
    return None


def buffer_lines(items: list[tuple[object, float]], clip) -> object:
    """Une líneas ensanchadas a su ancho y las recorta al área del mapa."""
    if not items:
        return Polygon()
    shapes = [geom.buffer(width / 2.0, cap_style="flat", join_style="round", quad_segs=3) for geom, width in items]
    # Tapas redondas pequeñas para cerrar las uniones entre tramos.
    for geom, width in items:
        ends = shapely.points([geom.coords[0], geom.coords[-1]])
        shapes.extend(shapely.buffer(ends, width / 2.0, quad_segs=3))
    return unary_union(shapes).intersection(clip)


# -------------------------------------------------------------------- árboles

_PHI = (1 + 5**0.5) / 2
_ICO_V = np.array(
    [[-1, _PHI, 0], [1, _PHI, 0], [-1, -_PHI, 0], [1, -_PHI, 0], [0, -1, _PHI], [0, 1, _PHI],
     [0, -1, -_PHI], [0, 1, -_PHI], [_PHI, 0, -1], [_PHI, 0, 1], [-_PHI, 0, -1], [-_PHI, 0, 1]],
    dtype=np.float64,
)  # fmt: skip
_ICO_V /= np.linalg.norm(_ICO_V, axis=1, keepdims=True)
_ICO_F = np.array(
    [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6],
     [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10],
     [8, 6, 7], [9, 8, 1]]
)  # fmt: skip


def add_tree(mesh: MeshBuilder, x: float, y: float, z: float, height: float, rng: np.random.Generator):
    trunk_h, trunk_r = height * 0.38, max(0.12, height * 0.022)
    crown_r, crown_h = height * rng.uniform(0.24, 0.34), height * 0.66
    # Tronco: prisma de 5 caras.
    ang = np.arange(5) * 2 * np.pi / 5
    ring = np.column_stack([np.cos(ang), np.sin(ang)])
    bottom = np.column_stack([x + ring[:, 0] * trunk_r, y + ring[:, 1] * trunk_r, np.full(5, z - 0.3)])
    top = bottom + [0, 0, trunk_h + 0.3]
    idx = []
    for k in range(5):
        n = (k + 1) % 5
        idx += [k, n, 5 + n, k, 5 + n, 5 + k]
    normals = np.column_stack([ring, np.zeros(5)])
    mesh.add(np.vstack([bottom, top]), np.vstack([normals, normals]), idx, None, [0.13, 0.085, 0.055])
    # Copa: icosaedro deformado, más oscuro por abajo.
    jitter = 1.0 + rng.uniform(-0.16, 0.16, (12, 1))
    rot = rng.uniform(0, 2 * np.pi)
    cr, sr = math.cos(rot), math.sin(rot)
    unit = _ICO_V @ np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]]).T
    pts = unit * jitter * [crown_r, crown_r, crown_h / 2] + [x, y, z + trunk_h + crown_h / 2 - 0.2]
    green = np.array([0.07, 0.17, 0.04]) * rng.uniform(0.75, 1.35) + [rng.uniform(0, 0.03), 0, 0]
    shade = 0.62 + 0.38 * (unit[:, 2:3] + 1) / 2
    mesh.add(pts, unit, _ICO_F.ravel(), None, green[None, :] * shade)


def scatter_points(geom, spacing: float, rng: np.random.Generator, limit: int) -> np.ndarray:
    """Puntos al azar dentro de un polígono, uno cada ``spacing``² metros cuadrados aprox."""
    if geom.is_empty or limit <= 0:
        return np.zeros((0, 2))
    x0, y0, x1, y1 = geom.bounds
    count = int(min(limit * 3, (x1 - x0) * (y1 - y0) / spacing**2))
    if count <= 0:
        return np.zeros((0, 2))
    pts = np.column_stack([rng.uniform(x0, x1, count), rng.uniform(y0, y1, count)])
    inside = shapely.contains_xy(geom, pts[:, 0], pts[:, 1])
    return pts[inside][:limit]


