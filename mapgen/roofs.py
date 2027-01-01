"""Techos inclinados variados: forma, material, pendiente y dirección de cada techo.

Lo que dice OpenStreetMap manda (``roof:shape``, ``roof:material``, ``roof:colour``, ``roof:direction``,
``roof:orientation``). Si falta, se elige algo plausible según el tipo de edificio, el tamaño de la planta, el
clima del lugar y el tono del techo que se ve desde arriba, con una semilla por ``osm_id`` para que la misma
casa salga siempre igual. Las formas de dos pendientes (mansarda, holandés, ...) se arman como el mínimo de
varios planos: así cada agua es un plano exacto y el techo sale con pocos triángulos, alero y caballetes.
"""

from __future__ import annotations

import math
import re
import zlib

import numpy as np
from shapely.geometry import Polygon

# --------------------------------------------------------------------- formas

# Formas de varios planos que arma este módulo (las demás las arma ``layers.roof_profile``).
PLANE_SHAPES = ("gambrel", "mansard", "half-hipped", "saltbox")
# Formas en que importa hacia dónde corre la cumbrera (``roof:orientation`` / ``roof:direction``).
DIRECTED_SHAPES = ("gabled", "skillion", "round", "gambrel", "half-hipped", "saltbox")

GAMBREL_KNEE, GAMBREL_HEIGHT = 0.6, 0.62  # quiebre a 60 % del medio ancho desde el centro, a 62 % del alto
MANSARD_KNEE, MANSARD_HEIGHT = 0.28, 0.78  # el faldón empinado ocupa 28 % del medio ancho y sube 78 % del alto
HALF_HIP_HEIGHT = 0.6  # el hastial sube hasta 60 % del alto y arriba va el faldón chico
SALTBOX_RIDGE = 0.35  # la cumbrera corrida hacia un lado (fracción del medio ancho)

COMPASS = {name: i * 22.5 for i, name in enumerate("N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split())}


def _hash01(value: int, salt: int) -> float:
    return (zlib.crc32(f"{value}:{salt}".encode()) & 0xFFFFFF) / 0xFFFFFF


def _pick(options: list[tuple[str, float]], u: float) -> str:
    total = sum(w for _, w in options if w > 0)
    acc = 0.0
    for name, w in options:
        if w <= 0:
            continue
        acc += w / total
        if u < acc:
            return name
    return next(name for name, w in reversed(options) if w > 0)


def parse_direction(value) -> float | None:
    """Grados desde el norte, en sentido horario: ``"45"``, ``"45°"`` o un rumbo (``"NE"``)."""
    if value is None:
        return None
    text = str(value).strip().upper()
    if text in COMPASS:
        return COMPASS[text]
    match = re.match(r"^(-?\d+(?:\.\d+)?)", text)
    return float(match.group(1)) % 360.0 if match else None


def _rectangle(poly: Polygon):
    corners = np.asarray(poly.minimum_rotated_rectangle.exterior.coords)[:4]
    a, b = corners[1] - corners[0], corners[2] - corners[1]
    la, lb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if la < lb:
        a, b, la, lb = b, a, lb, la
    return corners.mean(axis=0), a / max(la, 1e-9), b / max(lb, 1e-9), la / 2, lb / 2


def axes(poly: Polygon, tags: dict | None = None, shape: str = "gabled"):
    """(centro, eje de la cumbrera, eje de la pendiente, medio largo de la cumbrera, medio ancho de la pendiente).

    Sin etiquetas la cumbrera corre a lo largo del lado largo de la planta. ``roof:orientation=across`` la pone a lo
    ancho; ``roof:direction`` (hacia dónde mira el agua) se ajusta al eje más cercano de la planta. En un techo de una
    sola agua el lado bajo queda hacia ``roof:direction``."""
    centre, long_axis, short_axis, half_long, half_short = _rectangle(poly)
    tags = tags or {}
    if shape not in DIRECTED_SHAPES:
        return centre, long_axis, short_axis, half_long, half_short
    ridge, slope, half_ridge, half_slope = long_axis, short_axis, half_long, half_short
    if str(tags.get("roof:orientation", "")).lower() == "across":
        ridge, slope, half_ridge, half_slope = short_axis, long_axis, half_short, half_long
    angle = parse_direction(tags.get("roof:direction"))
    if angle is not None:
        facing = np.array([math.sin(math.radians(angle)), math.cos(math.radians(angle))])
        if abs(facing @ long_axis) > abs(facing @ short_axis):
            ridge, slope, half_ridge, half_slope = short_axis, long_axis, half_short, half_long
        # El agua mira hacia abajo: el lado alto (+pendiente) queda al revés de ``roof:direction``.
        slope = -slope if slope @ facing > 0 else slope
        ridge = np.array([slope[1], -slope[0]])
    return centre, ridge, slope, half_ridge, half_slope


def planes(shape: str, a: float, b: float) -> list[tuple[float, float, float]] | None:
    """Planos del techo en coordenadas locales (u a lo largo de la cumbrera, v a lo ancho, en metros), como
    (cu, cv, c0): alto = alto total · (cu·u + cv·v + c0). El techo es el mínimo de esos planos."""
    if shape == "gambrel":
        k, h = GAMBREL_KNEE, GAMBREL_HEIGHT
        low, up = h / ((1 - k) * b), (1 - h) / (k * b)  # pendientes de los faldones bajo y alto
        return [(0.0, -low, low * b), (0.0, low, low * b), (0.0, -up, 1.0), (0.0, up, 1.0)]
    if shape == "mansard":
        k, h = MANSARD_KNEE, MANSARD_HEIGHT
        low, up = h / (k * b), (1 - h) / ((1 - k) * b)
        out = []
        for slope, base in ((low, 0.0), (up, h - up * k * b)):
            out += [(0.0, -slope, base + slope * b), (0.0, slope, base + slope * b), (-slope, 0.0, base + slope * a), (slope, 0.0, base + slope * a)]
        return out
    if shape == "half-hipped":
        h = HALF_HIP_HEIGHT
        return [(0.0, -1.0 / b, 1.0), (0.0, 1.0 / b, 1.0), (-1.0 / b, 0.0, h + a / b), (1.0 / b, 0.0, h + a / b)]
    if shape == "saltbox":
        r = SALTBOX_RIDGE * b
        return [(0.0, 1.0 / (b + r), b / (b + r)), (0.0, -1.0 / (b - r), b / (b - r))]
    return None


def default_rise(shape: str, half_slope: float, pitch: float) -> float:
    """Alto de un techo de varios planos sin ``roof:height``: la mansarda y el holandés son altos (casi un piso)."""
    if shape == "gambrel":
        return half_slope * 1.05
    if shape == "mansard":
        return min(half_slope * 0.9, 4.2)
    return half_slope * math.tan(math.radians(pitch))


def plane_profile(shape: str, poly: Polygon, tags: dict | None, rise: float):
    """Función xy -> alto sobre el alero para las formas de ``PLANE_SHAPES``."""
    centre, ridge, slope, a, b = axes(poly, tags, shape)
    coef = np.asarray(planes(shape, a, b), dtype=np.float64)

    def fn(xy: np.ndarray) -> np.ndarray:
        d = np.asarray(xy, dtype=np.float64).reshape(-1, 2) - centre
        u, v = d @ ridge, d @ slope
        z = np.min(coef[:, 0][None, :] * u[:, None] + coef[:, 1][None, :] * v[:, None] + coef[:, 2][None, :], axis=1)
        return rise * np.clip(z, -1.0, 1.0)

    return fn


def _clip(points: list, cu: float, cv: float, c0: float) -> list:
    """Recorta un polígono convexo (lista de (u, v)) al semiplano cu·u + cv·v + c0 <= 0."""
    out = []
    n = len(points)
    for i in range(n):
        p, q = points[i], points[(i + 1) % n]
        fp, fq = cu * p[0] + cv * p[1] + c0, cu * q[0] + cv * q[1] + c0
        if fp <= 0:
            out.append(p)
        if (fp < 0 < fq) or (fq < 0 < fp):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def plane_faces(shape: str, poly: Polygon, tags: dict | None = None, margin: float = 2.0) -> list[Polygon] | None:
    """Zona del plano donde manda cada agua (el plano más bajo), con un margen para el alero."""
    centre, ridge, slope, a, b = axes(poly, tags, shape)
    if a < 0.2 or b < 0.2:
        return None
    coef = planes(shape, a, b)
    big = [(-a - margin, -b - margin), (a + margin, -b - margin), (a + margin, b + margin), (-a - margin, b + margin)]
    out = []
    for i, pi in enumerate(coef):
        region = big
        for j, pj in enumerate(coef):
            if i != j and region:
                region = _clip(region, pi[0] - pj[0], pi[1] - pj[1], pi[2] - pj[2])
        if len(region) >= 3:
            face = Polygon([centre + u * ridge + v * slope for u, v in region])
            if face.area > 1e-3:
                out.append(face)
    return out or None


# ------------------------------------------------------------ forma sin etiqueta

NAVES = {"warehouse", "industrial", "hangar", "farm_auxiliary", "manufacture", "factory", "storage_tank_shed", "barn", "cowshed", "stable"}
SHEDS = {"shed", "garage", "garages", "carport_shed", "allotment_house", "greenhouse_shed"}
COLD = {"boreal", "subpolar", "alpine", "polar", "temperate", "arid_cold"}
WARM = {"tropical_wet", "tropical_dry", "arid_hot"}


def _square(poly: Polygon) -> bool:
    _, _, _, a, b = _rectangle(poly)
    return a / max(b, 1e-6) < 1.25


def _simple(poly: Polygon) -> bool:
    return poly.area / max(1.0, poly.minimum_rotated_rectangle.area) >= 0.6


def vary_shape(tags: dict, shape: str, poly: Polygon, height: float, osm_id: int, climate: str | None, house: bool) -> str:
    """Forma del techo cuando OSM no la dice: variantes plausibles de la que da la regla, con semilla por ``osm_id``.

    ``house``: la forma salió de la regla de las casas (tipo de casa o edificio sin tipo que parece casa)."""
    if tags.get("roof:shape"):
        return shape
    kind = tags.get("building") or tags.get("building:part") or ""
    u = _hash01(osm_id, 701)
    area = poly.area
    if house and shape in ("hipped", "gabled"):
        if area < 40.0 and _simple(poly):
            return _pick([("skillion", 0.45), (shape, 0.55)], u)  # anexo o pieza chica: una sola agua
        if shape == "hipped":
            options = [("hipped", 0.5), ("gabled", 0.26), ("half-hipped", 0.1)]
            options.append(("pyramidal", 0.14) if _square(poly) else ("hipped", 0.14))
        else:
            options = [("gabled", 0.6), ("half-hipped", 0.12), ("hipped", 0.13), ("saltbox", 0.07)]
            options.append(("gambrel", 0.08) if climate in COLD and area >= 70.0 else ("gabled", 0.08))
        return _pick(options, u)
    if shape != "flat" or not _simple(poly) or height > 15.0:
        return shape
    if kind in SHEDS and area <= 150.0:
        return _pick([("skillion", 0.4), ("gabled", 0.3), ("flat", 0.3)], u)
    if kind in NAVES and 120.0 <= area <= 2500.0:
        # Las naves suelen ser de dos aguas bajas o de bóveda (galpón); algunas, planas.
        arched = 0.15 if kind in ("hangar", "warehouse", "barn", "farm_auxiliary") else 0.05
        return _pick([("gabled", 0.45), ("round", arched), ("skillion", 0.1 if area < 400.0 else 0.0), ("flat", 0.4)], u)
    return shape


# -------------------------------------------------------------------- material

# Valor de ``roof:material`` -> tipo de techo del catálogo (ver ``textures.ROOF_KINDS``).
MATERIALS = {
    "roof_tiles": "tiles", "tile": "tiles", "tiles": "tiles", "clay": "tiles", "clay_tiles": "tiles", "terracotta": "tiles",
    "ceramic": "tiles", "concrete_tiles": "tiles", "brick": "tiles",
    "metal": "metal", "metal_sheet": "metal", "tin": "metal", "zinc": "metal", "steel": "metal", "aluminium": "metal",
    "aluminum": "metal", "iron": "metal", "corrugated_iron": "metal", "corrugated_metal": "metal", "copper": "metal", "lead": "metal",
    "eternit": "metal", "asbestos": "metal", "fibre_cement": "metal", "fiber_cement": "metal", "fibrocement": "metal",
    "slate": "slate", "stone": "slate",
    "asphalt_shingle": "shingles", "asphalt_shingles": "shingles", "shingle": "shingles", "shingles": "shingles",
    "wood": "shingles", "wooden": "shingles", "shake": "shingles", "shakes": "shingles",
    "tar_paper": "membrane", "asphalt": "membrane", "bitumen": "membrane", "roofing_felt": "membrane", "membrane": "membrane",
    "pvc": "membrane", "plastic": "membrane", "epdm": "membrane",
    "concrete": "concrete", "reinforced_concrete": "concrete", "cement": "concrete",
    "paving_stones": "pavers", "gravel": "flat",
    "glass": "glass", "polycarbonate": "glass", "acrylic_glass": "glass",
    "thatch": "thatch", "reed": "thatch", "straw": "thatch", "palm": "thatch", "palm_leaves": "thatch",
    "grass": "green", "plants": "green", "sedum": "green", "green": "green", "vegetation": "green", "turf": "green", "sod": "green", "moss": "green",
}  # fmt: skip
PITCHED_ONLY = {"tiles", "slate", "shingles", "thatch"}
# Lo que en un techo inclinado se ve distinto que en uno plano: el asfalto inclinado son tejuelas.
PITCHED_AS = {"membrane": "shingles"}


def observed_colour(samples, *, direct=False):
    """Median sRGB from usable interior pixels. Reject foliage and deep shadows."""
    rgb = np.asarray(samples, dtype=np.float32).reshape(-1, 3)
    if len(rgb) < 4:
        return None
    red, green, blue = rgb.T
    vegetation = (green > red * 1.08) & (green > blue * 1.10) & (2 * green - red - blue > 22)
    usable = ~vegetation & (rgb.mean(axis=1) >= 38) & (rgb.mean(axis=1) < 250)
    # A projected photograph cannot exclude individual contaminated pixels.
    if usable.sum() < max(4, len(rgb) * (.90 if direct else .4)):
        return None
    return np.median(rgb[usable], axis=0)


def fallback_colour(kind, osm_id):
    """Stable finish variation even for two untagged flat roofs of the same type."""
    bases = {"flat": (151, 149, 145), "pavers": (179, 161, 143),
             "membrane": (113, 118, 125), "cool": (198, 197, 191)}
    if kind not in bases:
        return palette_colour(kind, osm_id)
    return np.asarray(bases[kind], dtype=np.float32) * (.91 + .18 * _hash01(osm_id, 705))


def tagged_material(tags: dict, pitched: bool) -> str | None:
    """Tipo de techo según ``roof:material`` (o ``None`` si no lo dice o no se reconoce)."""
    value = str(tags.get("roof:material") or "").strip().lower().replace(" ", "_")
    if not value:
        if tags.get("roof:green") == "yes" or tags.get("roof:garden") == "yes" or tags.get("roof:type") in ("green", "garden"):
            return "green"
        return None
    kind = MATERIALS.get(value)
    if kind is None:
        for word, guess in (("tile", "tiles"), ("metal", "metal"), ("zinc", "metal"), ("slate", "slate"), ("shingle", "shingles"),
                            ("glass", "glass"), ("thatch", "thatch"), ("concrete", "concrete")):  # fmt: skip
            if word in value:
                kind = guess
                break
    if kind is None:
        return None
    if pitched:
        kind = PITCHED_AS.get(kind, kind)
    return kind


def looks(seen) -> tuple[float, float, bool]:
    """(brillo, saturación, ¿rojizo como teja?) del techo visto desde arriba."""
    r, g, b = (float(v) for v in seen)
    return (r + g + b) / 3.0, max(r, g, b) - min(r, g, b), r > g * 1.12 and r > b * 1.25


# Techo normal de una casa sin dato, por clima: (tipo, peso).
HOUSE_MATERIALS = {
    "tropical_wet": [("metal", 0.5), ("tiles", 0.42), ("concrete", 0.08)],
    "tropical_dry": [("metal", 0.45), ("tiles", 0.45), ("concrete", 0.1)],
    "arid_hot": [("tiles", 0.45), ("metal", 0.4), ("concrete", 0.15)],
    "arid_cold": [("metal", 0.5), ("tiles", 0.35), ("shingles", 0.15)],
    "mediterranean": [("tiles", 0.62), ("metal", 0.23), ("shingles", 0.15)],
    "subtropical": [("tiles", 0.55), ("metal", 0.25), ("shingles", 0.2)],
    "temperate": [("tiles", 0.42), ("shingles", 0.26), ("slate", 0.14), ("metal", 0.18)],
    "boreal": [("metal", 0.45), ("shingles", 0.3), ("tiles", 0.15), ("slate", 0.1)],
    "subpolar": [("metal", 0.55), ("shingles", 0.3), ("tiles", 0.15)],
    "alpine": [("metal", 0.4), ("shingles", 0.35), ("slate", 0.25)],
    "polar": [("metal", 0.7), ("shingles", 0.3)],
}  # fmt: skip


def material(tags: dict, seen, pitched: bool, area: float, style: str, osm_id: int, climate: str | None) -> str:
    """Tipo de techo: por ``roof:material``; si falta, por el tamaño, el uso, el tono visto desde arriba y el clima.

    Devuelve ``"flat"`` para un techo plano sin dato que no se distingue: ahí sigue ``ground.flat_finish``."""
    tagged = tagged_material(tags, pitched)
    if tagged is not None:
        return tagged
    kind = tags.get("building") or tags.get("building:part") or ""
    u = _hash01(osm_id, 702)
    big = area >= 600.0 or kind in NAVES or style == "industrial"
    if pitched:
        if big or kind in SHEDS:
            return "metal"  # las naves y los galpones casi nunca son de teja: zinc o planchas
        if kind in ("hut", "cabin") and climate in WARM and seen is None and u < 0.4:
            return "thatch"
        if seen is not None:
            lum, sat, red = looks(seen)
            if red:
                return "tiles"
            if lum >= 150.0 and sat < 30.0:
                return "metal"  # gris claro y parejo: zinc
            if lum < 95.0:
                return "slate" if style in ("brick", "monumental") or u < 0.3 else "shingles"
            if sat < 18.0:
                return "metal" if u < 0.5 else "tiles"  # gris medio: zinc viejo o teja de hormigón
            return "tiles"
        return _pick(HOUSE_MATERIALS.get(climate or "", [("tiles", 0.5), ("metal", 0.3), ("shingles", 0.2)]), u)
    if seen is not None:
        lum, sat, _ = looks(seen)
        if lum >= 150.0 and sat < 28.0 and area < 1500.0 and style not in ("industrial", "retail", "office"):
            return "concrete"  # losa de hormigón clara, la de tantas casas y bloques bajos
    elif climate in WARM and style in ("residential", "brick") and area < 600.0 and u < 0.4:
        return "concrete"
    return "flat"


# -------------------------------------------------------------------- pendiente

def pitch(shape: str, kind: str, base: float, osm_id: int) -> float:
    """Pendiente (grados) de un techo sin ``roof:angle``: depende del material y varía un poco de casa en casa."""
    jitter = (_hash01(osm_id, 703) - 0.5) * 8.0
    if shape == "round":
        return 27.0 + jitter * 0.5
    if kind == "metal":
        value = min(base, 20.0) * 0.65 + 2.0  # zinc y planchas: pendiente baja
    elif kind == "shingles":
        value = max(base, 30.0) + 2.0
    elif kind == "slate":
        value = max(base, 35.0) + 3.0
    elif kind == "thatch":
        value = 45.0
    elif kind == "glass":
        value = 22.0
    else:
        value = base
    return float(np.clip(value + jitter, 8.0, 55.0))


# -------------------------------------------------------------------- color

# Colores típicos (sRGB) cuando no hay imagen de dónde leer el techo: varían de casa en casa.
PALETTES = {
    "tiles": [(178, 92, 64), (160, 78, 52), (190, 112, 76), (132, 72, 56), (110, 104, 100), (150, 66, 48)],
    "metal": [(170, 174, 178), (150, 154, 158), (182, 60, 46), (122, 130, 139), (70, 96, 140), (128, 132, 136)],
    "shingles": [(78, 78, 80), (96, 86, 76), (60, 62, 66), (112, 100, 86), (72, 86, 78)],
    "slate": [(84, 90, 100), (96, 100, 108), (74, 78, 88)],
    "concrete": [(196, 194, 188), (180, 178, 172), (206, 202, 192)],
    "thatch": [(150, 124, 80), (128, 106, 70), (166, 140, 96)],
    "glass": [(150, 172, 182), (130, 156, 170)],
}  # fmt: skip


def palette_colour(kind: str, osm_id: int) -> np.ndarray | None:
    """Un color plausible (sRGB 0..255) para un techo de ``kind`` sin imagen, elegido con semilla."""
    options = PALETTES.get(kind)
    if not options:
        return None
    return np.asarray(options[int(_hash01(osm_id, 704) * len(options)) % len(options)], dtype=np.float32)


# Rugosidad y metal de cada tipo de techo generado (sin textura de catálogo).
SURFACE = {"metal": (0.45, 0.35), "cool": (0.75, 0.0), "glass": (0.12, 0.25), "concrete": (0.92, 0.0), "shingles": (0.95, 0.0), "thatch": (1.0, 0.0)}


def surface(kind: str) -> tuple[float, float]:
    return SURFACE.get(kind, (0.9, 0.0))


RELIEF = {"metal": 1.6, "shingles": 1.4, "thatch": 1.8, "concrete": 0.6, "glass": 0.8}  # con mapa de normales


def generated_material(kind: str) -> dict:
    """Material de techo generado por código (sin textura de catálogo): imagen, rugosidad, metal, tamaño y, en las
    láminas con relieve (calamina ondulada, tejuela, paja), un mapa de normales sacado de la misma imagen."""
    import io

    from PIL import Image

    from . import catalog, textures

    image = textures.roof_texture(kind)
    roughness, metallic = surface(kind)
    spec = dict(image=image, repeat=True, roughness=roughness, metallic=metallic, size_m=textures.ROOF_SIZES.get(kind, 4.0))
    if kind in RELIEF:
        grey = np.asarray(Image.open(io.BytesIO(image)).convert("L"), dtype=np.float32)
        spec["normal_image"] = catalog.normal_from_height(grey, strength=RELIEF[kind])
    return spec
