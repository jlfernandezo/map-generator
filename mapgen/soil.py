"""Suelo vivo: transiciones irregulares, pasto seco según el clima, tierra con matas, sitios eriazos y senderos.

``mapgen.ground`` decide qué suelo hay en cada punto y ``scene`` lo pone como parches sobre el terreno. Sin más, eso
deja manchas planas de un solo tono con bordes rectos. Este módulo agrega, con reglas que valen en cualquier lugar
y sin texturas nuevas (solo los materiales ``Ground_*`` que ya existen, color por vértice y máscaras de ruido):

* **Bordes graduales e irregulares** entre suelos naturales: cerca del borde de un parche aparecen manchones sueltos
  del suelo vecino (más tupidos junto al borde, más ralos a un par de metros) y el contorno entero se deforma con un
  ruido del mundo, el mismo a ambos lados del borde y entre baldosas, así que dos parches vecinos siguen calzando.
  El pavimento y el hormigón conservan su borde recto.
* **Pasto verde o seco según el clima y la estación** (``mapgen.climate`` y el mes de ``atmosphere``): en un clima
  mediterráneo, árido o de sabana, y más en la estación seca, el pasto sin riego se llena de manchones secos (la
  textura de pasto marchito del catálogo) y su color vira a paja; el césped de parques, jardines y canchas se riega y
  se seca mucho menos. En climas fríos el pasto del invierno se ve pardo.
* **Tierra con variación de tono y pasto disperso**: la tierra cambia de rojiza a grisácea a escala de decenas de
  metros, y tiene matas sueltas y manchones de pasto (verde o seco según el clima).
* **Sitios eriazos** (``landuse=brownfield``, la tierra pelada que la imagen muestra en la ciudad y el borde de las
  áreas ferroviarias lejos de los rieles): maleza en manchones, matas y basura liviana, en vez de arena lisa.
* **Senderos de tierra**: los ``highway=path`` sin pavimento (o con ``surface`` de tierra) se dibujan como huella de
  tierra, no como baldosa; y donde dos caminos peatonales doblan en ángulo sobre el pasto, o uno termina cerca de
  otro, aparece el atajo que la gente marca al pisar (la «línea de deseo»).

Todo es determinista: el ruido depende solo de la posición en el mundo, y la elección de atajos, de sus coordenadas.
"""

from __future__ import annotations

import functools
import math
import zlib

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from . import atmosphere
from .gltf import MeshBuilder
from .layers import polygons_of, world_noise

# Suelos que se funden con el vecino; el pavimento y el hormigón tienen borde neto.
SOFT = ("grass", "forest", "scrub", "farmland", "dirt", "sand", "gravel", "rock")
# ``surface`` de un camino que es tierra a la vista (la grava suelta se ve como ripio: queda como camino).
EARTHY = {"dirt", "earth", "ground", "mud", "unpaved", "compacted", "grass", "sand", "clay", "woodchips"}
# Césped que se riega: se seca poco aunque el clima sea seco.
IRRIGATED = {"leisure": {"park", "garden", "pitch", "golf_course"}, "landuse": {"village_green", "cemetery"}}
VACANT = {"landuse": {"brownfield", "greenfield"}}

# Clima -> (sequedad media del pasto sin riego, cuánto cambia con la estación).
DRYNESS = {
    "tropical_wet": (0.05, 0.05), "tropical_dry": (0.5, 0.35), "arid_hot": (0.9, 0.1), "arid_cold": (0.75, 0.15),
    "mediterranean": (0.55, 0.35), "subtropical": (0.15, 0.1), "temperate": (0.12, 0.1), "boreal": (0.1, 0.05),
    "subpolar": (0.15, 0.05), "alpine": (0.3, 0.1), "polar": (0.35, 0.05),
}  # fmt: skip
COLD = {"temperate": 0.12, "boreal": 0.3, "subpolar": 0.3, "alpine": 0.2}  # pasto pardo en invierno


def dryness(code: str, lat: float, month: int = 0) -> float:
    """Cuán seco se ve el pasto sin riego (0 verde, 1 paja), por el clima y, si se da, el mes."""
    base, swing = DRYNESS.get(code, (0.3, 0.1))
    wet = atmosphere.wetness(lat, month, code)  # 0,5 sin mes
    value = base + swing * (1.0 - 2.0 * wet)
    if month and code in COLD:
        value += COLD[code] * (2.0 * atmosphere.winterness(lat, month) - 1.0)
    return float(np.clip(value, 0.0, 1.0))


def seen_dryness(colour) -> float | None:
    """Sequedad del pasto según su color en la imagen satelital (mediana RGB): verde 0, paja 1."""
    if colour is None:
        return None
    r, g, b = (float(v) for v in np.asarray(colour, dtype=np.float32)[:3])
    if g < 8.0:
        return None
    return float(np.clip((r / g - 0.86) / 0.22 + max(0.0, b / g - 0.75) * 0.5, 0.0, 1.0))


DRY_GRASS = (150, 138, 84)  # pasto seco visto de cerca: paja verdosa (la textura de pasto marchito es más rosada)


def dry_tint(texture_mean) -> np.ndarray | None:
    """Color por vértice que lleva la textura de pasto marchito hacia la paja verdosa del pasto seco."""
    if texture_mean is None:
        return None
    from .catalog import tint_towards

    return tint_towards(DRY_GRASS, np.asarray(texture_mean, dtype=np.float32), 0.85)


def irrigated(tags: dict) -> bool:
    return any(tags.get(key) in values for key, values in IRRIGATED.items())


def vacant(tags: dict) -> bool:
    return any(tags.get(key) in values for key, values in VACANT.items())


def is_trail(tags: dict, highway: str) -> bool:
    """¿El camino es una huella de tierra? Por ``surface``; sin ella, ``highway=path`` y ``bridleway`` lo son."""
    if tags.get("informal") == "yes":
        return True
    surface = tags.get("surface", "")
    if surface:
        return surface in EARTHY
    return highway in ("path", "bridleway")


# ---------------------------------------------------------------- ruido y máscaras


def fbm(x, y, scale: float, salt: int) -> np.ndarray:
    """Ruido del mundo en tres octavas, en [-1, 1] aprox."""
    return 0.6 * world_noise(x, y, scale, salt) + 0.3 * world_noise(x, y, scale / 2.3, salt + 1) + 0.1 * world_noise(x, y, scale / 5.1, salt + 2)


@functools.lru_cache(maxsize=1)
def _levels() -> np.ndarray:
    rng = np.random.default_rng(12345)
    xy = rng.uniform(0.0, 4000.0, (120000, 2))
    return np.sort(fbm(xy[:, 0], xy[:, 1], 10.0, 7))


def threshold(coverage: float) -> float:
    """Umbral de ``fbm`` que deja por encima esa fracción del suelo (igual en cualquier lugar y escala)."""
    if coverage <= 0.0:
        return math.inf
    if coverage >= 1.0:
        return -math.inf
    return float(np.quantile(_levels(), 1.0 - coverage))


def _grid(x0: float, y0: float, x1: float, y1: float, cell: float, max_cells: int = 1_500_000):
    """Centros de una grilla anclada al mundo (la misma en cualquier baldosa) que cubre el rectángulo."""
    while (x1 - x0) * (y1 - y0) / cell**2 > max_cells:
        cell *= 1.5
    gx0, gy1 = math.floor(x0 / cell) * cell, math.ceil(y1 / cell) * cell
    nx, ny = max(1, math.ceil((x1 - gx0) / cell)), max(1, math.ceil((gy1 - y0) / cell))
    xs = gx0 + (np.arange(nx) + 0.5) * cell
    ys = gy1 - (np.arange(ny) + 0.5) * cell
    gx, gy = np.meshgrid(xs, ys)
    return gx, gy, gx0, gy1, cell


def mask_polygons(mask: np.ndarray, x0: float, y1: float, cell: float, min_area: float = 0.3):
    """Máscara (fila 0 al norte, en ``y1``) -> polígonos en metros, con las esquinas de la grilla suavizadas."""
    if not mask.any():
        return Polygon()
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    rows, cols = np.nonzero(np.diff(padded, axis=1))
    starts, ends = cols[0::2], cols[1::2]
    row = rows[0::2]
    boxes = shapely.box(x0 + starts * cell, y1 - (row + 1) * cell, x0 + ends * cell, y1 - row * cell)
    merged = shapely.union_all(boxes)
    soft = cell * 0.45
    merged = merged.buffer(soft, quad_segs=2).buffer(-soft, quad_segs=2).simplify(cell * 0.3)
    parts = [p for p in polygons_of(merged) if p.area >= min_area]
    return unary_union(parts) if parts else Polygon()


def noise_patches(zone, coverage: float, scale: float, salt: int, cell: float = 1.0, min_area: float = 1.0):
    """Manchones dentro de ``zone`` que cubren más o menos ``coverage`` de ella, con forma de ruido del mundo."""
    if zone is None or zone.is_empty or coverage <= 0.0:
        return Polygon()
    gx, gy, x0, y1, cell = _grid(*zone.bounds, cell)
    mask = fbm(gx, gy, scale, salt) > threshold(coverage)
    if mask.any():
        shapely.prepare(zone)
        mask[mask] = shapely.contains_xy(zone, gx[mask], gy[mask])
    found = mask_polygons(mask, x0, y1, cell, min_area)
    if found.is_empty:
        return found
    # Sin escalones de la grilla: se redondean las esquinas (cerrar y abrir) y se ondula el contorno.
    r = 0.75 * cell
    found = found.buffer(r, quad_segs=3).buffer(-2 * r, quad_segs=3).buffer(r, quad_segs=3)
    found = warp(found, amp=0.35 * cell + 0.15, scale=3.0, salt=salt + 50, spacing=0.6 * cell)
    return found.intersection(zone) if not found.is_empty else found


def fringe(patch, cell_box=None, width: float = 2.4, salt: int = 41, cell: float = 0.6):
    """Borde gradual: manchones del parche afuera y huecos adentro, más tupidos junto al borde.

    El borde de la baldosa (``cell_box``) no cuenta como borde: ahí sigue el parche de la baldosa de al lado."""
    if patch is None or patch.is_empty or width <= 0:
        return patch
    edge = patch.boundary
    if cell_box is not None:
        edge = edge.difference(cell_box.exterior.buffer(0.05))
    if edge.is_empty:
        return patch
    near, far = edge.buffer(width * 0.45, quad_segs=2), edge.buffer(width, quad_segs=2)
    bx0, by0, bx1, by1 = far.bounds
    if cell_box is not None:
        cx0, cy0, cx1, cy1 = cell_box.bounds
        bx0, by0, bx1, by1 = max(bx0, cx0), max(by0, cy0), min(bx1, cx1), min(by1, cy1)
        if bx1 <= bx0 or by1 <= by0:
            return patch
    gx, gy, x0, y1, cell = _grid(bx0, by0, bx1, by1, cell)
    flat_x, flat_y = gx.ravel(), gy.ravel()
    band = shapely.contains_xy(far, flat_x, flat_y)
    px, py = flat_x[band], flat_y[band]
    inside = shapely.contains_xy(patch, px, py)
    close = shapely.contains_xy(near, px, py)
    grow = ~inside & (fbm(px, py, 1.8, salt) > np.where(close, threshold(0.38), threshold(0.12)))
    bite = inside & (fbm(px, py, 1.8, salt + 7) > np.where(close, threshold(0.3), threshold(0.08)))
    out = patch
    for picked, add in ((grow, True), (bite, False)):
        if not picked.any():
            continue
        mask = np.zeros(flat_x.shape, dtype=bool)
        mask[np.flatnonzero(band)[picked]] = True
        shapes = mask_polygons(mask.reshape(gx.shape), x0, y1, cell, 0.25)
        if not shapes.is_empty:
            out = out.union(shapes) if add else out.difference(shapes)
    if cell_box is not None:
        out = out.intersection(cell_box)
    return unary_union(polygons_of(out)) if not out.is_empty else out


def warp(geom, amp: float = 0.55, scale: float = 4.5, salt: int = 61, spacing: float = 0.9):
    """Deforma el plano con un ruido del mundo: los bordes rectos ondulan y dos parches vecinos siguen calzando."""
    if geom is None or geom.is_empty or amp <= 0:
        return geom
    dense = shapely.segmentize(geom, spacing)

    def move(coords: np.ndarray) -> np.ndarray:
        x, y = coords[:, 0], coords[:, 1]
        dx = amp * (0.7 * world_noise(x, y, scale, salt) + 0.3 * world_noise(x, y, scale / 2.6, salt + 1))
        dy = amp * (0.7 * world_noise(x, y, scale, salt + 2) + 0.3 * world_noise(x, y, scale / 2.6, salt + 3))
        return np.column_stack([x + dx, y + dy])

    moved = shapely.make_valid(shapely.transform(dense, move))
    parts = polygons_of(moved)
    return unary_union(parts) if parts else Polygon()


def soften(patches: dict[int, list], names: list[str], cell_box, width: float = 2.4, amp: float = 0.55, seen: dict | None = None) -> dict[int, object]:
    """Bordes graduales e irregulares para los parches de suelo natural de una baldosa. Siguen sin pisarse entre sí:
    donde dos se cruzan gana el pavimento y, entre suelos naturales, el de menos superficie (como en OSM, lo chico
    va encima).

    El pavimento y el hormigón conservan el borde de OSM; lo que de ellos salió solo de la imagen (``seen``: índice ->
    geometría), que no tiene un borde dibujado por nadie, ondula un poco."""
    merged = {index: unary_union(parts) for index, parts in patches.items()}
    out = {}
    for index, geom in merged.items():
        if names[index] in SOFT and not geom.is_empty:
            geom = warp(fringe(geom, cell_box, width, 41 + index), amp)
        elif seen and index in seen and not seen[index].is_empty:
            loose = geom.intersection(seen[index])
            geom = unary_union([geom.difference(seen[index]), warp(loose, amp * 0.5)])
        out[index] = geom
    taken = []
    for index in sorted(out, key=lambda i: (names[i] in SOFT, merged[i].area)):  # el borde neto del pavimento manda
        geom = out[index]
        if taken and not geom.is_empty:
            geom = geom.difference(unary_union(taken))
        out[index] = geom
        if not geom.is_empty:
            taken.append(geom)
    return {index: geom for index, geom in out.items() if not geom.is_empty}


# ---------------------------------------------------------------- color por vértice


class Tone:
    """Color por vértice de los suelos: tierra con tono que varía y pasto que se seca por manchas según el clima.

    Se compone con la luz leída en la imagen (``ground.SatShade``), si la hay. Solo puede oscurecer o virar el tono."""

    def __init__(self, dry: float, inner=None):
        self.dry, self.inner = float(dry), inner

    def own(self, x, y, kind: str) -> np.ndarray | None:
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        if kind in ("dirt", "sand", "farmland"):
            warm = fbm(x, y, 16.0, 81)  # rojiza o grisácea
            dark = fbm(x, y, 6.0, 84)  # húmeda o pisada
            k = 0.07 if kind == "dirt" else 0.04
            out = np.column_stack([1 + k * warm, 1 + 0.2 * k * warm, 1 - k * warm]) * (1 - 0.06 * np.clip(dark, 0, 1))[:, None]
        elif kind in ("grass", "scrub"):
            # Manchas que se secan antes (suelo más delgado, más sol): más con más sequedad.
            spot = np.clip(fbm(x, y, 11.0, 91) * 1.4 + (self.dry - 0.5), 0.0, 1.0) * self.dry
            out = np.column_stack([np.ones_like(x), 1 - 0.1 * spot, 1 - 0.38 * spot])
        else:
            return None
        return (out / max(1.0, float(out.max()))).astype(np.float32)

    def __call__(self, x, y, kind: str) -> np.ndarray | None:
        mine = self.own(x, y, kind)
        theirs = self.inner(x, y, kind) if self.inner is not None else None
        if mine is None:
            return theirs
        return mine if theirs is None else (mine * theirs).astype(np.float32)


# ---------------------------------------------------------------- manchones encima del suelo


def overlays(grass, irrigated_zone, dirt, vacant_zone, dry: float, urban: bool, grass_dry: float | None = None) -> dict[str, object]:
    """Manchones que van encima del suelo de una baldosa: {"scrub": pasto seco y maleza, "grass": pasto verde}.

    ``grass``: pasto de la baldosa; ``irrigated_zone``: la parte regada (parques, jardines, canchas); ``dirt``: tierra
    y arena; ``vacant_zone``: sitios eriazos. ``grass_dry``: sequedad del pasto si se la vio en la imagen (si no,
    la del clima)."""
    dry_parts, green_parts = [], []
    if grass is not None and not grass.is_empty:
        wild_dry = (dry if grass_dry is None else grass_dry) * (0.85 if urban else 1.0)
        watered = None
        if irrigated_zone is not None and not irrigated_zone.is_empty:
            watered = grass.intersection(irrigated_zone)
            grass = grass.difference(irrigated_zone)
            dry_parts.append(noise_patches(watered, float(np.clip(1.1 * (0.4 * dry - 0.12), 0.0, 0.4)), 9.0, 71))
        dry_parts.append(noise_patches(grass, float(np.clip(1.1 * (wild_dry - 0.15), 0.0, 0.75)), 9.0, 71))
    if dirt is not None and not dirt.is_empty:
        clumps = noise_patches(dirt, 0.08 + 0.1 * (1.0 - dry), 3.5, 101, cell=0.8, min_area=0.6)
        (dry_parts if dry > 0.6 else green_parts).append(clumps)
    if vacant_zone is not None and not vacant_zone.is_empty:
        dry_parts.append(noise_patches(vacant_zone, 0.5, 5.0, 111, cell=0.8, min_area=0.6))
        green_parts.append(noise_patches(vacant_zone, 0.1 + 0.15 * (1.0 - dry), 3.0, 121, cell=0.8, min_area=0.5))
    out = {}
    for name, parts in (("scrub", dry_parts), ("grass", green_parts)):
        parts = [p for p in parts if p is not None and not p.is_empty]
        if parts:
            out[name] = unary_union(parts)
    if "scrub" in out and "grass" in out:
        out["grass"] = out["grass"].difference(out["scrub"])  # al mismo alto: que no se pisen
    return {name: geom for name, geom in out.items() if not geom.is_empty}


def weed_colour(dry: float) -> np.ndarray:
    """Tono (lineal) de las matas de maleza: verde con poca sequedad, paja con mucha."""
    green, straw = np.array([0.5, 0.62, 0.5]), np.array([0.95, 0.6, 0.7])  # la lámina ya es verde amarillenta
    return np.clip(green + (straw - green) * float(np.clip(dry, 0, 1)), 0, 1).astype(np.float32)


LITTER_PIECES = (  # (largo, ancho, color lineal): papel, bolsa, lata, botella, envoltorio, cartón
    (0.22, 0.16, (0.78, 0.78, 0.74)), (0.32, 0.24, (0.72, 0.78, 0.84)), (0.12, 0.07, (0.62, 0.12, 0.1)),
    (0.26, 0.07, (0.14, 0.32, 0.16)), (0.14, 0.1, (0.85, 0.7, 0.2)), (0.4, 0.3, (0.46, 0.36, 0.24)),
)  # fmt: skip


def litter_model(variant: int = 0) -> dict[str, MeshBuilder]:
    """Basura liviana: unos pocos papeles, bolsas, latas y envases tirados en menos de un metro."""
    rng = np.random.default_rng(900 + variant)
    m = MeshBuilder()
    count = 3 + variant % 2
    for k in range(count):
        length, width, colour = LITTER_PIECES[(k + variant * 2) % len(LITTER_PIECES)]
        cx, cy = rng.uniform(-0.45, 0.45, 2)
        ang = rng.uniform(0, math.pi)
        c, s = math.cos(ang), math.sin(ang)
        hx, hy = length / 2, width / 2
        local = np.array([[-hx, -hy], [hx, -hy], [hx, hy], [-hx, hy]])
        xy = local @ np.array([[c, s], [-s, c]]) + [cx, cy]
        lift = 0.012 + 0.006 * k
        z = lift + np.array([0.0, rng.uniform(0, 0.03), rng.uniform(0, 0.02), 0.0])  # arrugado: no queda plano
        shade = np.asarray(colour) * rng.uniform(0.85, 1.05)
        m.add(np.column_stack([xy, z]), [0.0, 0.0, 1.0], [0, 1, 2, 0, 2, 3], local / max(length, width), np.clip(shade, 0, 1))
    return {"props": m}


def chunk_zones(patches: dict, names: list, base: str, cell_box, seen: dict, irrigated_zone, vacant_zone, urban: bool):
    """Pasto, tierra y sitios eriazos de una baldosa ya repartida en parches (índice de suelo -> geometría).

    ``seen``: la parte de cada parche que salió de la imagen y no de OSM. En la ciudad, la tierra pelada que solo
    muestra la imagen (de más de 60 m²) se trata como sitio eriazo. Devuelve (pasto, regado, tierra, eriazo)."""
    covered = unary_union(list(patches.values())) if patches else Polygon()
    rest = cell_box.difference(covered) if not covered.is_empty else cell_box

    def of(*kinds):
        parts = [g for i, g in patches.items() if names[i] in kinds]
        if base in kinds:
            parts.append(rest)
        return unary_union(parts) if parts else Polygon()

    grass, dirt = of("grass"), of("dirt", "sand")
    empty = []
    if vacant_zone is not None and not vacant_zone.is_empty:
        empty.append(vacant_zone.intersection(cell_box))
    if urban:
        for i, g in seen.items():
            if names[i] in ("dirt", "sand"):
                empty += [p for p in polygons_of(g) if p.area >= 60.0]
    empty = unary_union(empty).intersection(cell_box) if empty else Polygon()
    if not empty.is_empty:
        dirt = dirt.difference(empty)
    watered = irrigated_zone.intersection(cell_box) if irrigated_zone is not None and not irrigated_zone.is_empty else None
    return grass, watered, dirt, empty


# ---------------------------------------------------------------- senderos


def _hash(*values) -> float:
    return (zlib.crc32(repr(values).encode()) & 0xFFFFFF) / float(0x1000000)


def _bow(a, b, corner, pull: float = 0.25, steps: int = 6) -> LineString:
    """Atajo un poco curvo hacia la esquina, como lo deja el paso de la gente."""
    a, b, corner = np.asarray(a), np.asarray(b), np.asarray(corner)
    ctrl = (a + b) / 2 + pull * (corner - (a + b) / 2)
    t = np.linspace(0, 1, steps)[:, None]
    pts = (1 - t) ** 2 * a + 2 * (1 - t) * t * ctrl + t**2 * b
    return LineString(pts)


def shortcuts(walks: list, allowed, share: float = 0.55, leg: float = 9.0, limit: int = 80, reach: float = 22.0) -> list[LineString]:
    """Atajos que marca la gente al pisar el pasto: entre dos tramos de camino que doblan en ángulo (se corta la
    esquina) y desde un camino que termina a pocos metros de otro. Solo por donde todo el atajo cabe en ``allowed``."""
    if not walks or allowed is None or allowed.is_empty:
        return []
    shapely.prepare(allowed)
    lines = [g for g in polygons_of_lines(unary_union(walks)) if g.length > 0.5]
    legs: dict[tuple, list] = {}
    for line in lines:
        coords = np.asarray(line.coords)[:, :2]
        for i in range(len(coords)):
            key = (round(coords[i, 0], 1), round(coords[i, 1], 1))
            if i + 1 < len(coords):
                legs.setdefault(key, []).append(LineString(coords[i:]))
            if i > 0:
                legs.setdefault(key, []).append(LineString(coords[: i + 1][::-1]))
    out: list[LineString] = []
    for key, here in sorted(legs.items()):
        if len(out) >= limit:
            break
        if len(here) < 2:
            continue
        heading = [math.atan2(*(np.asarray(g.coords[1]) - np.asarray(g.coords[0]))[::-1]) for g in here]
        order = np.argsort(heading)
        for a_i, b_i in zip(order, np.roll(order, -1)):
            gap = (heading[b_i] - heading[a_i]) % (2 * math.pi)
            if not math.radians(40) <= gap <= math.radians(125):
                continue
            ga, gb = here[a_i], here[b_i]
            d = min(leg, ga.length * 0.8, gb.length * 0.8)
            if d < 4.0 or _hash(key, round(gap, 2)) >= share:
                continue
            path = _bow(ga.interpolate(d).coords[0], gb.interpolate(d).coords[0], key)
            if allowed.contains(path):
                out.append(path)
    # Caminos que terminan cerca de otro: se sigue de largo por el pasto.
    ends = [(line, end) for line in lines for end in (line.coords[0], line.coords[-1]) if len(legs.get((round(end[0], 1), round(end[1], 1)), ())) == 1]
    if ends and len(out) < limit:
        tree = shapely.STRtree(lines)
        for line, end in ends:
            if len(out) >= limit:
                break
            p = shapely.Point(end[:2])
            best = None
            for j in tree.query(p.buffer(reach)):
                other = lines[j]
                if other is line or other.distance(p) < 0.5 or other.touches(line) or other.intersects(line):
                    continue
                dist = other.distance(p)
                if 2.5 < dist <= reach and (best is None or dist < best[0]):
                    best = (dist, other)
            if best is None or _hash(round(end[0], 1), round(end[1], 1)) >= share + 0.25:
                continue
            target = best[1].interpolate(best[1].project(p))
            path = LineString([end[:2], target.coords[0]])
            if allowed.contains(path):
                out.append(path)
    return out


def polygons_of_lines(geom) -> list[LineString]:
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom]
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(polygons_of_lines(g))
    return out


def trail_shapes(lines: list, width: float = 1.0):
    """Huellas de tierra de los atajos: angostas, con las puntas redondas y el borde ondulado."""
    if not lines:
        return Polygon()
    worn = unary_union([line.buffer(width / 2, quad_segs=3) for line in lines])
    return warp(worn, amp=0.14, scale=2.2, salt=131, spacing=0.4)
