"""Qué tipo de fachada lleva cada edificio: material (ladrillo, hormigón), variante de ventanas y balcones.

Se decide con lo que diga OSM (``building``, ``building:levels``, ``start_date``, ``building:material``) y, donde
no alcanza, con una semilla por ``osm_id``: la misma ciudad da siempre lo mismo. Las láminas están en
``mapgen.facades``; aquí solo se elige. Nada depende de un lugar: son reglas de cómo se construye en general
(el bloque de vivienda social de posguerra, la casa con rejas, el hormigón a la vista de los edificios públicos
de los sesenta, las placas de los comerciales recientes).
"""

from __future__ import annotations

import re
import zlib

import numpy as np
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from . import facades

HOUSES = {"house", "detached", "semidetached_house", "terrace", "bungalow", "cabin", "farm", "hut"}
FLATS = {"apartments", "residential", "dormitory"}
GENERIC = {"yes", "building", ""}
PUBLIC = {"public", "civic", "government", "school", "university", "college", "kindergarten", "hospital", "fire_station", "police"}
COMMERCE = {"commercial", "office", "retail", "supermarket", "hotel"}

# Variantes que reciben dos patrones de ventanas encendidas (dos materiales). Las nuevas llevan uno solo:
# así el número de materiales no se dispara.
TWIN_NIGHT = {"residential": (0, 1, 2), "office": (0, 1, 2)}

# Variantes sin molduras clásicas (no llevan cornisa bajo el techo plano).
MODERN = {"residential": {2, facades.SOCIAL_VARIANT, facades.LOGGIA_VARIANT}, "brick": {1}}

NAMES = {
    ("residential", 0): "ventanas con molduras", ("residential", 1): "puertas-ventana con balcón",
    ("residential", 2): "ventanas apaisadas", ("residential", 3): "bloque de vivienda social",
    ("residential", 4): "persianas enrollables", ("residential", 5): "logias",
    ("office", 0): "muro cortina", ("office", 1): "franjas de vidrio", ("office", 2): "retícula de hormigón",
    ("office", 3): "revestimiento de placas", ("brick", 0): "ladrillo a la vista", ("brick", 1): "ladrillo con ventanas anchas",
    ("concrete", 0): "hormigón de moldaje de tablas", ("concrete", 1): "hormigón de moldaje de placas",
}  # fmt: skip


def _hash(value: int, salt: int) -> float:
    return (zlib.crc32(f"{value}:{salt}".encode()) & 0xFFFFFF) / 0xFFFFFF


def _pick(weights: dict[int, float], u: float) -> int:
    total = sum(weights.values())
    run = 0.0
    for key, w in weights.items():
        run += w / total
        if u < run:
            return key
    return list(weights)[-1]


def build_year(tags: dict) -> int | None:
    """Año de construcción según ``start_date`` (o ``building:start_date``, ``construction_date``): el primer año de
    cuatro cifras que aparezca («1965», «~1950», «1920..1930», «1950s», «2004-05-12»)."""
    for key in ("start_date", "building:start_date", "construction_date"):
        found = re.search(r"(1[0-9]{3}|20[0-9]{2})", str(tags.get(key, "")))
        if found:
            return int(found.group(1))
    return None


def _kind(tags: dict) -> str:
    return tags.get("building") or tags.get("building:part") or "yes"


def pick_style(tags: dict, height: float, osm_id: int, style: str, photo_colour=None) -> str:
    """Material de la fachada cuando OSM no lo dice: ladrillo a la vista en algunas casas y edificios bajos de
    vivienda (más en los antiguos), hormigón a la vista en edificios públicos (más entre 1950 y 1990).

    Solo cambia ``residential`` y ``office`` de edificios sin ``building:material`` ni ``building:colour``; si hay
    color de fotos de calle, ellas deciden si es ladrillo (``mapgen.photos``)."""
    if style not in ("residential", "office"):
        return style
    if any(tags.get(k) for k in ("building:material", "building:facade:material", "building:colour", "building:color")):
        return style
    kind, year = _kind(tags), build_year(tags)
    levels = height / 3.0
    if style == "residential" and photo_colour is None and levels <= 5.5 and (kind in HOUSES or kind in FLATS):
        chance = 0.3 if year and year < 1945 else 0.05 if year and year >= 1990 else 0.12
        if _hash(osm_id, 61) < chance:
            return "brick"
    if kind in PUBLIC and height >= 6.0 and height <= 45.0:
        chance = 0.6 if year and 1950 <= year <= 1990 else 0.12 if year else 0.3
        if _hash(osm_id, 62) < chance:
            return "concrete"
    if kind in COMMERCE and style == "office" and height <= 40.0 and year and 1955 <= year <= 1985 and _hash(osm_id, 62) < 0.3:
        return "concrete"
    return style


def landmark_style(lm, tags: dict, style: str) -> str:
    """Un edificio público, educacional o de salud construido entre 1950 y 1990 (``start_date`` en OSM o año en
    Wikidata) es de hormigón a la vista, no de sillería con arcos, si nada dice su material ni la foto muestra vidrio.
    Aquí no hay azar: sin año, el edificio emblemático queda como estaba."""
    if style not in ("monumental", "institutional") or lm.category not in ("civic", "education", "hospital"):
        return style
    if lm.materials or lm.photo_glass or tags.get("building:material") or tags.get("building:facade:material"):
        return style
    year = build_year(tags) or (int(lm.year) if lm.year else None)
    return "concrete" if year and 1950 <= year <= 1990 else style


# Explicit observations from reference footage, supplied through local rules.tags.
PROFILES = {
    "classic": ("residential", 0), "balconies": ("residential", 1),
    "wide": ("residential", 2), "shutters": ("residential", 4), "loggias": ("residential", 5),
    "brick": ("brick", 0), "wide_brick": ("brick", 1),
    "board_concrete": ("concrete", 0), "panel_concrete": ("concrete", 1),
    "glass": ("office", 0), "ribbon": ("office", 1), "grid": ("office", 2), "panels": ("office", 3),
}


def measured_module(tags: dict, bay: float, level: float) -> tuple[float, float]:
    """Spacing in metres. Discard invalid entries independently."""
    def read(key, default, lo, hi):
        try:
            value = float(tags.get("mapgen:" + key, default))
        except (ValueError, TypeError):
            return default
        return value if lo <= value <= hi else default
    return read("bay_width", bay, 0.8, 12), read("floor_height", level, 2, 8)


def pick_variant(style: str, tags: dict, height: float, floors: int, osm_id: int, photo: dict | None = None) -> int:
    """Índice en ``facades.VARIANTS[style]``. Lo que se ve en fotos de calle manda (vidrio, proporción de hueco)."""
    profile = PROFILES.get(tags.get("mapgen:facade"))
    if profile and profile[0] == style:
        return profile[1]
    from .architecture import balconies
    if style == "residential" and floors >= 2 and balconies(tags) in ("yes", "individual", "continuous"):
        return facades.BALCONY_VARIANT
    count = len(facades.VARIANTS.get(style, [None]))
    pick = _hash(osm_id, 31)
    kind, year = _kind(tags), build_year(tags)
    if style == "office":
        # El muro cortina es de torres; lo bajo suele ser de franjas, de retícula de hormigón o de placas.
        if height > 40 or (photo and photo.get("glass")):
            return 0
        if year and year >= 1990:
            weights = {0: 0.2, 1: 0.3, 2: 0.1, 3: 0.4}
        elif year and year < 1980:
            weights = {1: 0.3, 2: 0.6, 3: 0.1}
        else:
            weights = {0: 0.25, 1: 0.25, 2: 0.25, 3: 0.25}
        return min(count - 1, _pick(weights, pick))
    if style == "residential":
        flats = kind in FLATS or kind in GENERIC
        if photo and photo.get("window_ratio") is not None:
            # Lo que muestran las fotos: mucho hueco, ventanas apaisadas; poco, ventanas chicas (bloque o moldura).
            ratio = photo["window_ratio"]
            if ratio >= 0.42 and floors >= 2:
                return 2
            if ratio <= 0.24:
                return facades.SOCIAL_VARIANT if flats and floors >= 3 and _hash(osm_id, 33) < 0.5 else 0
            return 1 if floors >= 3 else 0
        if floors <= 2:
            weights = {0: 0.45, 2: 0.3, facades.SHUTTER_VARIANT: 0.25}  # una casa no lleva puertas-ventana en altura
        elif floors <= 5:
            weights = {0: 0.2, 1: 0.2, 2: 0.15, 3: 0.2, 4: 0.1, 5: 0.15}
            if year and year < 1940:
                weights = {0: 0.6, 1: 0.3, 4: 0.1}
            elif year and year <= 1995 and flats:
                weights = {3: 0.55, 1: 0.15, 2: 0.15, 5: 0.15}  # el bloque de posguerra
            elif year and year > 1995:
                weights = {1: 0.35, 2: 0.25, 5: 0.25, 4: 0.15}
        else:
            weights = {0: 0.15, 1: 0.3, 2: 0.25, 3: 0.1, 5: 0.2}
            if year and year > 1995:
                weights = {1: 0.4, 2: 0.3, 5: 0.3}
        if not flats:
            weights.pop(facades.SOCIAL_VARIANT, None)
        return min(count - 1, _pick(weights, pick))
    if style == "brick":
        modern = (year and year >= 1950) or (not year and floors >= 4 and pick < 0.7) or (not year and floors < 4 and pick < 0.25)
        return min(count - 1, int(bool(modern)))
    if style == "concrete":
        return min(count - 1, 0 if (year and year < 1975) else int(pick * 2))
    return 0


def twin_night(style: str, variant: int) -> bool:
    """¿Esta variante tiene dos patrones de ventanas encendidas? Solo las de siempre: las nuevas usan uno."""
    return variant in TWIN_NIGHT.get(style, ())


def classic(style: str, variant: int) -> bool:
    """¿Lleva molduras (cornisa bajo el techo plano, faja sobre la planta baja más saliente)?"""
    return style in ("residential", "brick", "institutional") and variant not in MODERN.get(style, set())


def label(style: str, variant: int) -> str:
    return NAMES.get((style, variant), style)


def ground_kind(style: str, floors: int, osm_id: int) -> str:
    """Planta baja: casa (con rejas y portón, o con cortinas metálicas), edificio de vivienda u oficinas."""
    if style == "office":
        return "office"
    if floors >= 3:
        return "residential"
    return "house_shutters" if _hash(osm_id, 65) < 0.4 else "house"


def balcony_kind(style: str, variant: int, tags: dict, floors: int, osm_id: int) -> str | None:
    """``"saliente"`` (uno por puerta-ventana), ``"corrido"`` (losa a lo largo de todo el muro) o ``None``.

    Corridos en edificios de cuatro pisos o más, más en los modernos; en el bloque de vivienda social, a veces
    (la galería de acceso a los departamentos)."""
    from .architecture import balconies
    observed = balconies(tags)
    if observed == "none":
        return None
    year = build_year(tags)
    if style == "residential" and variant == facades.BALCONY_VARIANT:
        if observed in ("continuous", "individual"):
            return "corrido" if observed == "continuous" else "saliente"
        chance = 0.0 if floors < 4 else 0.25 if year and year < 1960 else 0.5
        return "corrido" if _hash(osm_id, 67) < chance else "saliente"
    if style == "residential" and variant == facades.SOCIAL_VARIANT and floors >= 3 and _hash(osm_id, 67) < 0.3:
        return "corrido"
    return None


def continuous_spots(poly: Polygon, ref: float, top: float, level_height: float, depth: float, first_floor: int = 1,
                     free=None, limit: int = 48) -> list[tuple]:  # fmt: skip
    """Balcones corridos: en cada muro recto de 6 m o más, una losa por piso casi de punta a punta.

    Devuelve lo mismo que ``layers.balcony_spots``: (centro en el muro, dirección del muro, ancho, altura del piso).
    ``free(x, y)`` dice si frente al muro está despejado; se mira en tres puntos del tramo."""
    floors = max(1, round((top - ref) / level_height))
    if floors <= first_floor:
        return []
    floor_height = (top - ref) / floors
    ring = np.asarray(orient(poly, 1.0).exterior.coords)[:-1]
    if len(ring) < 3:
        return []
    spots: list[tuple] = []
    for a, b in zip(ring, np.roll(ring, -1, axis=0)):
        length = float(np.linalg.norm(b - a))
        if length < 6.0:
            continue
        along = (b - a) / length
        outward = np.array([along[1], -along[0]])
        if free is not None and not all(free(*(a + along * length * f + outward * (depth + 0.4))) for f in (0.15, 0.5, 0.85)):
            continue
        centre = (a + b) / 2
        for floor in range(first_floor, floors):
            spots.append((centre, along, length - 1.0, ref + floor * floor_height + 0.07 * floor_height))
            if len(spots) >= limit:
                return spots
    return spots
