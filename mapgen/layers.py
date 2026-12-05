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
        try:
            g = shapely.clip_by_rect(g, x0, y0, x1, y1)
        except shapely.errors.GEOSException:
            # Una astilla degenerada hace fallar el recorte rápido: se repara y se corta con el método general.
            try:
                g = shapely.make_valid(g).intersection(shapely.box(x0, y0, x1, y1))
            except shapely.errors.GEOSException:
                return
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
        self.uv_size: float | None = None  # si se define, la textura se repite cada tantos metros en vez de cubrir la baldosa

    @property
    def name(self) -> str:
        return f"{self.cx}_{self.cy}"

    def uv(self, x, y) -> np.ndarray:
        if self.uv_size:
            return np.stack([np.asarray(x) / self.uv_size, np.asarray(y) / self.uv_size], axis=-1)
        u = (np.asarray(x) - self.x0) / (self.x1 - self.x0)
        v = (self.y1 - np.asarray(y)) / (self.y1 - self.y0)
        return np.stack([u, v], axis=-1)


# -------------------------------------------------------------------- terreno


def build_terrain(hf: HeightField, chunk: Chunk, i0: int, i1: int, j0: int, j1: int, colour=None) -> MeshBuilder:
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
        colour,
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
    "boat": 1, "houseboat": 1, "ship": 1, "garage": 1, "garages": 1, "shed": 1, "hut": 1, "roof": 1, "kiosk": 1, "carport": 1, "church": 4,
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


def add_walls(
    mesh: MeshBuilder,
    poly: Polygon,
    base: float,
    top: float,
    ref: float,
    colour,
    osm_id: int,
    style: str,
    bay_width: float = 3.4,
    level_height: float = LEVEL_HEIGHT,
):
    floors = max(1, round((top - ref) / level_height))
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
            if style in ("industrial", "retail"):
                u0, u_per_m = 0.0, 1.0 / bay_width / FACADE_BAYS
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


# --------------------------------------------------------------------- techos

ROOF_ALIASES = {
    "half-hipped": "hipped", "mansard": "hipped", "gambrel": "gabled", "saltbox": "gabled", "onion": "dome",
    "cone": "pyramidal", "round": "round", "skillion": "skillion", "gabled": "gabled", "hipped": "hipped",
    "pyramidal": "pyramidal", "dome": "dome",
}  # fmt: skip


def roof_shape(tags: dict, defaults: dict, poly: Polygon, height: float) -> str:
    """Forma del techo: la etiqueta ``roof:shape`` manda; si falta, la regla por tipo de edificio."""
    tagged = tags.get("roof:shape")
    if tagged:
        return ROOF_ALIASES.get(tagged, "flat")
    kind = tags.get("building") or tags.get("building:part") or ""
    shape = defaults.get(kind)
    if tags.get("amenity") == "place_of_worship" and not shape:
        shape = defaults.get("church")
    if not shape or height > 30 or poly.area > 2500:
        return "flat"
    # Una planta muy irregular no se adivina: queda plana.
    if poly.area / max(1.0, poly.minimum_rotated_rectangle.area) < 0.6:
        return "flat"
    return shape


def _rectangle_axes(poly: Polygon):
    """(centro, eje largo, eje corto, medio largo, medio ancho) del rectángulo que envuelve la planta."""
    corners = np.asarray(poly.minimum_rotated_rectangle.exterior.coords)[:4]
    a, b = corners[1] - corners[0], corners[2] - corners[1]
    la, lb = np.linalg.norm(a), np.linalg.norm(b)
    if la < lb:
        a, b, la, lb = b, a, lb, la
    return corners.mean(axis=0), a / max(la, 1e-9), b / max(lb, 1e-9), la / 2, lb / 2


def roof_profile(poly: Polygon, shape: str, tags: dict, height: float):
    """(alto del techo, función xy -> alto sobre el alero). El alero queda en ``tope - alto``."""
    centre, long_axis, short_axis, half_long, half_short = _rectangle_axes(poly)
    rise = parse_length(tags.get("roof:height"))
    if rise is None and tags.get("roof:levels"):
        rise = (parse_length(tags["roof:levels"]) or 0) * LEVEL_HEIGHT
    if rise is None:
        if shape == "dome":
            rise = half_short
        elif shape == "pyramidal":
            rise = half_short * 0.9
        elif shape == "skillion":
            rise = half_short * 0.35
        else:
            rise = half_short * math.tan(math.radians(30))
        rise = min(rise, 0.45 * height, 9.0 if shape != "dome" else 30.0)
    rise = float(min(max(rise, 0.3), height - 1.5)) if height > 2.0 else 0.0
    boundary = poly.boundary
    inradius = max(0.5, float(shapely.distance(poly.representative_point(), boundary)), half_short * 0.5)

    def across(xy: np.ndarray) -> np.ndarray:
        return (np.asarray(xy) - centre) @ short_axis / max(half_short, 1e-6)  # -1..1 de un lado al otro

    def inward(xy: np.ndarray) -> np.ndarray:
        d = shapely.distance(shapely.points(np.asarray(xy)), boundary)
        return np.clip(d / inradius, 0.0, 1.0)

    if shape == "gabled":
        fn = lambda xy: rise * np.clip(1.0 - np.abs(across(xy)), 0.0, 1.0)
    elif shape == "round":
        fn = lambda xy: rise * np.sqrt(np.clip(1.0 - across(xy) ** 2, 0.0, 1.0))
    elif shape == "skillion":
        fn = lambda xy: rise * np.clip((across(xy) + 1.0) / 2.0, 0.0, 1.0)
    elif shape == "dome":
        fn = lambda xy: rise * np.sqrt(np.clip(1.0 - (1.0 - inward(xy)) ** 2, 0.0, 1.0))
    elif shape in ("hipped", "pyramidal"):
        fn = lambda xy: rise * inward(xy)
    else:
        return 0.0, lambda xy: np.zeros(len(xy))
    return rise, fn


def add_shaped_roof(mesh: MeshBuilder, piece: Polygon, profile, eave: float, uv_fn, colour, cell: float):
    """Techo con pendiente sobre ``piece``: se corta en celdas y cada cara lleva su propia normal."""
    for part in split_by_grid(piece, piece.bounds, cell):
        verts, idx = triangulate(part)
        if not len(idx):
            continue
        pos = np.column_stack([verts, eave + profile(verts)])[idx]
        tri = pos.reshape(-1, 3, 3)
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        normal /= np.maximum(1e-9, np.linalg.norm(normal, axis=1, keepdims=True))
        mesh.add(pos, np.repeat(normal, 3, axis=0), np.arange(len(pos)), uv_fn(verts[idx]), colour)


def add_roof_gables(mesh: MeshBuilder, poly: Polygon, profile, eave: float, colour, cell: float):
    """Cierra el muro entre el alero y el techo donde este sube sobre el borde (hastiales)."""
    poly = orient(poly, 1.0)
    for ring in [poly.exterior, *poly.interiors]:
        xy = np.asarray(ring.segmentize(cell).coords)
        rise = profile(xy)
        for k in range(len(xy) - 1):
            if rise[k] < 0.03 and rise[k + 1] < 0.03:
                continue
            p0, p1 = xy[k], xy[k + 1]
            length = float(np.linalg.norm(p1 - p0))
            if length < 1e-4:
                continue
            normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
            mesh.add(
                [[p0[0], p0[1], eave], [p1[0], p1[1], eave], [p1[0], p1[1], eave + rise[k + 1]], [p0[0], p0[1], eave + rise[k]]],
                normal,
                [0, 1, 2, 0, 2, 3],
                np.full((4, 2), 0.004),  # zona de muro liso de la textura
                colour,
            )


# --------------------------------------------------------------------- calles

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


