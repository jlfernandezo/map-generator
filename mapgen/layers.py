"""Construcción de las capas del modelo: terreno, edificios, calles, agua y árboles."""

from __future__ import annotations

import math
import zlib

import mapbox_earcut as earcut
import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from .gltf import MeshBuilder
from . import roofs
from .osm import Feature, parse_length
from .terrain import HeightField
from .textures import FACADE_BAYS, FACADE_FLOORS

UP = np.array([0.0, 0.0, 1.0], dtype=np.float32)


# ---------------------------------------------------------------- utilidades


def robust_union(geoms: list):
    """Unión que no se cae con geometría casi degenerada (bordes que se tocan a una fracción de milímetro).

    Si GEOS la rechaza, se repite con las coordenadas llevadas a una grilla de 1 mm, y si aun así falla,
    sumando de a una y dejando fuera la pieza que no se puede unir.
    """
    try:
        return unary_union(geoms)
    except shapely.errors.GEOSException:
        pass
    snapped = [g for g in (shapely.make_valid(shapely.set_precision(g, 0.001)) for g in geoms) if not g.is_empty]
    try:
        return unary_union(snapped)
    except shapely.errors.GEOSException:
        pass
    total = Polygon()
    for g in snapped:
        try:
            total = total.union(g)
        except shapely.errors.GEOSException:
            continue
    return total


def polygons_of(geom, min_area=0.05) -> list[Polygon]:
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area > min_area else []
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(polygons_of(g, min_area))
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


def split_by_grid(geom, bounds: tuple[float, float, float, float], cell: float, *, street: bool = False) -> list[Polygon]:
    """Corta una geometría en piezas de a lo más ``cell`` metros de lado."""
    pieces: list[Polygon] = []

    def recurse(g, x0, y0, x1, y1):
        try:
            parent = g
            g = shapely.clip_by_rect(parent, x0, y0, x1, y1)
            if street and not g.is_valid:
                # A dirty ring may invert a later child tile. Reclip the
                # original parent before descending, never repair the inverse.
                g = parent.intersection(shapely.box(x0, y0, x1, y1))
        except shapely.errors.GEOSException:
            # Una astilla degenerada hace fallar el recorte rápido: se repara y se corta con el método general.
            try:
                g = shapely.make_valid(parent).intersection(shapely.box(x0, y0, x1, y1))
            except shapely.errors.GEOSException:
                return
        if g.is_empty:
            return
        w, h = x1 - x0, y1 - y0
        if w <= cell * 1.001 and h <= cell * 1.001:
            pieces.extend(polygons_of(g, 1e-8 if street else .05))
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


def _lattice(ix: np.ndarray, iy: np.ndarray, salt: int) -> np.ndarray:
    """Valor pseudoaleatorio en [0, 1) para cada nudo entero de la grilla: el mismo en cualquier corrida y baldosa."""
    h = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + salt * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / float(0x1000000)


def border_points(line, spacing: float, threshold: float, scale: float = 14.0, salt: int = 21) -> np.ndarray:
    """Puntos cada ``spacing`` metros a lo largo de ``line``, solo donde el ruido del mundo pasa ``threshold``:
    tramos plantados y tramos vacíos, como los grupos de arbustos en el borde de un parque."""
    pts = []
    for g in getattr(line, "geoms", [line]):
        if g.is_empty or g.length < spacing:
            continue
        pts += [g.interpolate(d).coords[0] for d in np.arange(spacing / 2, g.length, spacing)]
    if not pts:
        return np.zeros((0, 2))
    xy = np.asarray(pts, dtype=np.float64)
    return xy[world_noise(xy[:, 0], xy[:, 1], scale, salt) > threshold]


def world_noise(x, y, scale: float, salt: int = 0) -> np.ndarray:
    """Ruido suave en [-1, 1] según la posición en el mundo, de grano ``scale`` metros. No tiene costuras entre partes."""
    gx, gy = np.asarray(x, dtype=np.float64) / scale, np.asarray(y, dtype=np.float64) / scale
    x0, y0 = np.floor(gx), np.floor(gy)
    fx, fy = gx - x0, gy - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = _lattice(x0, y0, salt), _lattice(x0 + 1, y0, salt)
    c, d = _lattice(x0, y0 + 1, salt), _lattice(x0 + 1, y0 + 1, salt)
    return (a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy) * 2.0 - 1.0


# Suelo -> (cuánto cambia el brillo de un lugar a otro, cuánto se seca o amarillea)
GROUND_VARIATION = {
    "grass": (0.13, 0.16), "forest": (0.12, 0.08), "scrub": (0.12, 0.1), "farmland": (0.1, 0.12),
    "dirt": (0.1, 0.0), "sand": (0.06, 0.0), "rock": (0.09, 0.0), "gravel": (0.08, 0.0),
    "paved": (0.12, 0.0), "concrete": (0.11, 0.0), "snow": (0.03, 0.0),
}  # fmt: skip


def ground_variation(x, y, kind: str) -> np.ndarray:
    """Color por vértice que rompe la repetición de un suelo: manchas más claras y oscuras, y pasto más seco a ratos.

    La textura se repite cada pocos metros; esto cambia a escala de decenas de metros, como el pasto pisado,
    la sombra de un árbol que ya no está o el pavimento más gastado."""
    bright, dry = GROUND_VARIATION.get(kind, (0.06, 0.0))
    light = 0.2 * world_noise(x, y, 3.5, 4) + 0.5 * world_noise(x, y, 9.0, 1) + 0.3 * world_noise(x, y, 31.0, 2)
    out = np.repeat((1.0 + bright * light)[:, None], 3, axis=1)
    if dry:
        parched = np.clip(world_noise(x, y, 23.0, 3) * 1.6 - 0.2, 0.0, 1.0) * dry
        out *= np.column_stack([1.0 + 0.6 * parched, 1.0 - 0.15 * parched, 1.0 - 0.6 * parched])
    return np.clip(out, 0.0, 1.0).astype(np.float32) / max(1.0, 1.0 + bright)


# Luz y sombra del suelo leídas en la imagen satelital (ver ``mapgen.ground.SatShade``): la pone ``scene`` mientras
# arma el suelo de un mapa y la quita al terminar.
GROUND_SHADE = None


def _vary(colour, points: np.ndarray, kind: str | None):
    if kind is None:
        return colour
    base = np.ones(3, dtype=np.float32) if colour is None else np.asarray(colour, dtype=np.float32)
    out = ground_variation(points[:, 0], points[:, 1], kind) * base
    if GROUND_SHADE is not None:
        shade = GROUND_SHADE(points[:, 0], points[:, 1], kind)
        if shade is not None:
            out = np.clip(out * shade, 0.0, 1.0).astype(np.float32)
    return out


def build_terrain(hf: HeightField, chunk: Chunk, i0: int, i1: int, j0: int, j1: int, colour=None, kind: str | None = None, quays=None,
                  portals=None) -> MeshBuilder:  # fmt: skip
    """Malla del terreno para las celdas [i0, i1] x [j0, j1] de la grilla.

    Con ``quays`` (ver ``mapgen.quays``), las celdas que cruza un muelle se recortan en la orilla: tierra plana a la
    altura del borde y, del lado del agua, el fondo bajo el muro. Con ``portals`` (ver ``mapgen.portals``), las celdas
    sobre la zanja de una boca de túnel quedan con un hoyo: lo de alrededor sigue el terreno, como el resto."""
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
    idx = np.stack([a, b, c, a, c, d], axis=1)
    cut = None
    if quays is not None:
        cut = quays.cells[j0:j1, i0:i1].ravel()
        idx = idx[~cut]
    holed = None
    if portals is not None:
        holed = portals.cells[j0:j1, i0:i1].ravel()
        if cut is not None:
            holed = holed & ~cut
        idx = idx[~np.repeat(holed, 1)] if cut is None else _drop_cells(idx, cut, holed)
    mesh = MeshBuilder()
    mesh.add(
        np.stack([gx, gy, gz], axis=-1).reshape(-1, 3),
        nrm.reshape(-1, 3),
        idx.ravel(),
        chunk.uv(gx.ravel(), gy.ravel()),
        _vary(colour, np.column_stack([gx.ravel(), gy.ravel()]), kind),
    )
    if cut is not None and cut.any():
        from .quays import FLOOR_BELOW, cut_cell_pieces

        for flat in np.nonzero(cut)[0]:
            ci, cj = i0 + int(flat % (w - 1)), j0 + int(flat // (w - 1))
            dry, wet = cut_cell_pieces(quays, ci, cj)
            for pieces, sample, drop in ((dry, quays.top.sample, 0.0), (wet, quays.below.sample, FLOOR_BELOW)):
                for poly in pieces:
                    verts, tri = triangulate(poly)
                    if not len(tri):
                        continue
                    z = sample(verts[:, 0], verts[:, 1]) - drop
                    mesh.add(np.column_stack([verts, z]), UP, tri, chunk.uv(verts[:, 0], verts[:, 1]), _vary(colour, verts, kind))
    if holed is not None and holed.any():
        from .portals import cut_pieces

        for flat in np.nonzero(holed)[0]:
            ci, cj = i0 + int(flat % (w - 1)), j0 + int(flat // (w - 1))
            for poly in cut_pieces(portals, hf, ci, cj):
                verts, tri = triangulate(poly)
                if len(tri):
                    z = hf.sample(verts[:, 0], verts[:, 1])
                    mesh.add(np.column_stack([verts, z]), UP, tri, chunk.uv(verts[:, 0], verts[:, 1]), _vary(colour, verts, kind))
    return mesh


def _drop_cells(idx: np.ndarray, cut: np.ndarray, holed: np.ndarray) -> np.ndarray:
    """``idx`` ya no tiene las celdas ``cut``: le saca también las ``holed`` (contadas sobre todas las celdas)."""
    keep = ~holed[~cut]
    return idx[keep]


class FlatField:
    """Superficie plana a una altura: para apoyar con ``drape`` algo que no sigue el terreno (la plataforma de un muelle)."""

    def __init__(self, z: float):
        self.z = float(z)

    def sample(self, x, y) -> np.ndarray:
        return np.full(np.broadcast(np.asarray(x), np.asarray(y)).shape, self.z)


def _surface_parts(piece, hf, conform):
    """En los taludes compartir los dos planos de cada celda con el terreno."""
    if conform is None:
        yield piece
        return
    x0, y0, x1, y1 = piece.bounds
    i0 = max(0, math.floor((x0 - hf.x0) / hf.dx))
    j0 = max(0, math.floor((y0 - hf.y0) / hf.dy))
    i1 = min(hf.nx - 1, math.ceil((x1 - hf.x0) / hf.dx))
    j1 = min(hf.ny - 1, math.ceil((y1 - hf.y0) / hf.dy))
    if not conform[j0:j1 + 1, i0:i1 + 1].any():
        yield piece
        return
    # Evitar cortes cuando la calzada ya es prácticamente plana.
    grid = hf.heights[j0:j1 + 1, i0:i1 + 1]
    if min(grid.shape) < 2:
        yield piece
        return
    v, u = np.indices(grid.shape)
    plane = grid[0, 0] + (grid[0, 1] - grid[0, 0]) * u + (grid[1, 0] - grid[0, 0]) * v
    if np.ptp(grid - plane) <= 0.025:
        yield piece
        return
    triangles = []
    for j in range(j0, j1):
        y = hf.y0 + j * hf.dy
        for i in range(i0, i1):
            x = hf.x0 + i * hf.dx
            xx, yy = hf.x0 + (i + 1) * hf.dx, hf.y0 + (j + 1) * hf.dy
            triangles.extend([[(x, y), (xx, y), (xx, yy)], [(x, y), (xx, yy), (x, yy)]])
    if not piece.is_valid:
        piece = shapely.make_valid(piece)
    for cut in shapely.intersection(shapely.polygons(triangles), piece):
        yield from polygons_of(cut, min_area=1e-8)


def drape(mesh: MeshBuilder, geom, hf: HeightField, bounds, cell: float, offset: float, uv_scale: float, color=None,
          kind: str | None = None, conform=None, street=False):
    """Apoya polígonos sobre el terreno, cortados para seguir su relieve. Con ``kind``, el color varía como ese suelo."""
    for tile in split_by_grid(geom, bounds, cell, street=street):
        for piece in _surface_parts(tile, hf, conform):
            verts, idx = triangulate(piece)
            if not len(idx):
                continue
            z = hf.sample(verts[:, 0], verts[:, 1]) + offset
            mesh.add(np.column_stack([verts, z]), UP, idx, verts / uv_scale, _vary(color, verts, kind))


def drape_soft(mesh: MeshBuilder, geom, hf: HeightField, bounds, cell: float, offset: float, uv_scale: float, color=None, kind: str | None = None,
               width: float = 1.6, avoid=None, alpha: float = 1.0) -> None:  # fmt: skip
    """Franja alrededor de ``geom`` que se desvanece hacia afuera en ``width`` metros (opacidad por vértice: el material va
    con ``Material.blend``). El ancho y la opacidad cambian con un ruido del mundo: un suelo natural se ralea, no se corta.

    ``avoid``: lo que la franja no puede pisar. Con ``alpha`` < 1 también va ``geom``, con esa opacidad."""
    if geom is None or geom.is_empty or width <= 0:
        return
    # En manchas angostas, el ancho del fundido es del orden de la propia
    # mancha. Interpolar directamente entre el núcleo y el borde transparente.
    sparse = alpha < 1 and geom.area < width * geom.length
    spacing = 2.8 if sparse else 1.2
    if isinstance(hf, FlatField) or (isinstance(hf, HeightField) and np.ptp(hf.heights) < 0.01):
        # El núcleo de opacidad uniforme no necesita cortes para seguir la altura.
        cell *= 2.0
    shape = shapely.segmentize(geom.simplify(0.2) if sparse else geom, spacing)
    shapely.prepare(shape)
    inner = shape
    zones = [(shape, True)] if alpha < 1.0 else []
    for reach in ((width,) if sparse else (0.35 * width, width)):
        outer = shapely.segmentize(shape.buffer(reach, quad_segs=2).simplify(0.17 if sparse else 0.04), spacing)
        zones.append((outer.difference(inner), False))
        inner = outer
    for zone, core in zones:
        if avoid is not None and not avoid.is_empty:
            zone = zone.difference(avoid)
        # split_by_grid ya recorta y repara las astillas degeneradas en el borde.
        for piece in split_by_grid(zone, bounds, cell):
            # Delaunay y no ``triangulate``: sus abanicos largos y finos se verían como cortes en el degradado.
            verts = shapely.get_coordinates([shapely.orient_polygons(t) for t in shapely.constrained_delaunay_triangles(shapely.segmentize(piece, spacing)).geoms]).reshape(-1, 4, 2)[:, :3].reshape(-1, 2)
            if not len(verts):
                continue
            idx = np.arange(len(verts))
            away = np.zeros(len(verts)) if core else np.minimum(shapely.distance(shapely.points(verts), shape) / (0.92 * width), 1.0)  # 0,92: una esquina redondeada es una cuerda
            ragged = 0.65 * world_noise(verts[:, 0], verts[:, 1], 1.7, 171) + 0.35 * world_noise(verts[:, 0], verts[:, 1], 6.5, 172)
            # Opaca en el borde y cero afuera; entre medio, rala a ratos y tupida a ratos.
            fade = np.interp(away, [0.0, 0.35, 1.0], [1.0, 0.5, 0.0]) + np.clip(4.0 * away * (1.0 - away), 0.0, 1.0) * 0.9 * ragged
            opacity = alpha * np.where(away < 0.01, 1.0, np.where(away > 0.99, 0.0, np.clip(fade, 0.0, 1.0)))
            tone = _vary(color, verts, kind)
            tone = np.ones(3, dtype=np.float32) if tone is None else np.asarray(tone, dtype=np.float32)
            z = hf.sample(verts[:, 0], verts[:, 1]) + offset
            mesh.add(np.column_stack([verts, z]), UP, idx, verts / uv_scale, np.column_stack([np.broadcast_to(tone, (len(verts), 3)), opacity]))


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


OPEN_ROOFS = {"roof", "carport"}  # techos sin muros (OSM: ``building=roof``): un andén techado, una cochera, una bencinera
ROOF_SLAB = 0.4  # espesor de un techo suelto sin altura mínima en OSM
TRACK_CLEARANCE = 6.0  # altura libre bajo un techo suelto que cubre una vía (pasa el tren con su catenaria)
TRACK_STRIP = 3.0  # m a cada lado del eje de una vía que deben quedar libres de muros


def building_heights(tags: dict, osm_id: int, area: float, over_track: bool = False) -> tuple[float, float]:
    """(altura sobre el suelo, altura mínima) en metros, con valores razonables si OSM no los trae.

    Un techo suelto (``OPEN_ROOFS``) sin altura mínima es una losa delgada arriba, no una caja hasta el suelo; si
    cubre una vía (``over_track``) y OSM no da su altura, queda a ``TRACK_CLEARANCE`` metros como mínimo."""
    min_height = parse_length(tags.get("min_height")) or 0.0
    if not min_height and tags.get("building:min_level"):
        min_height = (parse_length(tags["building:min_level"]) or 0.0) * LEVEL_HEIGHT
    height = parse_length(tags.get("height")) or parse_length(tags.get("building:height"))
    if height is None:
        from . import supermarkets
        if supermarkets.applies(tags, area):
            height = supermarkets.estimated_height(tags, area)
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
    kind = tags.get("building") or tags.get("building:part") or ""
    if kind in OPEN_ROOFS and not min_height and not tags.get("building:min_level"):
        if over_track and not (tags.get("height") or tags.get("building:height")):
            height = max(height, TRACK_CLEARANCE + ROOF_SLAB)
        height = max(height, 2.5)
        return height, height - ROOF_SLAB
    return max(height, min_height + 2.0, 2.5), max(0.0, min_height)


STATION_BUILDINGS = {"train_station", "station", "transportation"}


def is_station(tags: dict) -> bool:
    """Edificio de una estación de tren, metro o tranvía."""
    return (tags.get("building") in STATION_BUILDINGS or tags.get("public_transport") == "station"
            or tags.get("railway") in ("station", "halt"))  # fmt: skip


def split_over_tracks(shape, height: float, min_height: float, tags: dict, strip, raised=None) -> list[tuple]:
    """Separa la parte de un edificio que pisa una vía a nivel: [(forma, altura, altura mínima), ...].

    Un tren no atraviesa muros. Si el edificio cubre la vía (una estación, un terminal o un puente
    habitado sobre la trinchera), esa parte queda en alto, a ``TRACK_CLEARANCE`` sobre el suelo; si el
    edificio es muy bajo para eso, la parte sobre la vía no se pone. El edificio de una estación que pisa
    la vía queda entero en alto: su planta suele cubrir también los andenes entre las vías. Y a la de un
    viaducto (``raised``) se le quita la franja de la vía, que va más alta que lo que OSM dice del edificio. Las partes (``building:part``),
    los techos sueltos y lo que ya está en alto se dejan como vienen."""
    if raised is not None and is_station(tags) and "building:part" not in tags and shape.intersects(raised):
        # Estación de un viaducto: su andén y su techo los pone la vía; la caja no envuelve al tren.
        shape = shape.difference(raised)
        if shape.is_empty:
            return []
    keep = [(shape, height, min_height)]
    if strip is None or shape.is_empty or "building:part" in tags or min_height >= TRACK_CLEARANCE:
        return keep
    if not shape.intersects(strip):
        return keep
    under = shape.intersection(strip)
    if under.area < 2.0:
        return keep
    if is_station(tags):  # el edificio de una estación sobre la vía es una mezzanina: entero en alto
        return [(shape, max(height, TRACK_CLEARANCE + LEVEL_HEIGHT), TRACK_CLEARANCE)]
    out = [(shape.difference(strip), height, min_height)]
    if height >= TRACK_CLEARANCE + LEVEL_HEIGHT:
        out.append((under, height, TRACK_CLEARANCE))
    return [row for row in out if not row[0].is_empty]


RESIDENTIAL_TOWERS = {"apartments", "residential", "dormitory", "house", "terrace", "detached", "semidetached_house"}


def facade_style(tags: dict, height: float) -> str:
    """Estilo de fachada. Una torre de más de 40 m es de oficinas (muro cortina), salvo que OSM diga que es de
    viviendas: un edificio de departamentos alto tiene ventanas y balcones, no vidrio entero (a menos que su
    material sea vidrio)."""
    kind = tags.get("building") or tags.get("building:part") or "yes"
    if kind in INDUSTRIAL:
        return "industrial"
    glass = "glass" in str(tags.get("building:material", "")).lower() or "glass" in str(tags.get("building:facade:material", "")).lower()
    if kind in OFFICE or (height > 40 and (kind not in RESIDENTIAL_TOWERS or glass)):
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


PARTY_TOLERANCE = 0.6  # metros: un muro a esta distancia de otro edificio está pegado a él


def party_wall_test(neighbours: list, own: Polygon | None = None):
    """``blind(p0, p1)``: ¿el muro entre esos dos puntos está pegado a un vecino? None si no hay vecinos.

    Un muro medianero no tiene ventanas: lo que asoma sobre el vecino más bajo es un muro ciego.
    """
    if own is not None:
        # Dos contornos que se montan de verdad no son vecinos pegados sino datos dudosos: ahí no se adivina.
        neighbours = [n for n in neighbours if n.intersection(own).area <= 0.05 * min(n.area, own.area) + 1.0]
    if not neighbours:
        return None
    # Solo la franja a lo largo del contorno del vecino: un muro que cae dentro de él es un dato mal dibujado, no un medianero.
    zone = unary_union([n.boundary.buffer(PARTY_TOLERANCE, join_style="mitre") for n in neighbours])
    shapely.prepare(zone)

    def blind(p0, p1) -> bool:
        seg = LineString([tuple(p0), tuple(p1)])
        if seg.length < 0.5 or not zone.intersects(seg):
            return False
        return seg.intersection(zone).length >= 0.6 * seg.length

    return blind


STREET_REACH = 30.0  # hasta dónde se busca, mirando de frente desde un muro, la calle o la plaza a la que da


def street_front_test(own: Polygon, public, others: list):
    """``back(p0, p1)``: ¿el muro entre esos dos puntos NO da a la calle? None si no se puede decidir.

    Un muro da a la calle si, mirando de frente desde su centro, aparece una calle o una plaza (``public``) a menos
    de ``STREET_REACH`` metros sin otro edificio (``others``) de por medio. Un patio, una medianera retirada o el
    fondo de un sitio no llevan vitrinas. Si ningún muro del edificio ve la calle (datos incompletos), lleva vitrinas
    solo el más cercano a una; sin calle alguna cerca, se deja todo como estaba."""
    if public is None or public.is_empty:
        return None
    ring = np.asarray(orient(own, 1.0).exterior.coords)[:-1]
    if len(ring) < 3:
        return None
    nxt = np.roll(ring, -1, axis=0)
    seg = nxt - ring
    length = np.linalg.norm(seg, axis=1)
    ok = length > 1e-3
    normal = np.zeros_like(seg)
    normal[ok] = np.column_stack([seg[ok, 1], -seg[ok, 0]]) / length[ok, None]
    mid = (ring + nxt) / 2
    start = mid + normal * 0.3
    rays = shapely.linestrings(np.stack([start, mid + normal * STREET_REACH], axis=1))
    blockers = unary_union(others) if others else None
    facing = np.zeros(len(ring), bool)
    for k in np.nonzero(ok)[0]:
        hit = rays[k].intersection(public)
        if hit.is_empty:
            continue
        reach = shapely.line_locate_point(rays[k], shapely.points(shapely.get_coordinates(hit))).min()
        if reach < 1e-3 or blockers is None:
            facing[k] = True
            continue
        clear = shapely.linestrings([start[k], start[k] + normal[k] * reach])
        facing[k] = not clear.intersects(blockers)
    if not facing.any():
        dist = shapely.distance(shapely.points(mid), public)
        dist[~ok] = np.inf
        if not np.isfinite(dist).any() or dist.min() > STREET_REACH:
            return None
        facing[int(np.argmin(dist))] = True
    keys = {(round(float(a[0]), 3), round(float(a[1]), 3), round(float(b[0]), 3), round(float(b[1]), 3)): bool(f)
            for a, b, f in zip(ring, nxt, facing)}

    def back(p0, p1) -> bool:
        key = (round(float(p0[0]), 3), round(float(p0[1]), 3), round(float(p1[0]), 3), round(float(p1[1]), 3))
        return not keys.get(key, False)  # los patios interiores (anillos de adentro) nunca dan a la calle

    return back


def _split_runs(runs: list[list[int]], flags: dict[int, bool]) -> list[list[int]]:
    """Parte cada muro en los tramos que no son medianeros."""
    out = []
    for run in runs:
        piece: list[int] = []
        for i in run:
            if flags.get(i):
                if piece:
                    out.append(piece)
                piece = []
            else:
                piece.append(i)
        if piece:
            out.append(piece)
    return out


def add_blind_wall(mesh: MeshBuilder, p0, p1, base: float, top: float, colour, size: float = 4.0) -> None:
    """Muro ciego entre ``p0`` y ``p1``: la textura va en metros, así calza con el muro de al lado."""
    length = float(np.hypot(p1[0] - p0[0], p1[1] - p0[1]))
    if length < 1e-4:
        return
    normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
    # La u parte de una coordenada del mundo, para que dos muros seguidos no repitan la misma mancha.
    u0 = (abs(p0[0]) * 0.37 + abs(p0[1]) * 0.61) / size
    mesh.add(
        [[p0[0], p0[1], base], [p1[0], p1[1], base], [p1[0], p1[1], top], [p0[0], p0[1], top]],
        normal,
        [0, 1, 2, 0, 2, 3],
        [[u0, -base / size], [u0 + length / size, -base / size], [u0 + length / size, -top / size], [u0, -top / size]],
        colour,
    )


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
    blind=None,
    blind_mesh: MeshBuilder | None = None,
    wall_run=None,
    *, exterior_run=None,
) -> int:
    """Muros con ventanas repartidas por módulo. Con ``blind`` y ``blind_mesh``, los medianeros van ciegos aparte.

    Devuelve cuántos tramos de muro quedaron ciegos."""
    floors = max(1, round((top - ref) / level_height))
    blinded = 0
    u_shift = int(_hash01(osm_id, 1) * FACADE_BAYS)
    v_shift = int(_hash01(osm_id, 2) * FACADE_FLOORS)
    v_top = v_shift / FACADE_FLOORS
    v_per_m = floors / max(0.1, top - ref) / FACADE_FLOORS
    v_base = v_top + (top - base) * v_per_m
    poly = orient(poly, 1.0)
    for index, line in enumerate([poly.exterior, *poly.interiors]):
        ring = np.asarray(line.coords)[:-1]
        if len(ring) < 3:
            continue
        nxt = np.roll(ring, -1, axis=0)
        lengths = np.linalg.norm(nxt - ring, axis=1)
        runs = _wall_runs(ring)
        if blind is not None and blind_mesh is not None:
            flags = {i: bool(blind(ring[i], nxt[i])) for i in range(len(ring))}
            for i, flag in flags.items():
                if flag:
                    add_blind_wall(blind_mesh, ring[i], nxt[i], base, top, colour)
                    blinded += 1
            runs = _split_runs(runs, flags)
        for run in runs:
            if wall_run and wall_run(ring[run + [(run[-1] + 1) % len(ring)]], index != 0):
                continue
            total = float(lengths[run].sum())
            if total < 0.05:
                continue
            if style in ("industrial", "retail"):
                u0, u_per_m = 0.0, 1.0 / bay_width / FACADE_BAYS
            elif total >= 2.4:
                bays = max(1, round(total / bay_width))
                if exterior_run is not None and index == 0:
                    bays = exterior_run(np.vstack((ring[run], nxt[run[-1]])), total, bays)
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
    return blinded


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
    "half-hipped": "half-hipped", "half_hipped": "half-hipped", "mansard": "mansard", "gambrel": "gambrel", "saltbox": "saltbox", "onion": "onion",
    "cone": "pyramidal", "round": "round", "skillion": "skillion", "gabled": "gabled", "hipped": "hipped",
    "pyramidal": "pyramidal", "dome": "dome", "onion": "onion",
}  # fmt: skip


GENERIC_KINDS = {"yes", "residential", "", "building"}
HOUSE_KINDS = ("house", "detached", "semidetached_house", "bungalow", "terrace", "farm", "cabin", "hut")
TILE_PITCH = 30.0  # grados: pendiente normal de un techo a dos o cuatro aguas


def looks_like_house(tags: dict, poly: Polygon, height: float, urban: bool, tiled_roof_seen: bool) -> bool:
    """¿Edificio sin tipo que por tamaño es una casa? En ciudad solo si desde arriba se ve techo de tejas."""
    kind = tags.get("building") or tags.get("building:part") or ""
    if kind not in GENERIC_KINDS or "building:part" in tags:
        return False
    if any(tags.get(k) for k in ("shop", "office", "amenity", "man_made", "aeroway", "railway", "power", "tower:type")):
        return False
    if not 25.0 <= poly.area <= 320.0 or height > 10.5:
        return False
    return tiled_roof_seen or not urban


def _elongation(poly: Polygon) -> float:
    _, _, _, half_long, half_short = _rectangle_axes(poly)
    return half_long / max(half_short, 1e-6)


def roof_shape(tags: dict, defaults: dict, poly: Polygon, height: float, assume_house: bool = False) -> str:
    """Forma del techo: la etiqueta ``roof:shape`` manda; si falta, la regla por tipo de edificio.

    ``assume_house``: el edificio no dice qué es (``building=yes``) pero por tamaño y contexto es una casa.
    """
    tagged = tags.get("roof:shape")
    if tagged:
        return ROOF_ALIASES.get(tagged, "flat")
    kind = tags.get("building") or tags.get("building:part") or ""
    shape = defaults.get(kind)
    if tags.get("amenity") == "place_of_worship" and not shape:
        shape = defaults.get("church")
    if not shape and assume_house and kind in GENERIC_KINDS:
        shape = defaults.get("house")
        if shape == "hipped" and _elongation(poly) > 1.6:
            shape = "gabled"  # una casa larga y angosta casi siempre es a dos aguas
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


def _simple_plan(poly: Polygon) -> bool:
    """Planta que llena bien su rectángulo envolvente: ahí un techo de planos rectos queda bien."""
    return poly.area / max(1.0, poly.minimum_rotated_rectangle.area) >= 0.6


def roof_profile(poly: Polygon, shape: str, tags: dict, height: float, pitch: float = TILE_PITCH):
    """(alto del techo, función xy -> alto sobre el alero). El alero queda en ``tope - alto``."""
    centre, long_axis, short_axis, half_long, half_short = roofs.axes(poly, tags, shape)  # respeta roof:direction/orientation
    rise = parse_length(tags.get("roof:height"))
    if rise is None and tags.get("roof:levels"):
        rise = (parse_length(tags["roof:levels"]) or 0) * LEVEL_HEIGHT
    if rise is None:
        angle = parse_length(tags.get("roof:angle"))
        if shape == "onion":
            rise = half_short * 1.6
        elif shape == "dome":
            rise = half_short
        elif shape == "pyramidal":
            rise = half_short * (math.tan(math.radians(angle)) if angle and 5 <= angle <= 75 else 0.9)
        elif shape == "skillion":
            rise = 2 * half_short * math.tan(math.radians(angle)) if angle and 2 <= angle <= 60 else half_short * 0.35
        elif shape in roofs.PLANE_SHAPES and not (angle and 5 <= angle <= 70):
            rise = roofs.default_rise(shape, half_short, pitch)
        else:
            rise = half_short * math.tan(math.radians(angle if angle and 5 <= angle <= 70 else pitch))
        rise = min(rise, 0.45 * height, 9.0 if shape not in ("dome", "onion") else 30.0)
    rise = float(min(max(rise, 0.3), height - 1.5)) if height > 2.0 else 0.0
    boundary = poly.boundary
    inradius = max(0.5, float(shapely.distance(poly.representative_point(), boundary)), half_short * 0.5)
    simple = _simple_plan(poly)

    def across(xy: np.ndarray) -> np.ndarray:
        return (np.asarray(xy) - centre) @ short_axis / max(half_short, 1e-6)  # -1..1 de un lado al otro

    def along(xy: np.ndarray) -> np.ndarray:
        return (np.asarray(xy) - centre) @ long_axis / max(half_long, 1e-6)  # -1..1 de punta a punta

    def inward(xy: np.ndarray) -> np.ndarray:
        d = shapely.distance(shapely.points(np.asarray(xy)), boundary)
        return np.clip(d / inradius, 0.0, 1.0)

    # Las aguas planas siguen bajando fuera de la planta (hasta -1): así el alero continúa la pendiente.
    if shape in roofs.PLANE_SHAPES and simple:  # mansarda, holandés, media agua...: mínimo de varios planos
        fn = roofs.plane_profile(shape, poly, tags, rise)
    elif shape in roofs.PLANE_SHAPES:  # planta irregular: se aproxima con el de dos o cuatro aguas
        fn = lambda xy: rise * (inward(xy) if shape == "mansard" else np.clip(1.0 - np.abs(across(xy)), -1.0, 1.0))
    elif shape == "gabled":
        fn = lambda xy: rise * np.clip(1.0 - np.abs(across(xy)), -1.0, 1.0)
    elif shape == "round":
        fn = lambda xy: rise * np.sqrt(np.clip(1.0 - across(xy) ** 2, 0.0, 1.0))
    elif shape == "skillion":
        fn = lambda xy: rise * np.clip((across(xy) + 1.0) / 2.0, -1.0, 1.5)
    elif shape == "onion":
        # Bulbo: sube casi vertical desde el borde, se redondea y termina en punta.
        fn = lambda xy: rise * (0.72 * np.sqrt(np.clip(1.0 - (1.0 - inward(xy)) ** 2, 0.0, 1.0)) + 0.28 * inward(xy) ** 4)
    elif shape == "dome":
        fn = lambda xy: rise * np.sqrt(np.clip(1.0 - (1.0 - inward(xy)) ** 2, 0.0, 1.0))
    elif shape == "hipped" and simple:
        # Cuatro aguas sobre el rectángulo envolvente: sube con la distancia al lado más cercano.
        ratio = half_long / max(half_short, 1e-6)
        fn = lambda xy: rise * np.clip(np.minimum(1.0 - np.abs(across(xy)), ratio * (1.0 - np.abs(along(xy)))), -1.0, 1.0)
    elif shape == "pyramidal" and simple:
        fn = lambda xy: rise * np.clip(np.minimum(1.0 - np.abs(across(xy)), 1.0 - np.abs(along(xy))), -1.0, 1.0)
    elif shape in ("hipped", "pyramidal"):
        fn = lambda xy: rise * inward(xy)
    else:
        return 0.0, lambda xy: np.zeros(len(xy))
    return rise, fn


def roof_faces(poly: Polygon, shape: str, tags: dict | None = None) -> list[Polygon] | None:
    """Zonas del plano donde el techo es un solo plano recto (aguas), o ``None`` si la forma es curva.

    Con ellas el techo sale exacto y con muy pocos triángulos: cada agua es la planta recortada a su zona.
    """
    if shape in roofs.PLANE_SHAPES:
        return roofs.plane_faces(shape, poly, tags) if _simple_plan(poly) else None
    if shape not in ("gabled", "skillion", "hipped", "pyramidal"):
        return None
    if shape in ("hipped", "pyramidal") and not _simple_plan(poly):
        return None
    centre, long_axis, short_axis, a, b = roofs.axes(poly, tags, shape)
    if a < 0.2 or b < 0.2:
        return None
    m = 2.0  # margen: las zonas cubren un poco más que el rectángulo

    def world(points) -> Polygon:
        return Polygon([centre + u * long_axis + v * short_axis for u, v in points])

    if shape == "skillion":
        return [world([(-a - m, -b - m), (a + m, -b - m), (a + m, b + m), (-a - m, b + m)])]
    if shape == "gabled":
        return [world([(-a - m, 0), (a + m, 0), (a + m, b + m), (-a - m, b + m)]), world([(-a - m, -b - m), (a + m, -b - m), (a + m, 0), (-a - m, 0)])]
    r = max(0.0, a - b) if shape == "hipped" else 0.0  # media cumbrera
    if shape == "pyramidal":
        # Las limatesas van a las esquinas del rectángulo; el margen las prolonga en la misma dirección.
        k = 1.0 + m / max(a, b)
        corners = [(-a * k, -b * k), (a * k, -b * k), (a * k, b * k), (-a * k, b * k)]
        return [world([corners[i], corners[(i + 1) % 4], (0.0, 0.0)]) for i in range(4)]
    return [
        world([(-a - m, b + m), (-r, 0), (r, 0), (a + m, b + m)]),
        world([(a + m, -b - m), (r, 0), (-r, 0), (-a - m, -b - m)]),
        world([(-a - m, -b - m), (-r, 0), (-a - m, b + m)]),
        world([(a + m, b + m), (r, 0), (a + m, -b - m)]),
    ]


ROOF_WEAR_CELL = 7.0  # metros: con esta grilla el color del techo cambia de un lugar a otro
FLAT_ROOF_CELL = 2.5  # en uno plano el agua se empoza y deja manchas de pocos metros: grilla más fina


def roof_wear(xy: np.ndarray, rise: np.ndarray | None = None, edge: np.ndarray | None = None) -> np.ndarray:
    """Factor de color por vértice de un techo: manchas y desgaste que cambian a escala de metros, más oscuro
    junto al alero (agua, musgo) en uno inclinado (``rise``: alto sobre el alero) y junto al pretil en uno plano
    (``edge``: distancia al borde)."""
    x, y = xy[:, 0], xy[:, 1]
    light = 0.55 * world_noise(x, y, 9.0, 11) + 0.45 * world_noise(x, y, 26.0, 12)
    stain = np.clip(world_noise(x, y, 14.0, 13) * 1.8 - 0.5, 0.0, 1.0)
    f = (1.0 + 0.16 * light) * (1.0 - 0.2 * stain)
    if rise is not None:
        f = f * (0.86 + 0.14 * np.clip(np.asarray(rise) / 1.2, 0.0, 1.0))
    if edge is not None:
        # Charcos que se secan y dejan su marca, y la mugre que el viento arrincona contra el pretil: pareja no es.
        pond = np.clip(0.7 * world_noise(x, y, 6.5, 14) + 0.3 * world_noise(x, y, 3.0, 15) - 0.05, 0.0, 0.5) * 2.0
        reach = 1.2 + 0.8 * world_noise(x, y, 5.0, 16)
        f = f * (1.0 - 0.3 * pond) * (0.68 + 0.32 * np.clip(np.asarray(edge) / np.maximum(reach, 0.4), 0.0, 1.0))
    return np.clip(f, 0.0, 1.2).astype(np.float32)


def _wear_colours(colour, xy, rise=None, edge=None):
    if colour is None:
        return None
    base = np.asarray(colour, dtype=np.float32).reshape(-1)[:3]
    wear = roof_wear(xy, rise, edge)
    dirt = np.clip(1.0 - wear, 0.0, 0.5)[:, None] * np.array([0.0, 0.08, 0.28], dtype=np.float32)  # la mugre es parda, no gris
    return np.clip(wear[:, None] * (1.0 - dirt) * base[None, :], 0.0, 1.0)


STEEP_ROOF_NZ = 0.55  # una cara más empinada que esto (unos 57°) es fachada, no techo


def add_shaped_roof(mesh: MeshBuilder, piece: Polygon, profile, eave: float, uv_fn, colour, cell: float, faces: list | None = None,
                    wear: bool = False, steep=None) -> int:  # fmt: skip
    """Techo con pendiente sobre ``piece``; cada cara lleva su propia normal.

    Con ``faces`` (ver ``roof_faces``) cada agua es un plano exacto; sin ellas, la forma se aproxima cortando en celdas.
    Con ``wear`` las aguas se cortan además en una grilla gruesa para que el color cambie a lo largo del techo.
    Con ``steep`` = (malla, color, ancho de módulo, alto de piso), las caras casi verticales (la punta inclinada de una
    torre de vidrio, una mansarda muy alta) van con la fachada del edificio y no con el material del techo.
    Devuelve cuántas caras se fueron a la fachada."""
    walled = 0
    parts: list[Polygon] = []
    if faces:
        try:
            for face in faces:
                parts.extend(polygons_of(piece.intersection(face)))
        except shapely.errors.GEOSException:
            parts = []
        # Si el recorte perdió superficie (geometría rara), se vuelve al método general.
        if abs(sum(p.area for p in parts) - piece.area) > 0.02 * piece.area + 0.05:
            parts = []
    if not parts:
        parts = split_by_grid(piece, piece.bounds, cell)
    elif wear and colour is not None:
        parts = [g for part in parts for g in split_by_grid(part, part.bounds, ROOF_WEAR_CELL)]
    for part in parts:
        verts, idx = triangulate(part)
        if not len(idx):
            continue
        rise = profile(verts)
        pos = np.column_stack([verts, eave + rise])[idx]
        tri = pos.reshape(-1, 3, 3)
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        normal /= np.maximum(1e-9, np.linalg.norm(normal, axis=1, keepdims=True))
        if steep is not None and float(np.mean(np.abs(normal[:, 2]))) < STEEP_ROOF_NZ:
            wall_mesh, wall_colour, bay_width, level_height = steep
            horiz = normal[:, :2]
            along = np.stack([-horiz[:, 1], horiz[:, 0]], axis=1)
            along /= np.maximum(1e-9, np.linalg.norm(along, axis=1, keepdims=True))
            along = np.repeat(along, 3, axis=0)
            u = np.sum(pos[:, :2] * along, axis=1) / (bay_width * FACADE_BAYS)
            v = -pos[:, 2] / (level_height * FACADE_FLOORS)
            wall_mesh.add(pos, np.repeat(normal, 3, axis=0), np.arange(len(pos)), np.column_stack([u, v]), wall_colour)
            walled += 1
            continue
        tone = _wear_colours(colour, verts[idx], rise[idx]) if wear else colour
        mesh.add(pos, np.repeat(normal, 3, axis=0), np.arange(len(pos)), uv_fn(verts[idx]), tone)
    return walled


def add_flat_roof(mesh: MeshBuilder, piece: Polygon, z: float, uv_fn, colour, outline: Polygon | None = None, wear: bool = True) -> None:
    """Techo plano con color por vértice: manchas a lo largo del techo y una franja más sucia junto al pretil
    (``outline``: la planta entera, para medir la distancia al borde)."""
    if not wear or colour is None:
        verts, idx = triangulate(piece)
        if len(idx):
            mesh.add(np.column_stack([verts, np.full(len(verts), z)]), UP, idx, uv_fn(verts), colour)
        return
    edge_line = (outline if outline is not None else piece).boundary
    rim = piece.difference(piece.buffer(-1.0)) if piece.area > 8.0 else piece
    inner = piece.difference(rim) if rim is not piece else Polygon()
    for part in [*polygons_of(rim), *[g for p in polygons_of(inner) for g in split_by_grid(p, p.bounds, FLAT_ROOF_CELL)]]:
        verts, idx = triangulate(part)
        if not len(idx):
            continue
        edge = shapely.distance(shapely.points(verts), edge_line)
        mesh.add(np.column_stack([verts, np.full(len(verts), z)]), UP, idx, uv_fn(verts), _wear_colours(colour, verts, edge=edge))


def _ring_marks(ring, faces: list | None, cell: float) -> np.ndarray:
    """Puntos del anillo donde puede cambiar la pendiente del techo: vértices y cruces con el borde de cada agua."""
    if not faces:
        return np.asarray(ring.segmentize(cell).coords)
    marks = [0.0, ring.length]
    for face in faces:
        try:
            hits = ring.intersection(face.boundary)
        except shapely.errors.GEOSException:
            continue
        for geom in getattr(hits, "geoms", [hits]):
            marks += [float(ring.project(shapely.Point(c))) for c in geom.coords] if not geom.is_empty and geom.geom_type in ("Point", "LineString") else []
    marks += [float(ring.project(shapely.Point(c))) for c in ring.coords[:-1]]
    marks = sorted(set(round(v, 3) for v in marks))
    return np.array([ring.interpolate(d).coords[0] for d in marks])


def add_eaves(trim: MeshBuilder, poly: Polygon, outer: Polygon, profile, eave: float, trim_colour, faces: list | None, fascia: float = 0.18) -> None:
    """Alero: la parte del techo que sobresale (``outer`` menos ``poly``), su tapa de abajo y la tabla del borde.

    El techo mismo se dibuja sobre ``outer``; aquí va lo que se ve desde la calle: el plafón y la tapa frontal."""
    under = outer.difference(poly)
    for part in polygons_of(under):
        verts, idx = triangulate(part)
        if not len(idx):
            continue
        z = eave + profile(verts) - 0.03
        tri = idx.reshape(-1, 3)[:, ::-1].ravel()  # mira hacia abajo
        trim.add(np.column_stack([verts, z]), -UP, tri, np.full((len(verts), 2), 0.004), trim_colour)
    outer = orient(outer, 1.0)
    for ring in [outer.exterior, *outer.interiors]:
        xy = _ring_marks(ring, faces, 1.0)
        top = eave + profile(xy)
        for k in range(len(xy) - 1):
            p0, p1 = xy[k], xy[k + 1]
            length = float(np.linalg.norm(p1 - p0))
            if length < 1e-4:
                continue
            normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
            trim.add([[p0[0], p0[1], top[k] - fascia], [p1[0], p1[1], top[k + 1] - fascia], [p1[0], p1[1], top[k + 1] + 0.02], [p0[0], p0[1], top[k] + 0.02]],
                     normal, [0, 1, 2, 0, 2, 3], np.full((4, 2), 0.004), trim_colour)  # fmt: skip


def ridge_lines(piece: Polygon, faces: list | None) -> list[LineString]:
    """Cumbreras y limatesas: donde se juntan dos aguas, dentro del techo."""
    if not faces or len(faces) < 2:
        return []
    out = []
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            try:
                seam = faces[i].boundary.intersection(faces[j].boundary).intersection(piece.buffer(-0.05))
            except shapely.errors.GEOSException:
                continue
            for g in getattr(seam, "geoms", [seam]):
                if g.geom_type == "LineString" and g.length > 0.3:
                    out.append(g)
    return out


def add_ridges(mesh: MeshBuilder, lines: list, profile, eave: float, uv, colour, width: float = 0.28, height: float = 0.09) -> None:
    """Caballetes sobre cumbreras y limatesas: un lomo de dos caras inclinadas que sigue la línea."""
    for line in lines:
        c = np.asarray(line.coords)
        for a, b in zip(c[:-1], c[1:]):
            d = b - a
            n = float(np.linalg.norm(d))
            if n < 0.2:
                continue
            side = np.array([-d[1], d[0]]) / n * width / 2
            za, zb = eave + float(profile(np.array([a]))[0]), eave + float(profile(np.array([b]))[0])
            for s in (1.0, -1.0):
                pa, pb = a + side * s, b + side * s
                quad = [[a[0], a[1], za + height], [b[0], b[1], zb + height], [pb[0], pb[1], zb - 0.02], [pa[0], pa[1], za - 0.02]]
                q = np.asarray(quad, dtype=np.float32)
                nrm = np.cross(q[1] - q[0], q[3] - q[0])
                nrm /= max(1e-9, float(np.linalg.norm(nrm)))
                if nrm[2] < 0:
                    nrm = -nrm
                    idx = [0, 1, 2, 0, 2, 3]
                else:
                    idx = [0, 2, 1, 0, 3, 2]
                coords = uv(q) if callable(uv) else np.tile(np.asarray(uv, dtype=np.float32), (4, 1))
                mesh.add(quad, nrm, idx, coords, colour)


def add_roof_gables(mesh: MeshBuilder, poly: Polygon, profile, eave: float, colour, cell: float, faces: list | None = None, metric: float | None = None,
                    facade: tuple | None = None):  # fmt: skip
    """Cierra el muro entre el alero y el techo donde este sube sobre el borde (hastiales).

    Con ``facade`` = (ancho de módulo, alto de piso) el hastial lleva la textura de fachada, con ventanas: así se
    ve un hastial de varios pisos o el costado de la punta inclinada de una torre."""
    poly = orient(poly, 1.0)
    for ring in [poly.exterior, *poly.interiors]:
        # Con aguas planas basta cortar el borde donde cambia de agua: en cada tramo el techo sube recto.
        xy = _ring_marks(ring, faces, cell)
        rise = np.maximum(profile(xy), 0.0)
        for k in range(len(xy) - 1):
            if rise[k] < 0.03 and rise[k + 1] < 0.03:
                continue
            p0, p1 = xy[k], xy[k + 1]
            length = float(np.linalg.norm(p1 - p0))
            if length < 1e-4:
                continue
            normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
            if facade:
                bay, level = facade
                u0 = (p0[0] * normal[1] - p0[1] * normal[0]) / (bay * FACADE_BAYS)
                u1 = u0 + length / (bay * FACADE_BAYS)
                v = lambda z: -z / (level * FACADE_FLOORS)
                uv = [[u0, v(eave)], [u1, v(eave)], [u1, v(eave + rise[k + 1])], [u0, v(eave + rise[k])]]
            elif metric:  # textura de muro liso que se repite cada ``metric`` metros (ver ``add_blind_wall``)
                u0 = (abs(p0[0]) * 0.37 + abs(p0[1]) * 0.61) / metric
                u1 = u0 + length / metric
                uv = [[u0, -eave / metric], [u1, -eave / metric], [u1, -(eave + rise[k + 1]) / metric], [u0, -(eave + rise[k]) / metric]]
            else:
                uv = np.full((4, 2), 0.004)  # zona de muro liso de la textura
            mesh.add(
                [[p0[0], p0[1], eave], [p1[0], p1[1], eave], [p1[0], p1[1], eave + rise[k + 1]], [p0[0], p0[1], eave + rise[k]]],
                normal,
                [0, 1, 2, 0, 2, 3],
                uv,
                colour,
            )


# ---------------------------------------------------- detalles: zócalo comercial, pretil, equipos de techo

RETAIL_BUILDINGS = {"retail", "commercial", "supermarket", "kiosk", "shop"}
RETAIL_AMENITIES = {"restaurant", "cafe", "bar", "pub", "fast_food", "bank", "pharmacy", "cinema", "nightclub", "ice_cream", "food_court", "marketplace", "biergarten"}
SHOPFRONT_HEIGHT = 3.8  # alto del zócalo comercial
SHOPFRONT_BAY = 3.6  # ancho de cada vitrina


def is_retail(tags: dict) -> bool:
    """¿Las etiquetas (de un edificio o de un punto dentro de él) dicen que hay comercio a la calle?"""
    if tags.get("shop") and tags["shop"] not in ("no", "vacant"):
        return True
    if tags.get("building") in RETAIL_BUILDINGS or tags.get("building:use") in RETAIL_BUILDINGS:
        return True
    return tags.get("amenity") in RETAIL_AMENITIES or tags.get("tourism") == "hotel"


def _plain_band(mesh: MeshBuilder, p0, p1, low: float, high: float, colour, length: float) -> None:
    """Un tramo de zócalo sin vitrina: toma solo el machón liso del borde de un módulo."""
    if length < 1e-4:
        return
    normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
    u0, u1 = 0.005 / FACADE_BAYS, 0.04 / FACADE_BAYS
    mesh.add([[p0[0], p0[1], low], [p1[0], p1[1], low], [p1[0], p1[1], high], [p0[0], p0[1], high]], normal, [0, 1, 2, 0, 2, 3],
             [[u0, 1.0], [u1, 1.0], [u1, 0.0], [u0, 0.0]], colour)  # fmt: skip


FLOOR_BURY = 0.3  # cuánto puede quedar bajo tierra el piso de la planta baja en el lado de arriba de la cuesta
FLOOR_LIFT_MAX = 12.0  # cuánto puede subir sobre el punto más bajo (unos cuatro pisos de base) antes de meterse en el cerro
FLOOR_LIFT_FLAT = 3.0  # lo que sube donde no hay cerro de verdad: el relieve bajo el edificio es un salto falso de los datos
HILL_SCALE = 25.0  # m: el relieve suavizado a esta escala conserva los cerros y borra los saltos del tamaño de un edificio
PLINTH_MAX = 1.4  # hasta este alto la base bajo el piso es un zócalo liso; más alta, lleva pisos con ventanas


def floor_level(ring_z: np.ndarray, hill: float | None = None) -> float:
    """Altura del piso de la planta baja de un edificio sobre un terreno con alturas ``ring_z`` en su contorno.

    Como un edificio de verdad en una cuesta, el piso es plano y va casi a la altura del lado de arriba: si no, las
    ventanas de ese lado quedan bajo tierra. Del lado de abajo, una base lo nivela con el terreno (ver
    ``add_base``: zócalo si es baja, pisos con ventanas si es alta), y la planta baja escalonada de
    ``add_shopfront`` sigue a la vereda. No sube más de ``FLOOR_LIFT_MAX`` sobre el punto más bajo; los edificios
    largos en cuestas fuertes ya llegan cortados en escalones (``step_on_slope``).

    ``hill`` es el desnivel del cerro bajo el contorno, medido en el relieve suavizado (``HILL_SCALE``). Si es mucho
    menor que el de ``ring_z``, la diferencia es un salto falso de los datos de elevación (en las ciudades, a veces
    traen la altura de los edificios): ahí el piso no sube sobre una base alta, como en terreno plano."""
    low, high = float(np.min(ring_z)), float(np.max(ring_z))
    mid = (low + high) / 2
    lift = FLOOR_LIFT_MAX if hill is None else min(FLOOR_LIFT_MAX, max(FLOOR_LIFT_FLAT, float(hill) + 1.0))
    return max(mid, min(high - FLOOR_BURY, low + lift))


STEP_TRIGGER = 3.3  # desde este desnivel bajo el contorno, un edificio largo se escalona en vez de una base de varios pisos
STEP_DROP = 2.5  # desnivel que se deja a cada escalón de un edificio cortado en una cuesta
STEP_MIN_WIDTH = 5.0  # ancho mínimo de cada escalón, medido a lo largo de la pendiente


def step_on_slope(poly: Polygon, sample) -> list[Polygon]:
    """Un edificio largo en una cuesta fuerte, en escalones.

    ``floor_level`` deja el piso a la altura del lado de arriba y una base lo nivela abajo. Si el contorno baja más
    de ``STEP_TRIGGER``, esa base sería de varios pisos a lo largo de todo el lado de abajo: una fila de casas o
    un bloque largo en una cuesta así se escalona: se corta en franjas perpendiculares a la pendiente (el plano que
    mejor sigue al terreno en el contorno), de unos ``STEP_DROP`` m de desnivel y al menos ``STEP_MIN_WIDTH`` m de
    ancho, y cada franja apoya su propio piso. ``sample(x, y)`` da la altura del cerro: el relieve suavizado a escala
    de barrio (``HILL_SCALE``), para que un salto falso de los datos no corte un edificio en terreno plano. Si no
    hace falta, o el edificio es muy angosto para escalonarse, vuelve entero."""
    ring = np.asarray(poly.exterior.coords)[:-1]
    if len(ring) < 3:
        return [poly]
    # El contorno, con puntos cada ~2 m: en un lado largo los vértices solos no ven el cerro entre ellos.
    edge = poly.exterior
    n = max(int(edge.length / 2.0), len(ring))
    pts = np.array([edge.interpolate(i * edge.length / n).coords[0] for i in range(n)])
    z = np.asarray(sample(pts[:, 0], pts[:, 1]), dtype=np.float64)
    if float(z.max() - z.min()) <= STEP_TRIGGER:
        return [poly]
    a = np.c_[pts[:, 0] - pts[:, 0].mean(), pts[:, 1] - pts[:, 1].mean(), np.ones(len(pts))]
    gx, gy, _ = np.linalg.lstsq(a, z, rcond=None)[0]
    slope = math.hypot(gx, gy)
    if slope < 1e-3:
        return [poly]
    ux, uy = gx / slope, gy / slope
    s = pts[:, 0] * ux + pts[:, 1] * uy
    s0, s1 = float(s.min()), float(s.max())
    extent = s1 - s0
    count = min(math.ceil(slope * extent / STEP_DROP), int(extent // STEP_MIN_WIDTH))
    if count < 2:
        return [poly]
    reach = 4.0 * (poly.length + 10.0)  # franjas que cruzan el edificio entero de lado a lado
    cx, cy = -uy, ux
    pieces: list[Polygon] = []
    for k in range(count):
        a0, a1 = s0 + extent * k / count - (1.0 if k == 0 else 0.0), s0 + extent * (k + 1) / count + (1.0 if k == count - 1 else 0.0)
        band = Polygon([(ux * a0 + cx * reach, uy * a0 + cy * reach), (ux * a0 - cx * reach, uy * a0 - cy * reach),
                        (ux * a1 - cx * reach, uy * a1 - cy * reach), (ux * a1 + cx * reach, uy * a1 + cy * reach)])  # fmt: skip
        pieces += [g for g in polygons_of(poly.intersection(band)) if g.area >= 1.0]
    return pieces or [poly]


def add_base(
    mesh: MeshBuilder,
    poly: Polygon,
    base: float,
    ref: float,
    colour,
    osm_id: int,
    style: str,
    bay_width: float = 3.4,
    level_height: float = LEVEL_HEIGHT,
    blind=None,
    blind_mesh: MeshBuilder | None = None,
) -> str:
    """La base que nivela un edificio en una cuesta, entre el terreno más bajo (``base``) y su piso (``ref``).

    Baja (hasta ``PLINTH_MAX``), es un zócalo liso un poco más oscuro que el muro. Más alta, como en una casa o un
    edificio en un cerro, son pisos de verdad hacia abajo: la misma fachada con ventanas, alineada con los pisos de
    arriba, y bajo ella un zócalo. Del lado de arriba de la cuesta todo eso queda bajo tierra. Devuelve qué puso
    (``"plinth"``, ``"storeys"`` o ``""``)."""
    rise = ref - base
    if rise <= 0.05:
        return ""
    if rise <= PLINTH_MAX:
        add_parapet(mesh, poly, base, rise, colour * 0.8)
        return "plinth"
    storeys = max(1, round((rise - 0.6) / level_height))
    low = max(base, ref - storeys * level_height)
    add_walls(mesh, poly, low, ref, low, colour, osm_id, style, bay_width, level_height, blind, blind_mesh)
    if low > base + 0.05:
        add_parapet(mesh, poly, base, low - base, colour * 0.8)
    return "storeys"


STEP_STRETCH = 1.35  # hasta cuánto se alarga la planta baja para alcanzar la vereda antes de escalonarse


def shop_span(low: float, high: float, zg: float | None) -> tuple[float, float]:
    """Dónde queda la planta baja frente a un terreno a la altura ``zg``: (abajo, arriba).

    Si la vereda está bajo ``low``, se alarga hasta ella; si falta demasiado, baja entera."""
    if zg is None or zg >= low - 0.05:
        return low, high
    if high - zg > STEP_STRETCH * (high - low):
        return zg, zg + (high - low)
    return zg, high


def place_in_span(z: float, low: float, high: float, span: tuple[float, float]) -> float:
    """La altura ``z`` de la planta baja sin escalón, llevada a la planta baja escalonada ``span``."""
    return span[0] + (z - low) * (span[1] - span[0]) / max(1e-6, high - low)


def add_shopfront(mesh: MeshBuilder, poly: Polygon, low: float, high: float, colour, osm_id: int, bay_width: float = SHOPFRONT_BAY, blind=None,
                  blind_mesh: MeshBuilder | None = None, blind_colour=None, ground=None, filler=None, skip=None):  # fmt: skip
    """Franja de vitrinas entre ``low`` y ``high`` en todos los muros: una vitrina entera por módulo.

    Un muro medianero (``blind``) lleva solo el machón liso: ahí no hay vitrina que valga. Los muros que marca
    ``skip(p0, p1)`` no se dibujan (los dibuja otra franja: el fondo de un local, por ejemplo).

    En pendiente (``ground(x, y)`` da la altura del terreno), cada módulo baja hasta la vereda que tiene delante,
    como los locales de una calle en cuesta: si falta poco se alarga, y si falta mucho la vitrina baja entera
    y sobre ella queda muro liso (``filler``: malla y color) hasta el piso de arriba."""
    u_shift = int(_hash01(osm_id, 5) * FACADE_BAYS)
    poly = orient(poly, 1.0)
    for line in [poly.exterior, *poly.interiors]:
        ring = np.asarray(line.coords)[:-1]
        if len(ring) < 3:
            continue
        nxt = np.roll(ring, -1, axis=0)
        lengths = np.linalg.norm(nxt - ring, axis=1)
        flags = {i: bool(blind(ring[i], nxt[i])) for i in range(len(ring))} if blind is not None else {}
        runs = _wall_runs(ring)
        if skip is not None:
            gone = {i: bool(skip(ring[i], nxt[i])) for i in range(len(ring))}
            runs = _split_runs(runs, gone)
        for run in runs:
            if any(flags.get(i) for i in run):
                for k in [i for i in run if flags.get(i)]:
                    if blind_mesh is not None:
                        add_blind_wall(blind_mesh, ring[k], nxt[k], low, high, colour if blind_colour is None else blind_colour)
                    else:
                        _plain_band(mesh, ring[k], nxt[k], low, high, colour, lengths[k])
                run = [i for i in run if not flags.get(i)]
                if not run:
                    continue
            total = float(lengths[run].sum())
            if total < 0.05:
                continue
            if total >= 2.4:
                bays = max(1, round(total / bay_width))
                u0, u_per_m = u_shift / FACADE_BAYS, bays / total / FACADE_BAYS
            else:  # muro corto: solo el machón, sin vitrina
                u0, u_per_m = 0.01 / FACADE_BAYS, 0.03 / total / FACADE_BAYS
            done = 0.0
            step = total / max(1, round(total / bay_width)) if total >= 2.4 else total
            for i in run:
                length = float(lengths[i])
                if length < 1e-4:
                    continue
                p0, p1 = ring[i], nxt[i]
                normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
                # Cortes en los bordes de cada módulo, para que un escalón nunca parta una vitrina por la mitad.
                cuts = np.arange(np.ceil(done / step - 1e-6) * step, done + length - 1e-3, step) - done if ground is not None else []
                ts = np.unique(np.clip(np.concatenate([[0.0], cuts, [length]]) / length, 0.0, 1.0))
                for ta, tb in zip(ts[:-1], ts[1:]):
                    if tb - ta < 1e-6:
                        continue
                    a, b = p0 + (p1 - p0) * ta, p0 + (p1 - p0) * tb
                    ua, ub = u0 + (done + ta * length) * u_per_m, u0 + (done + tb * length) * u_per_m
                    zg = None
                    if ground is not None:
                        mid = (a + b) / 2
                        zg = float(np.min(ground(np.array([a[0], mid[0], b[0]]), np.array([a[1], mid[1], b[1]]))))
                    bottom, top = shop_span(low, high, zg)
                    lift = 0.02 if bottom < low else 0.0  # un poco afuera: detrás queda el cimiento, en el mismo plano
                    off = normal[:2] * lift
                    mesh.add(
                        [[a[0] + off[0], a[1] + off[1], bottom], [b[0] + off[0], b[1] + off[1], bottom],
                         [b[0] + off[0], b[1] + off[1], top], [a[0] + off[0], a[1] + off[1], top]],
                        normal,
                        [0, 1, 2, 0, 2, 3],
                        [[ua, 1.0], [ub, 1.0], [ub, 0.0], [ua, 0.0]],
                        colour,
                    )  # fmt: skip
                    if top < high - 0.01:
                        f_mesh, f_colour = filler if filler is not None else (mesh, colour)
                        corners = [[a[0] + off[0], a[1] + off[1], top], [b[0] + off[0], b[1] + off[1], top],
                                   [b[0] + off[0], b[1] + off[1], high], [a[0] + off[0], a[1] + off[1], high]]  # fmt: skip
                        if filler is not None:
                            add_blind_wall(f_mesh, a + off, b + off, top, high, f_colour)
                        else:
                            f_mesh.add(corners, normal, [0, 1, 2, 0, 2, 3], [[0.004, 0.02], [0.02, 0.02], [0.02, 0.004], [0.004, 0.004]], f_colour)
                done += length


def add_parapet(mesh: MeshBuilder, poly: Polygon, top: float, height: float, colour, thickness: float = 0.0):
    """Pretil: el muro sigue un poco sobre el techo plano, con cara hacia afuera y hacia adentro.

    Con ``thickness`` el pretil tiene grosor: la cara de adentro va retirada y arriba lleva su albardilla, que es
    lo que se ve desde un viaducto o una torre."""
    poly = orient(poly, 1.0)
    plain = np.full((4, 2), 0.004)
    inner = np.asarray(colour, dtype=np.float32) * 0.8
    shrunk = poly.buffer(-thickness, join_style="mitre", mitre_limit=2.0) if thickness > 0 else None
    if shrunk is not None and (shrunk.is_empty or shrunk.geom_type != "Polygon"):
        shrunk = None  # muy angosto para retirar la cara de adentro: queda como lámina
    rings = [(line, 1.0) for line in [poly.exterior, *poly.interiors]]
    if shrunk is not None:
        shrunk = orient(shrunk, 1.0)
        rings = [(line, 1.0) for line in [poly.exterior, *poly.interiors]] + [(line, -1.0) for line in [shrunk.exterior, *shrunk.interiors]]
    for line, side in rings:
        ring = np.asarray(line.coords)
        for p0, p1 in zip(ring[:-1], ring[1:]):
            length = float(np.linalg.norm(p1 - p0))
            if length < 0.05:
                continue
            normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
            quad = [[p0[0], p0[1], top], [p1[0], p1[1], top], [p1[0], p1[1], top + height], [p0[0], p0[1], top + height]]
            if side > 0:
                mesh.add(quad, normal, [0, 1, 2, 0, 2, 3], plain, colour)
            if side < 0 or shrunk is None:
                mesh.add(quad, -normal, [0, 2, 1, 0, 3, 2], plain, inner)
    if shrunk is not None:
        for strip in polygons_of(poly.difference(shrunk)):
            verts, idx = triangulate(strip)
            if len(idx):
                mesh.add(np.column_stack([verts, np.full(len(verts), top + height)]), UP, idx, np.full((len(verts), 2), 0.004), np.asarray(colour, dtype=np.float32) * 0.97)


def add_band(mesh: MeshBuilder, poly: Polygon, z0: float, z1: float, out: float, colour, top: bool = True):
    """Moldura que sobresale ``out`` metros todo alrededor del edificio, entre ``z0`` y ``z1`` (cornisa, zócalo)."""
    outer = orient(Polygon(poly.exterior), 1.0).buffer(out, join_style="mitre", mitre_limit=2.0)
    if outer.geom_type != "Polygon" or outer.is_empty:
        return
    outer = orient(outer, 1.0)
    plain = np.full((4, 2), 0.004)
    shade = np.asarray(colour, dtype=np.float32)
    ring = np.asarray(outer.exterior.coords)
    for p0, p1 in zip(ring[:-1], ring[1:]):
        length = float(np.linalg.norm(p1 - p0))
        if length < 0.02:
            continue
        normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
        mesh.add([[p0[0], p0[1], z0], [p1[0], p1[1], z0], [p1[0], p1[1], z1], [p0[0], p0[1], z1]], normal, [0, 1, 2, 0, 2, 3], plain, shade)
    rim = Polygon(outer.exterior, [poly.exterior])
    if not rim.is_valid:
        return
    verts, idx = triangulate(rim)
    if len(idx):
        flat = np.full((len(verts), 2), 0.004)
        if top:  # una moldura a media altura solo se ve desde abajo
            mesh.add(np.column_stack([verts, np.full(len(verts), z1)]), UP, idx, flat, shade)
        mesh.add(np.column_stack([verts, np.full(len(verts), z0)]), -UP, idx.reshape(-1, 3)[:, ::-1].ravel(), flat, shade * 0.6)


BALCONY_DEPTH = 0.85
MAX_BALCONIES = 48  # por edificio


def balcony_spots(poly: Polygon, ref: float, top: float, osm_id: int, bay_width: float, level_height: float, first_floor: int = 1, free=None) -> list[tuple]:
    """Dónde van los balcones: frente a las puertas-ventana, repartidas igual que en ``add_walls``.

    Devuelve (punto en el muro, dirección del muro, ancho, altura del piso). ``free(x, y)`` dice si el
    punto frente al muro está despejado; sirve para no ponerlos contra el edificio vecino.
    """
    floors = max(1, round((top - ref) / level_height))
    if floors <= first_floor:
        return []
    floor_height = (top - ref) / floors
    every = 2 if _hash01(osm_id, 41) < 0.6 else 3
    ring = np.asarray(orient(poly, 1.0).exterior.coords)[:-1]
    if len(ring) < 3:
        return []
    nxt = np.roll(ring, -1, axis=0)
    lengths = np.linalg.norm(nxt - ring, axis=1)
    spots: list[tuple] = []
    for run in _wall_runs(ring):
        total = float(lengths[run].sum())
        if total < 6.0:
            continue
        bays = max(1, round(total / bay_width))
        width = total / bays
        starts = np.concatenate([[0.0], np.cumsum(lengths[run])])
        for bay in range(bays):
            if (bay + int(_hash01(osm_id, 43) * 2)) % every:
                continue
            at = (bay + 0.5) * width
            k = int(min(len(run) - 1, np.searchsorted(starts, at, side="right") - 1))
            i = run[k]
            if lengths[i] < 1e-4 or at - starts[k] < 0.45 * width or starts[k + 1] - at < 0.45 * width:
                continue  # el módulo dobla una esquina: sin balcón
            along = (nxt[i] - ring[i]) / lengths[i]
            point = ring[i] + along * (at - starts[k])
            outward = np.array([along[1], -along[0]])
            if free is not None and not free(*(point + outward * (BALCONY_DEPTH + 0.4))):
                continue
            for floor in range(first_floor, floors):
                spots.append((point, along, width * 0.62, ref + floor * floor_height + 0.07 * floor_height))
                if len(spots) >= MAX_BALCONIES:
                    return spots
    return spots


def add_balcony(slab: MeshBuilder, rail: MeshBuilder, point, along, width: float, z: float, colour, rail_colour=(0.2, 0.2, 0.21)):
    """Un balcón: losa en voladizo y baranda de barrotes por el frente y los costados."""
    along = np.asarray(along, dtype=np.float64)
    outward = np.array([along[1], -along[0]])
    centre = np.asarray(point, dtype=np.float64) + outward * (BALCONY_DEPTH / 2)
    half, shade = width / 2, np.asarray(colour, dtype=np.float32)
    p = [np.asarray(point, dtype=np.float64) - along * half, np.asarray(point, dtype=np.float64) + along * half]
    q = [p[1] + outward * BALCONY_DEPTH, p[0] + outward * BALCONY_DEPTH]
    flat = np.full((4, 2), 0.004)
    slab.add([[*p[0], z - 0.14], [*p[1], z - 0.14], [*q[0], z - 0.14], [*q[1], z - 0.14]], -UP, [0, 1, 2, 0, 2, 3], flat, shade * 0.6)
    slab.add([[*p[0], z], [*p[1], z], [*q[0], z], [*q[1], z]], UP, [0, 2, 1, 0, 3, 2], flat, shade)
    front = np.array([outward[0], outward[1], 0.0], dtype=np.float32)
    slab.add([[*q[1], z - 0.14], [*q[0], z - 0.14], [*q[0], z], [*q[1], z]], front, [0, 1, 2, 0, 2, 3], flat, shade * 0.85)
    del centre
    a = np.asarray(point, dtype=np.float64) - along * width / 2
    b = a + outward * (BALCONY_DEPTH - 0.04)
    c = b + along * width
    d = c - outward * (BALCONY_DEPTH - 0.04)
    run = 0.0
    for p0, p1 in ((a, b), (b, c), (c, d)):
        length = float(np.linalg.norm(p1 - p0))
        normal = np.array([(p1[1] - p0[1]) / length, -(p1[0] - p0[0]) / length, 0.0], dtype=np.float32)
        quad = [[p0[0], p0[1], z], [p1[0], p1[1], z], [p1[0], p1[1], z + 1.0], [p0[0], p0[1], z + 1.0]]
        uv = np.array([[run, 1.0], [run + length, 1.0], [run + length, 0.0], [run, 0.0]]) / [2.0, 1.0]
        rail.add(quad, normal, [0, 1, 2, 0, 2, 3], uv, rail_colour)
        run += length


def add_oriented_box(mesh: MeshBuilder, centre, axis, half_u: float, half_v: float, z0: float, z1: float, colour, bottom: bool = False):
    """Caja apoyada en ``z0``, con un lado a lo largo de ``axis`` (vector unitario en el plano)."""
    axis = np.asarray(axis, dtype=np.float64)
    side = np.array([-axis[1], axis[0]])
    c = np.asarray(centre, dtype=np.float64)
    corners = [c - axis * half_u - side * half_v, c + axis * half_u - side * half_v, c + axis * half_u + side * half_v, c - axis * half_u + side * half_v]
    shade = np.asarray(colour, dtype=np.float32)
    for k in range(4):
        p0, p1 = corners[k], corners[(k + 1) % 4]
        d = p1 - p0
        normal = np.array([d[1], -d[0], 0.0]) / max(1e-9, np.linalg.norm(d))
        mesh.add([[*p0, z0], [*p1, z0], [*p1, z1], [*p0, z1]], normal.astype(np.float32), [0, 1, 2, 0, 2, 3], None, shade * (0.8 + 0.1 * (k % 2)))
    mesh.add([[*p, z1] for p in corners], UP, [0, 1, 2, 0, 2, 3], None, shade)
    if bottom:
        mesh.add([[*p, z0] for p in corners], -UP, [0, 2, 1, 0, 3, 2], None, shade * 0.6)


def rooftop_units(poly: Polygon, osm_id: int, height: float, wanted: int) -> list[tuple]:
    """Lugares para equipos sobre un techo plano grande: (centro, eje, medio largo, medio ancho, alto).

    Se alinean con el edificio, lejos del borde y sin pisarse. Si no caben, la lista sale vacía o más corta.
    """
    inner = poly.buffer(-2.5)
    if inner.is_empty or wanted <= 0:
        return []
    centre, long_axis, short_axis, half_long, half_short = _rectangle_axes(poly)
    side = np.array([-long_axis[1], long_axis[0]])
    out: list[tuple] = []
    for k in range(wanted * 6):
        if len(out) >= wanted:
            break
        u = (_hash01(osm_id, 40 + 3 * k) * 2 - 1) * max(0.0, half_long - 2.5)
        v = (_hash01(osm_id, 41 + 3 * k) * 2 - 1) * max(0.0, half_short - 2.5)
        c = centre + u * long_axis + v * short_axis
        big = not out and height >= 25.0  # la primera caja de un edificio alto es la sala de ascensores
        size = _hash01(osm_id, 42 + 3 * k)
        hu, hv, tall = (2.6 + size, 1.8 + 0.6 * size, 2.8 + 0.6 * size) if big else (1.0 + 1.2 * size, 0.7 + 0.6 * size, 1.1 + 0.9 * size)
        foot = Polygon([c - long_axis * hu - side * hv, c + long_axis * hu - side * hv, c + long_axis * hu + side * hv, c - long_axis * hu + side * hv])
        if not inner.contains(foot) or any(np.linalg.norm(c - other[0]) < hu + other[2] + 1.5 for other in out):
            continue
        out.append((c, long_axis, hu, hv, tall))
    return out


def add_cylinder(mesh: MeshBuilder, centre, radius: float, z0: float, z1: float, colour, sides: int = 10):
    """Cilindro vertical con tapa (estanque, ducto)."""
    ang = np.arange(sides + 1) * 2 * np.pi / sides
    ring = np.column_stack([centre[0] + np.cos(ang) * radius, centre[1] + np.sin(ang) * radius])
    normals = np.column_stack([np.cos(ang), np.sin(ang), np.zeros(sides + 1)])
    shade = np.asarray(colour, dtype=np.float32)
    idx = [v for k in range(sides) for v in (k, k + 1, sides + 1 + k + 1, k, sides + 1 + k + 1, sides + 1 + k)]
    mesh.add(np.vstack([np.column_stack([ring, np.full(sides + 1, z0)]), np.column_stack([ring, np.full(sides + 1, z1)])]), np.vstack([normals, normals]), idx, None, shade)
    top = np.vstack([np.column_stack([ring[:-1], np.full(sides, z1)]), [centre[0], centre[1], z1]])
    mesh.add(top, UP, [v for k in range(sides) for v in (k, (k + 1) % sides, sides)], None, shade * 1.05)


def add_roof_extras(mesh: MeshBuilder, poly: Polygon, osm_id: int, height: float, top: float, style: str, colour, taken: list | None = None,
                    floors: int | None = None, instanced: bool = False, masonry: MeshBuilder | None = None) -> int:  # fmt: skip
    """Lo que hay sobre un techo plano corriente: salida de escalera (con la sala de máquinas del ascensor desde
    4 pisos), estanque, equipos de aire, ductos o tragaluces.

    Qué lleva cada edificio depende de su uso, su altura y su identificador. Devuelve cuántas cosas puso.
    ``taken``: (centro, radio) de lo que ya ocupa el techo; se completa con lo que se pone aquí.
    ``instanced``: el estanque, los equipos y los ductos van aparte, como copias (ver ``mapgen.rooftops``).
    """
    inner = poly.buffer(-1.4)
    if inner.is_empty or poly.area < 70.0:
        return 0
    centre, long_axis, short_axis, half_long, half_short = _rectangle_axes(poly)
    floors = int(height // 3.0) if floors is None else floors
    used = taken if taken is not None else []
    count, tries = 0, 0

    def place(radius: float):
        nonlocal tries
        for _ in range(8):
            tries += 1
            u = (_hash01(osm_id, 80 + 2 * tries) * 2 - 1) * max(0.0, half_long - 1.4 - radius)
            v = (_hash01(osm_id, 81 + 2 * tries) * 2 - 1) * max(0.0, half_short - 1.4 - radius)
            c = centre + u * long_axis + v * short_axis
            if inner.contains(shapely.Point(c).buffer(radius)) and all(np.linalg.norm(c - o) > radius + r + 0.4 for o, r in used):
                used.append((c, radius))
                return c
        return None

    masonry = mesh if masonry is None else masonry
    wall = np.asarray(colour, dtype=np.float32)
    if style in ("industrial", "retail") and poly.area >= (250.0 if style == "industrial" else 400.0):
        # Tragaluces en fila, a lo largo del galpón.
        rows = int(np.clip(half_long / 5.0, 2, 7))
        for k in range(rows):
            c = centre + long_axis * (k - (rows - 1) / 2) * (2 * half_long - 6.0) / rows
            if inner.contains(shapely.Point(c).buffer(1.2)):
                add_oriented_box(mesh, c, short_axis, min(half_short * 0.5, 2.5), 0.6, top, top + 0.3, (0.55, 0.66, 0.74))
                used.append((c, 2.6))
                count += 1
    if style != "industrial" and height >= 8.5 and poly.area >= 110.0 and (_hash01(osm_id, 71) < 0.75 or floors >= 6):  # desde 6 pisos hay ascensor
        lift = floors >= 4 and poly.area >= 160.0
        c = place(3.1) if lift else None  # con ascensor: la caseta de la escalera y, pegada, la sala de máquinas
        if c is None:
            lift, c = False, place(2.1)  # salida de la escalera a la azotea
        if c is not None:
            stair = c - long_axis * 1.1 if lift else c
            add_oriented_box(masonry, stair, long_axis, 1.6, 1.25, top, top + 2.4, wall * 0.95)
            door = stair + short_axis * 1.26
            add_oriented_box(mesh, door, long_axis, 0.45, 0.02, top + 0.05, top + 2.0, (0.3, 0.3, 0.32))
            if lift:
                room = c + long_axis * 1.6
                add_oriented_box(masonry, room, long_axis, 1.1, 1.2, top, top + 2.9, wall * 0.9)
                vent = room + short_axis * 1.21
                add_oriented_box(mesh, vent, long_axis, 0.35, 0.02, top + 2.2, top + 2.6, (0.35, 0.36, 0.38))  # celosía
                count += 1
            count += 1
    if instanced:
        return count
    if style in ("residential", "brick") and height >= 11.0 and _hash01(osm_id, 72) < 0.55:
        c = place(1.0)  # estanque de agua sobre su base
        if c is not None:
            dark = _hash01(osm_id, 73) < 0.5
            add_oriented_box(mesh, c, long_axis, 0.8, 0.8, top, top + 0.5, (0.5, 0.5, 0.5))
            add_cylinder(mesh, c, 0.85, top + 0.5, top + 2.0, (0.16, 0.17, 0.2) if dark else (0.78, 0.8, 0.82))
            count += 1
    if style != "industrial":
        for k in range(int(np.clip(poly.area / 150.0, 1, 5) * (0.4 + 1.2 * _hash01(osm_id, 74)))):
            c = place(0.6)  # equipos de aire
            if c is not None:
                add_oriented_box(mesh, c, long_axis if k % 2 else short_axis, 0.45, 0.2, top, top + 0.75, (0.8, 0.8, 0.78))
                count += 1
    for k in range(1 + int(_hash01(osm_id, 75) * 3)):
        c = place(0.25)  # ductos de ventilación
        if c is not None:
            add_cylinder(mesh, c, 0.14, top, top + 0.7 + 0.5 * _hash01(osm_id, 76 + k), (0.6, 0.6, 0.6), sides=6)
            count += 1
    return count


def add_chimney(mesh: MeshBuilder, poly: Polygon, profile, eave: float, osm_id: int, colour) -> bool:
    """Chimenea sobre un techo con pendiente: sale cerca de la cumbrera, a un tercio del largo."""
    centre, long_axis, short_axis, half_long, half_short = _rectangle_axes(poly)
    side = 1.0 if _hash01(osm_id, 91) < 0.5 else -1.0
    c = centre + long_axis * half_long * side * (0.3 + 0.3 * _hash01(osm_id, 92)) + short_axis * half_short * 0.25 * (_hash01(osm_id, 93) - 0.5)
    if not poly.buffer(-0.8).contains(shapely.Point(c)):
        return False
    roof = eave + float(profile(np.array([c]))[0])
    add_oriented_box(mesh, c, long_axis, 0.32, 0.26, roof - 0.4, roof + 0.95, colour)
    add_oriented_box(mesh, c, long_axis, 0.38, 0.32, roof + 0.95, roof + 1.05, np.asarray(colour) * 0.7)
    return True


def beacon_points(poly: Polygon, count: int = 4) -> np.ndarray:
    """Esquinas más salientes de la planta (hacia los cuatro lados), corridas un poco hacia adentro: para balizas."""
    centre, long_axis, short_axis, _, _ = _rectangle_axes(poly)
    ring = np.asarray(poly.exterior.coords)[:-1]
    rel = ring - centre
    picks: list[int] = []
    for axis in (long_axis + short_axis, -long_axis - short_axis, long_axis - short_axis, short_axis - long_axis)[:count]:
        best = int(np.argmax(rel @ axis))
        if best not in picks:
            picks.append(best)
    pts = ring[picks]
    inward = centre - pts
    return pts + inward / np.maximum(1e-6, np.linalg.norm(inward, axis=1, keepdims=True)) * 0.8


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




CONTACT_HEIGHT = 0.4  # lo que un mueble tiene bajo esta altura es lo que toca el suelo: patas, ruedas, base


def contact_box(meshes, below: float = CONTACT_HEIGHT) -> tuple[float, float, float, float]:
    """Rectángulo (x0, x1, y0, y1), en coordenadas del modelo, de lo que el modelo apoya en el suelo."""
    pts = np.vstack([m.arrays()[0] for m in meshes if not m.empty])
    low = pts[pts[:, 2] < pts[:, 2].min() + below]
    return float(low[:, 0].min()), float(low[:, 0].max()), float(low[:, 1].min()), float(low[:, 1].max())


def _box_grid(box, step: float) -> np.ndarray:
    x0, x1, y0, y1 = box
    u = np.linspace(x0, x1, max(2, int(np.ceil((x1 - x0) / step)) + 1))
    v = np.linspace(y0, y1, max(2, int(np.ceil((y1 - y0) / step)) + 1))
    return np.array([(a, b) for a in u for b in v] + [(0.0, 0.0)])


def ground_under(sample, xy: np.ndarray, yaw: np.ndarray, box, step: float = 0.4) -> tuple[np.ndarray, np.ndarray]:
    """Lo más alto y lo más bajo del suelo bajo el rectángulo ``box`` de cada objeto (girado ``yaw``).

    ``sample(pts)`` da la altura del suelo en puntos (N, 2). Poner el objeto en lo más alto deja todo lo que toca
    el suelo encima de él: nada lo atraviesa. La diferencia dice cuánto queda colgando del lado bajo."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    yaw = np.broadcast_to(np.asarray(yaw, float), (len(xy),))
    grid = _box_grid(box, step)
    c, s = np.cos(yaw)[:, None], np.sin(yaw)[:, None]
    px = xy[:, 0:1] + c * grid[None, :, 0] - s * grid[None, :, 1]
    py = xy[:, 1:2] + s * grid[None, :, 0] + c * grid[None, :, 1]
    z = np.asarray(sample(np.column_stack([px.ravel(), py.ravel()])), float).reshape(len(xy), len(grid))
    return z.max(axis=1), z.min(axis=1)


MAX_TILT = 0.35  # pendiente máxima que se le da a un objeto (35 %): más allá queda horizontal en ese sentido


def ground_plane(sample, xy, yaw, box, step: float = 0.4, max_slope: float = MAX_TILT):
    """Plano del suelo bajo cada objeto, para que lo siga (un auto, un bicicletero).

    Ajusta un plano por mínimos cuadrados al suelo bajo el rectángulo ``box`` (girado ``yaw``) y lo sube lo justo
    para que ningún punto de ese rectángulo quede bajo tierra. Da (z en el centro, dz/dx, dz/dy, rugosidad): la
    rugosidad es cuánto se aparta el suelo del plano, lo que queda colgando en algún punto."""
    xy = np.asarray(xy, float).reshape(-1, 2)
    yaw = np.broadcast_to(np.asarray(yaw, float), (len(xy),))
    grid = _box_grid(box, step)
    c, s = np.cos(yaw)[:, None], np.sin(yaw)[:, None]
    dx = c * grid[None, :, 0] - s * grid[None, :, 1]
    dy = s * grid[None, :, 0] + c * grid[None, :, 1]
    z = np.asarray(sample(np.column_stack([(xy[:, 0:1] + dx).ravel(), (xy[:, 1:2] + dy).ravel()])), float).reshape(dx.shape)
    design = np.stack([np.ones_like(dx), dx, dy], -1)
    normal = np.einsum("ngi,ngj->nij", design, design) + np.eye(3)[None] * 1e-9
    coef = np.linalg.solve(normal, np.einsum("ngi,ng->ni", design, z)[..., None])[..., 0]
    slope = coef[:, 1:]
    size = np.linalg.norm(slope, axis=1, keepdims=True)
    slope = np.where(size > max_slope, slope * max_slope / np.maximum(size, 1e-12), slope)
    rest = z - slope[:, 0:1] * dx - slope[:, 1:2] * dy
    return rest.max(axis=1), slope[:, 0], slope[:, 1], rest.max(axis=1) - rest.min(axis=1)
