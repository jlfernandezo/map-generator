"""Suelo con texturas de catálogo.

La imagen satelital no se pega sobre el terreno: solo se *lee* para saber qué hay en cada
punto (pasto, tierra, arena, pavimento…) donde OpenStreetMap no lo dice. El suelo se pinta
después con texturas propias, sin árboles, autos ni sombras impresos.

Orden de decisión para cada punto:

1. Un área de OSM con material conocido (parque, playa, plaza, cultivo…).
2. Lo que se ve en la imagen satelital cerca de ese punto, ignorando edificios, calles y sombras.
3. El suelo por omisión de la zona: pavimento en ciudad, el más común en el resto.
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import textures
from .layers import polygons_of

CLASSES = textures.GROUND_CLASSES
INDEX = {name: i for i, name in enumerate(CLASSES)}
UNKNOWN = 255
NATURAL = ("grass", "forest", "scrub", "farmland", "dirt", "sand", "rock")  # toman el tono del lugar


def classify_satellite(rgb: np.ndarray, urban: bool) -> np.ndarray:
    """Material que sugiere cada píxel de la imagen (índice en ``CLASSES`` o ``UNKNOWN``)."""
    soft = np.asarray(Image.fromarray(rgb).filter(ImageFilter.GaussianBlur(1.5)), dtype=np.float32)
    r, g, b = soft[..., 0], soft[..., 1], soft[..., 2]
    high, low = soft.max(axis=-1), soft.min(axis=-1)
    lum = soft.mean(axis=-1)
    sat = (high - low) / (high + 1.0)
    green = 2 * g - r - b
    out = np.full(lum.shape, UNKNOWN, dtype=np.uint8)
    grey = (sat < 0.12) & (lum >= 70)
    out[grey] = INDEX["paved" if urban else "rock"]
    warm = (r >= g) & (g >= b) & (sat >= 0.12) & (lum >= 70)
    # En ciudad, un tono cálido y apagado casi siempre es pavimento o un techo, no tierra.
    out[warm] = INDEX["paved"] if urban else INDEX["dirt"]
    # Tierra a la vista: color marcado pero no rojizo (lo rojizo en ciudad suele ser teja o baldosa).
    out[warm & (sat >= 0.28) & ((r < g * 1.2) | (not urban))] = INDEX["dirt"]
    if not urban:
        # Arena: clara y cálida. En ciudad eso mismo suele ser un pavimento claro, y la arena la marca OSM (playas).
        out[warm & (lum > 150)] = INDEX["sand"]
    if not urban:
        out[(g >= r * 0.97) & (g > b * 1.18) & (green > 4) & (sat >= 0.12) & (lum >= 60)] = INDEX["scrub"]
    # Vegetación: verde con poco azul. Una sombra verdosa (azul alto) no cuenta.
    out[(g >= r * 1.04) & (g > b * 1.22) & (green > 14) & (lum >= 45)] = INDEX["grass"]
    if not urban:
        out[(lum > 232) & (sat < 0.06)] = INDEX["snow"]
    out[canopy(rgb, strict=urban)] = INDEX["forest"]
    return out


def _box(values: np.ndarray, radius: int) -> np.ndarray:
    """Promedio en una ventana cuadrada de lado 2·radius + 1 (los bordes se repiten)."""
    size = 2 * radius + 1
    padded = np.pad(values.astype(np.float64), radius + 1, mode="edge")[:-1, :-1]
    total = padded.cumsum(axis=0).cumsum(axis=1)
    h, w = values.shape
    window = total[size:, size:] - total[:-size, size:] - total[size:, :-size] + total[:-size, :-size]
    return (window[:h, :w] / size**2).astype(np.float32)


def canopy(rgb: np.ndarray, radius: int = 4, strict: bool = False) -> np.ndarray:
    """Copas de árboles: verde oscuro y rugoso (luces y sombras mezcladas), a diferencia del pasto, que es liso."""
    raw = rgb.astype(np.float32)
    lum = raw.mean(axis=-1)
    mean = _box(lum, radius)
    rough = np.sqrt(np.maximum(_box(lum * lum, radius) - mean * mean, 0.0))
    r, g, b = (_box(raw[..., k], radius) for k in range(3))
    if strict:
        # En ciudad las sombras entre edificios también son oscuras y rugosas: se exige un verde claro.
        return (rough > 13.0) & (mean < 84.0) & (g >= r * 1.06) & (g > b * 1.3)
    return (rough > 13.0) & (mean < 84.0) & (g >= r) & (g > b * 1.18)


def _blur(mask: np.ndarray, radius: float) -> np.ndarray:
    return np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32) / 255.0


def fill_votes(classes: np.ndarray, px_per_m: float, default: int) -> np.ndarray:
    """Limpia el ruido y rellena lo desconocido con lo que hay cerca.

    Cada punto toma el material más votado a unos 4 m; si ahí no hay datos, a unos 20 m;
    si tampoco, el suelo por omisión.
    """
    present = [c for c in np.unique(classes) if c != UNKNOWN]
    result = np.full(classes.shape, default, dtype=np.uint8)
    if not present:
        return result
    for radius, need in ((20.0 * px_per_m, 0.02), (4.0 * px_per_m, 0.2)):
        votes = np.stack([_blur(classes == c, radius) for c in present])
        total = votes.sum(axis=0)
        best = np.asarray(present, dtype=np.uint8)[votes.argmax(axis=0)]
        result = np.where(total > need, best, result)
    return result


class Painter:
    """Dibuja geometrías locales (metros) en una imagen del rectángulo dado; arriba es el norte."""

    def __init__(self, x0: float, y0: float, x1: float, y1: float, size: int, fill: int = 0):
        self.x0, self.y1 = x0, y1
        self.scale = size / (x1 - x0)
        self.image = Image.new("L", (size, int(round((y1 - y0) * self.scale))), fill)
        self.draw = ImageDraw.Draw(self.image)

    def _px(self, coords) -> list[tuple[float, float]]:
        pts = np.asarray(coords, dtype=float)[:, :2]
        return list(zip(((pts[:, 0] - self.x0) * self.scale).tolist(), ((self.y1 - pts[:, 1]) * self.scale).tolist()))

    def polygon(self, geom, value: int, restore=None) -> None:
        for poly in polygons_of(geom):
            self.draw.polygon(self._px(poly.exterior.coords), fill=value)
            for hole in poly.interiors:
                # Un hueco vuelve a lo que había: se aproxima con el valor de fondo.
                if restore is not None:
                    self.draw.polygon(self._px(hole.coords), fill=restore)

    def line(self, geom, width_m: float, value: int) -> None:
        for part in getattr(geom, "geoms", [geom]):
            if part.geom_type == "LineString" and len(part.coords) >= 2:
                self.draw.line(self._px(part.coords), fill=value, width=max(1, int(round(width_m * self.scale))))

    def array(self) -> np.ndarray:
        return np.asarray(self.image)


def class_map(sat_rgb, x0, y0, x1, y1, osm_areas, blocked_polys, blocked_lines, urban: bool, default: int) -> tuple[np.ndarray, np.ndarray]:
    """Material de cada punto del rectángulo.

    ``sat_rgb``: imagen de referencia del rectángulo (o ``None``). ``osm_areas``: lista de
    (geometría, material) ya ordenada de mayor a menor. ``blocked_*``: edificios y calles,
    que tapan el suelo en la imagen y no deben opinar.
    Devuelve (mapa de materiales, puntos donde la imagen opinó de verdad, puntos tapados, copas de árboles vistas,
    puntos decididos por un área de OSM).
    """
    size = sat_rgb.shape[1] if sat_rgb is not None else 256
    if sat_rgb is not None and sat_rgb.shape[0] != size:
        # Un cuadrado local no es cuadrado exacto en Mercator: el recorte puede traer una fila de más o de menos.
        sat_rgb = np.asarray(Image.fromarray(np.asarray(sat_rgb, dtype=np.uint8)).resize((size, size), Image.BILINEAR))
    px_per_m = size / (x1 - x0)
    block = Painter(x0, y0, x1, y1, size)
    for poly in blocked_polys:
        block.polygon(poly.buffer(3.0), 1)  # los edificios se ven inclinados: se ignora también su borde
    for line, width in blocked_lines:
        block.line(line, width, 1)
    hidden = block.array() > 0
    if sat_rgb is not None:
        seen = np.where(hidden, UNKNOWN, classify_satellite(sat_rgb, urban))
    else:
        seen = np.full(hidden.shape, UNKNOWN, dtype=np.uint8)
    trees = seen == INDEX["forest"]
    if urban:
        seen = np.where(trees, INDEX["grass"], seen)  # bajo un árbol de ciudad hay pasto o un alcorque, no suelo de bosque
    resolved = fill_votes(seen, px_per_m, default)
    forced = Painter(x0, y0, x1, y1, size, UNKNOWN)
    for geom, name in osm_areas:
        forced.polygon(geom, INDEX[name], restore=UNKNOWN)
    forced_arr = forced.array()
    final = np.where(forced_arr != UNKNOWN, forced_arr, resolved)
    return final, seen != UNKNOWN, hidden, trees, forced_arr != UNKNOWN


def local_tones(samples: dict[int, list[np.ndarray]], strength: float = 0.6, limit: float = 45.0) -> dict[int, np.ndarray]:
    """Cuánto correr el color de cada suelo natural hacia el que se ve en el lugar.

    Así el pasto sale amarillento en zonas secas y la tierra rojiza donde lo es, sin copiar la foto.
    """
    shifts = {}
    for index, parts in samples.items():
        name = CLASSES[index]
        if name not in NATURAL or not parts:
            continue
        seen = np.median(np.concatenate(parts), axis=0)
        base = np.asarray(textures.GROUND_BASE[name], dtype=np.float32)
        shifts[index] = np.clip((seen - base) * strength, -limit, limit).astype(np.float32)
    return shifts


def paint(classes: np.ndarray, out_px: int, origin_px: tuple[int, int], tones: dict[int, np.ndarray], soft_px: float = 1.2,
          rough: float = 0.0, *, tiles=None, pixel=.3, dry=0.) -> Image.Image:
    """Textura final: cada material con su baldosa de catálogo, con bordes suaves entre materiales.

    ``origin_px`` es la posición de la esquina noroeste en píxeles del mapa completo, para que
    las baldosas continúen sin costuras de una porción de terreno a la siguiente. Con ``rough`` (0..1) el paso
    entre suelos naturales es más ancho y su borde, irregular (ruido del mundo; ver ``mapgen.soil``).
    """
    h = int(round(classes.shape[0] * out_px / classes.shape[1]))
    out = np.zeros((h, out_px, 3), dtype=np.float32)
    total = np.zeros((h, out_px, 1), dtype=np.float32)
    present = np.unique(classes)
    if rough > 0 and len(present) > 1:
        from .soil import fbm

        gx, gy = np.meshgrid(np.arange(out_px, dtype=np.float64) + origin_px[0], np.arange(h, dtype=np.float64) + origin_px[1])
    from .ground_finish import field, lattice
    # Irregular variation uses global pixel centres, independent of chunk size.
    x = (np.arange(out_px, dtype="f")[None,:] + origin_px[0] + .5)*pixel
    y = (np.arange(h, dtype="f")[:,None] + origin_px[1] + .5)*pixel
    broad = field(x / 29, y / 29, 733)
    mid = field(x / 4.7, y / 4.7, 768)
    fine = lattice(x/pixel, y/pixel, 773)
    for index in present:
        natural = CLASSES[int(index)] in NATURAL or CLASSES[int(index)] == "gravel"
        mask = Image.fromarray(((classes == index) * 255).astype(np.uint8))
        if len(present) > 1:
            mask = mask.filter(ImageFilter.GaussianBlur(soft_px * (4.0 if rough > 0 and natural else 1.0)))
        weight = np.asarray(mask.resize((out_px, h), Image.BILINEAR), dtype=np.float32)[..., None] / 255.0
        if rough > 0 and len(present) > 1 and natural:
            jitter = fbm(gx, gy, 24.0, 151 + int(index)).astype(np.float32)[..., None]
            weight = np.clip(weight + 4 * weight * (1 - weight) * rough * jitter, 0., 1.)
        name = CLASSES[int(index)]
        tile = (tiles or {}).get(name)
        if tile is None:
            tile = textures.ground_tile(name)
        n = tile.shape[0]
        rows = (np.arange(h) + origin_px[1]) % n
        cols = (np.arange(out_px) + origin_px[0]) % n
        layer = tile[np.ix_(rows, cols)]
        layer = layer + (broad * 12 + mid * 10 + fine * 6)[..., None]
        if name in ("grass", "scrub") and dry:
            layer += (dry * np.clip(.5 + broad*.45 + mid*.28, 0, 1))[...,None] * [53., 15., -9.]
        if int(index) in tones:
            layer = layer + tones[int(index)]
        out += layer * weight
        total += weight
    out /= np.maximum(total, 1e-3)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), mode="RGB")


# ---------------------------------------------------------------- techos


def roof_kind(tags: dict, seen: np.ndarray | None, pitched: bool) -> str:
    """Tipo de techo del catálogo: por etiqueta de OSM o por el color que se ve desde arriba."""
    material = (tags.get("roof:material") or "").lower()
    for word, kind in (("tile", "tiles"), ("metal", "metal"), ("tin", "metal"), ("zinc", "metal"), ("copper", "metal"), ("slate", "slate"), ("stone", "slate")):
        if word in material:
            return kind
    if any(word in material for word in ("grass", "plant", "sedum", "green", "vegetat")):
        return "green"
    if material in ("tar_paper", "asphalt", "bitumen", "roofing_felt", "membrane", "pvc", "plastic", "epdm"):
        return "membrane"
    if material in ("concrete", "paving_stones", "concrete_tiles"):
        return "pavers"
    if material == "gravel":
        return "flat"
    if seen is not None:
        r, g, b = (float(v) for v in seen)
        lum = (r + g + b) / 3
        if r > g * 1.12 and r > b * 1.25:
            return "tiles"
        if pitched:
            return "metal" if lum > 150 else "slate" if lum < 95 else "tiles"
    return "tiles" if pitched else "flat"


FLAT_FINISHES = ("flat", "membrane", "cool", "pavers", "green")  # grava, membrana, membrana blanca, baldosas, techo verde


def flat_finish(tags: dict, area: float, style: str, warm: bool, pick: float) -> str:
    """Acabado de un techo plano sin ``roof:material``: según el uso, el tamaño y el clima.

    Las naves, el comercio y las oficinas grandes llevan membrana (blanca en clima cálido, para el calor);
    la vivienda baja, a veces, una terraza de baldosas; el resto, grava."""
    if tags.get("roof:garden") == "yes" or tags.get("roof:green") == "yes":
        return "green"
    if area >= 1200.0 and style in ("industrial", "retail", "office", "institutional"):
        return "cool" if warm else "membrane"
    if style in ("residential", "brick") and area < 1500.0 and pick < 0.45:
        return "pavers"
    if area >= 600.0 and pick < 0.35:
        return "cool" if warm else "membrane"
    return "flat"


ROOF_WHITEST = 200.0  # brillo (sRGB) de un techo blanco ya expuesto al polvo; el hormigón, algo menos


def roof_tint(seen: np.ndarray | None, kind: str) -> np.ndarray:
    """Color del techo (lineal, para COLOR_0), a partir del que se ve en la imagen."""
    fallback = {"tiles": (176, 96, 70), "metal": (168, 172, 176), "slate": (92, 96, 104), "flat": (150, 150, 148), "membrane": (118, 120, 124),
                "cool": (222, 222, 216), "pavers": (176, 170, 160), "green": (104, 128, 70), "shingles": (84, 82, 80),
                "concrete": (192, 190, 184), "thatch": (150, 124, 80), "glass": (150, 170, 180)}[kind]  # fmt: skip
    colour = np.asarray(fallback, dtype=np.float32)
    if seen is not None:
        # Lo que se ve trae sombras y suciedad: se mezcla con el color típico del material y se aclara si quedó muy oscuro.
        colour = 0.65 * np.asarray(seen, dtype=np.float32) + 0.35 * colour
        colour *= max(1.0, 80.0 / max(1.0, float(colour.mean())))
    # Ni la membrana blanca sigue blanca: al par de años refleja cerca del 60 % (sRGB 200), y al sol se quemaba.
    colour *= min(1.0, (ROOF_WHITEST - 28.0 * (kind == "concrete")) / max(1.0, float(colour.mean())))
    srgb = np.clip(colour, 0, 255) / 255.0
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    return np.clip(linear / textures.ROOF_BRIGHTNESS, 0.04, 1.0).astype(np.float32)


def trees_from_canopy(trees: np.ndarray, x0: float, y0: float, x1: float, y1: float, spacing: float, rng: np.random.Generator) -> np.ndarray:
    """Posiciones (x, y) para plantar árboles donde la imagen muestra copas: una grilla con desorden."""
    h, w = trees.shape
    xs = np.arange(x0 + spacing / 2, x1, spacing)
    ys = np.arange(y0 + spacing / 2, y1, spacing)
    gx, gy = np.meshgrid(xs, ys)
    gx = gx + rng.uniform(-0.35, 0.35, gx.shape) * spacing
    gy = gy + rng.uniform(-0.35, 0.35, gy.shape) * spacing
    px = np.clip(((gx - x0) / (x1 - x0) * w).astype(int), 0, w - 1)
    py = np.clip(((y1 - gy) / (y1 - y0) * h).astype(int), 0, h - 1)
    keep = trees[py, px]
    return np.column_stack([gx[keep], gy[keep]])


def regions(mask: np.ndarray, x0: float, y0: float, x1: float, y1: float, min_area: float = 20.0):
    """Convierte una máscara (arriba es el norte) en polígonos de bordes redondeados, en metros."""
    from shapely.geometry import box
    from shapely.ops import unary_union

    h, w = mask.shape
    step = max(1, int(round(2.0 * w / (x1 - x0))))  # celdas de ~2 m: suficiente para una mancha de suelo
    if step > 1:
        hh, ww = h // step * step, w // step * step
        mask = mask[:hh, :ww].reshape(hh // step, step, ww // step, step).mean(axis=(1, 3)) >= 0.5
        h, w = mask.shape
    sx, sy = (x1 - x0) / w, (y1 - y0) / h
    cells = []
    for row in range(h):
        line = np.concatenate([[False], mask[row], [False]])
        edges = np.flatnonzero(line[1:] != line[:-1])
        top = y1 - row * sy
        for start, end in zip(edges[::2], edges[1::2]):
            cells.append(box(x0 + start * sx, top - sy, x0 + end * sx, top))
    if not cells:
        return None
    merged = unary_union(cells)
    soft = max(sx, sy) * 1.2
    # Cerrar y abrir: borra los dientes de sierra de la grilla y las manchas mínimas.
    merged = merged.buffer(soft, quad_segs=3).buffer(-2 * soft, quad_segs=3).buffer(soft, quad_segs=3).simplify(soft * 0.35)
    parts = [p for p in polygons_of(merged) if p.area >= min_area]
    return unary_union(parts) if parts else None


# ---------------------------------------------------------------- manchas reales del suelo

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


class SatShade:
    """Luz, sombra y tono del suelo según la imagen satelital, a escala de pocos metros.

    La textura de catálogo es pareja: un estacionamiento o una explanada de cientos de metros sale de un solo tono.
    En la imagen se ve lo que la rompe (el pavimento gastado o recién hecho, manchas, tierra suelta, pasto ralo, la
    sombra de los árboles). Por cada punto del suelo se compara el color de la imagen, suavizado, con el típico de
    ese suelo en el lugar: se aclara u oscurece la textura en esa proporción y se corre un poco su tono, con topes.
    Donde la imagen no ve el suelo (bajo un edificio o una calle) no cambia nada.
    """

    def __init__(self, blur_m: float = 2.5, strength: float = 1.0, low: float = 0.6, high: float = 1.3, hue: float = 0.14):
        self.tiles: list[tuple[tuple, np.ndarray, np.ndarray]] = []
        self.ref: dict[str, np.ndarray] = {}
        self.blur_m, self.strength, self.low, self.high, self.hue = blur_m, strength, low, high, hue

    def add(self, sat: np.ndarray, hidden: np.ndarray, rect: tuple) -> None:
        sat = np.asarray(sat, dtype=np.float32)
        size = hidden.shape[1]
        if sat.shape[:2] != hidden.shape:
            sat = np.asarray(Image.fromarray(sat.astype(np.uint8)).resize((size, hidden.shape[0]), Image.BILINEAR), dtype=np.float32)
        seen = (~hidden).astype(np.float32)
        radius = max(1, int(round(self.blur_m * size / (rect[2] - rect[0]))))
        # Promedio solo sobre lo que se ve: el borde de un edificio no oscurece el suelo de al lado.
        wsum = _box(_box(seen, radius), radius)
        rgb = np.stack([_box(_box(sat[..., k] * seen, radius), radius) for k in range(3)], axis=-1)
        smooth = np.where(wsum[..., None] > 0.05, rgb / np.maximum(wsum, 1e-3)[..., None], 0.0).astype(np.float32)
        self.tiles.append((rect, smooth, np.clip((wsum - 0.3) / 0.5, 0.0, 1.0)))

    def set_reference(self, name: str, colour) -> None:
        """Color típico de ``name`` en la imagen (la mediana de lo que se clasificó así)."""
        colour = np.asarray(colour, dtype=np.float32)
        if float(colour @ LUMA) > 8.0:
            self.ref[name] = colour

    def __call__(self, x: np.ndarray, y: np.ndarray, kind: str) -> np.ndarray | None:
        """Multiplicador (N, 3) del color de cada punto, o None si no hay con qué comparar ese suelo."""
        ref = self.ref.get(kind)
        if ref is None or not self.tiles:
            return None
        ref_l = float(ref @ LUMA)
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        out = np.ones((len(x), 3), dtype=np.float32)
        done = np.zeros(len(x), dtype=bool)
        for (x0, y0, x1, y1), smooth, weight in self.tiles:
            inside = ~done & (x >= x0) & (x < x1) & (y >= y0) & (y < y1)
            if not inside.any():
                continue
            h, w = weight.shape
            col = np.clip(((x[inside] - x0) / (x1 - x0) * w).astype(int), 0, w - 1)
            row = np.clip(((y1 - y[inside]) / (y1 - y0) * h).astype(int), 0, h - 1)
            seen = smooth[row, col]
            lum = np.maximum(seen @ LUMA, 1.0)
            light = np.clip((lum / ref_l) ** self.strength, self.low, self.high)
            tone = np.clip((seen / lum[:, None]) / (ref / ref_l), 1.0 - self.hue, 1.0 + self.hue)
            k = weight[row, col][:, None]
            out[inside] = 1.0 + (light[:, None] * tone - 1.0) * k
            done |= inside
        return out
