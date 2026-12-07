"""Desgaste de fachadas según la antigüedad del edificio y el clima.

Una fachada de hace sesenta años no se ve como una recién terminada. Aquí se decide, para cualquier ciudad:

* **la edad de cada edificio**: de OSM (``start_date``, ``building:start_date``, ``construction_date``) cuando
  está; si no, una estimación plausible según el tipo, el estilo de fachada y la altura (una torre de vidrio es
  reciente, un galpón de ladrillo es antiguo), mezclada con la edad mediana de los vecinos que sí la traen (los
  barrios se construyen por épocas). La variación sale del osm_id: el mismo mapa da siempre lo mismo;
* **cuánto desgaste** le corresponde (``Wear``): suciedad salpicada en la parte baja, chorreo bajo cornisas y
  ventanas, manchas de humedad al pie y desteñido del color. Crece rápido los primeros decenios y se estanca;
  el vidrio y el metal casi no se ensucian y lo emblemático se mantiene;
* **el clima** (``mapgen.climate``): donde llueve mucho hay más regueros y la humedad del pie es verdín; donde es
  seco, polvo terroso en la base y el sol destiñe más.

Nada de esto agrega texturas: el desteñido cambia el color de vértice del muro y el resto son calcomanías del
atlas compartido de ``mapgen.grime`` teñidas por color de vértice.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass

import numpy as np
import shapely

from .wallcolour import start_year

REFERENCE_YEAR = (
    2025  # año "de hoy" fijo: el resultado no cambia según el día en que se genere
)
YEAR_KEYS = ("start_date", "building:start_date", "construction_date")
NEIGHBOUR_RADIUS = 200.0  # metros alrededor donde se buscan vecinos con fecha
MIN_NEIGHBOURS = 3

HOUSES = {
    "house",
    "detached",
    "semidetached_house",
    "terrace",
    "bungalow",
    "cabin",
    "farm",
    "hut",
}
OLD_KINDS = {
    "church",
    "cathedral",
    "chapel",
    "monastery",
    "basilica",
    "temple",
    "synagogue",
    "mosque",
    "shrine",
    "castle",
    "palace",
}
SHEDS = {
    "warehouse",
    "industrial",
    "factory",
    "manufacture",
    "hangar",
    "storage_tank",
    "barn",
    "shed",
}

# Clima -> (lluvia, polvo, sol), cada uno de 0 a 1.
WEATHER = {
    "tropical_wet": (1.0, 0.15, 0.9), "subtropical": (0.8, 0.2, 0.75), "temperate": (0.75, 0.15, 0.45),
    "boreal": (0.6, 0.1, 0.35), "subpolar": (0.6, 0.1, 0.3), "alpine": (0.55, 0.15, 0.6), "polar": (0.3, 0.1, 0.3),
    "mediterranean": (0.4, 0.5, 0.85), "tropical_dry": (0.45, 0.7, 0.9), "arid_hot": (0.08, 1.0, 1.0),
    "arid_cold": (0.2, 0.85, 0.75),
}  # fmt: skip
DEFAULT_WEATHER = (0.5, 0.4, 0.6)
# Cuánto se ensucia cada fachada (el vidrio se lava, el hormigón a la vista se mancha mucho).
STYLE_DIRT = {"office": 0.2, "metal": 0.55, "monumental": 0.6, "institutional": 0.8, "brick": 0.85, "retail": 0.9,
              "residential": 1.0, "wood": 1.0, "concrete": 1.15, "industrial": 1.1}  # fmt: skip
# Cuánto se destiñe el color (lo que no va pintado casi no cambia).
STYLE_FADE = {
    "office": 0.0,
    "metal": 0.3,
    "brick": 0.35,
    "concrete": 0.4,
    "monumental": 0.5,
    "industrial": 0.6,
}


def _hash01(*parts) -> float:
    return (zlib.crc32(":".join(str(p) for p in parts).encode()) & 0xFFFFFF) / float(
        0x1000000
    )


def tagged_year(tags: dict) -> int | None:
    """Año de construcción que trae OSM, o ``None``. Descarta años imposibles (futuros o anteriores al 1000)."""
    for key in YEAR_KEYS:
        if tags.get(key):
            year = start_year({"start_date": tags[key]})
            if year is not None and 1000 <= year <= REFERENCE_YEAR + 3:
                return min(year, REFERENCE_YEAR)
    return None


def prior(
    tags: dict, style: str, height: float, glass: bool = False
) -> tuple[float, float, float]:
    """Época típica de un edificio sin fecha: (año, dispersión en años, peso que se deja a los vecinos 0..1).

    Lo que se ve del edificio (vidrio, torre, galpón, templo) dice más que el barrio; un bloque genérico, poco."""
    kind = str(tags.get("building") or tags.get("building:part") or "yes")
    if (
        tags.get("heritage")
        or tags.get("historic")
        or kind in OLD_KINDS
        or style == "monumental"
    ):
        return 1905.0, 40.0, 0.4
    if glass or style == "office":
        return (2008.0, 10.0, 0.2) if height >= 30 else (1998.0, 14.0, 0.3)
    if height >= 45:
        return 2008.0, 10.0, 0.25  # torres altas: casi todas de los últimos decenios
    if style == "brick":
        return 1935.0, 25.0, 0.6
    if style == "metal":
        return 1995.0, 15.0, 0.4
    if kind in SHEDS or style == "industrial":
        return 1965.0, 20.0, 0.6
    if style == "concrete":
        return 1975.0, 15.0, 0.55
    if style == "wood":
        return 1955.0, 25.0, 0.6
    if kind in HOUSES:
        return 1968.0, 22.0, 0.75
    if height >= 20:
        return 1990.0, 16.0, 0.5
    return 1972.0, 22.0, 0.7


@dataclass
class Age:
    year: int
    source: str  # "osm", "vecinos" o "tipo"

    @property
    def years(self) -> int:
        return max(0, REFERENCE_YEAR - self.year)


class Ages:
    """Estimador de la edad de los edificios de una escena, con los años de OSM del barrio como referencia.

    ``items``: lista de (osm_id, etiquetas, polígono)."""

    def __init__(self, items: list, radius: float = NEIGHBOUR_RADIUS):
        self.radius = radius
        points, years = [], []
        seen = set()
        for osm_id, tags, poly in items:
            year = tagged_year(tags)
            if year is None or osm_id in seen or poly is None or poly.is_empty:
                continue
            seen.add(osm_id)  # partes del mismo edificio: un solo voto
            c = poly.centroid
            points.append(shapely.Point(c.x, c.y))
            years.append(year)
        self.years = np.asarray(years, dtype=np.float64)
        self.tree = shapely.STRtree(points) if points else None
        self.counts = {"osm": 0, "vecinos": 0, "tipo": 0}

    def neighbourhood(self, x: float, y: float) -> tuple[float | None, int]:
        """Mediana de los años de OSM a menos de ``radius`` metros y cuántos hay (``None`` si son menos de tres)."""
        if self.tree is None:
            return None, 0
        hits = self.tree.query(
            shapely.Point(x, y), predicate="dwithin", distance=self.radius
        )
        if len(hits) < MIN_NEIGHBOURS:
            return None, len(hits)
        return float(np.median(self.years[hits])), len(hits)

    def estimate(
        self,
        osm_id: int,
        tags: dict,
        poly,
        style: str,
        height: float,
        glass: bool = False,
    ) -> Age:
        year = tagged_year(tags)
        if year is not None:
            self.counts["osm"] += 1
            return Age(year, "osm")
        base, spread, trust = prior(tags, style, height, glass)
        c = poly.centroid
        local, n = self.neighbourhood(c.x, c.y)
        source = "tipo"
        if local is not None:
            w = trust * min(1.0, n / 8.0)
            base = (1.0 - w) * base + w * local
            spread = max(6.0, spread * (1.0 - 0.5 * w))
            source = "vecinos"
        guess = base + (2.0 * _hash01(osm_id, "edad") - 1.0) * spread * 0.8
        self.counts[source] += 1
        return Age(round(min(REFERENCE_YEAR - 1, max(1500.0, guess))), source)


def weather(climate_code: str | None) -> tuple[float, float, float]:
    """(lluvia, polvo, sol) del clima, de 0 a 1."""
    return WEATHER.get(climate_code or "", DEFAULT_WEATHER)


def level(years: float) -> float:
    """Desgaste acumulado (0..1) a esa edad: rápido los primeros decenios, después casi no cambia."""
    return 1.0 - math.exp(-max(0.0, years) / 30.0)


@dataclass
class Wear:
    """Cuánto desgaste lleva una fachada; las tasas van de 0 a ~1 y las usa ``mapgen.grime``."""

    level: float  # 0 recién terminada, 1 muy gastada
    splash: float  # suciedad salpicada en la parte baja
    splash_height: float  # metros que sube esa suciedad
    streaks: float  # chorreo bajo la cornisa y los medianeros
    drips: float  # escurrimiento bajo los alféizares
    damp: float  # manchas de humedad al pie
    green: float  # 0..1: cuánto de esa humedad es verdín
    fade: float  # 0..1: cuánto se destiñó el color
    rain: float
    dust: float
    sun: float

    @property
    def splash_colour(self) -> tuple[float, float, float]:
        """Tinte de la salpicadura (multiplica el marrón del atlas): polvo claro y terroso en lo seco."""
        d = self.dust
        return (1.0, 1.0 - 0.03 * d, 1.0 - 0.12 * d)

    @property
    def damp_colour(self) -> tuple[float, float, float]:
        """Tinte de la mancha de humedad: verdín donde llueve, gris oscuro donde no."""
        g = self.green
        return (0.66 + 0.04 * g, 0.64 + 0.32 * g, 0.66 + 0.06 * g)


def wear(age: Age | float, style: str, climate: tuple[float, float, float] = DEFAULT_WEATHER, *, special: bool = False,
         glass: bool = False) -> Wear:  # fmt: skip
    """Desgaste de una fachada de esa edad (``Age``, año o, si es menor que 300, años de antigüedad) y estilo."""
    if isinstance(age, Age):
        years = age.years
    else:
        years = float(age) if age < 300 else REFERENCE_YEAR - float(age)
    rain, dust, sun = climate
    dirt = (
        STYLE_DIRT.get(style, 1.0) * (0.2 if glass else 1.0) * (0.6 if special else 1.0)
    )
    lv = level(years) * dirt
    wet = max(rain, dust)
    paint = 0.0 if glass else STYLE_FADE.get(style, 1.0) * (0.7 if special else 1.0)
    return Wear(
        level=lv,
        splash=lv * (0.5 + 0.5 * wet),
        splash_height=0.3 + 0.8 * lv * (0.4 + 0.6 * wet),
        streaks=lv * (0.25 + 0.95 * rain),
        drips=lv * (0.15 + 1.05 * rain),
        damp=lv**1.3 * (0.05 + 0.95 * rain),
        green=float(np.clip((rain - 0.35) / 0.5, 0.0, 1.0)),
        fade=float(np.clip(level(years) * paint * (0.3 + 0.7 * sun), 0.0, 1.0)),
        rain=rain,
        dust=dust,
        sun=sun,
    )


def fade(rgb, w: Wear) -> np.ndarray:
    """Color de muro desteñido: menos saturado, más claro con sol y algo agrisado con lluvia o polvo."""
    rgb = np.asarray(rgb, dtype=np.float32)
    f = w.fade
    if f <= 0.0:
        return rgb
    lum = float(rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32))
    out = rgb + (lum - rgb) * (0.5 * f)  # pierde saturación
    out = out + (1.0 - out) * (0.14 * f * w.sun)  # el sol aclara
    out = out * (1.0 - 0.10 * f * w.rain)  # la lluvia agrisa
    dusty = np.array([0.62, 0.55, 0.45], np.float32)
    out = out + (dusty - out) * (0.10 * f * w.dust)  # el polvo lo vuelve terroso
    return np.clip(out, 0.0, 1.0).astype(np.float32)
