"""Variedad de los árboles: forma de copa, tono del follaje, tamaño y edad de cada uno.

``props`` arma un modelo por familia (hoja ancha, conífera, palmera, ciprés, acacia, arbusto) y
``props.species_for`` elige la familia. Aquí se decide el resto, con la misma regla en cualquier ciudad:

- **Forma de copa** de los de hoja ancha: redonda, ovalada o extendida, según ``genus``/``species`` de OSM
  (un plátano se abre, un tilo es ovalado, un roble es redondo). Las demás formas del conjunto son las de
  su familia: columnar (``cypress``), palmera, conífera y la copa en parasol de clima seco (``acacia``).
  Sin especie, la forma sale de la zona climática (``climate``) y de una semilla.
- **Tono** del follaje por género (``leaf_type``/``leaf_cycle`` si no hay género) o, sin datos, por clima:
  oscuro, medio, claro u oliva. Cambia el color por vértice del modelo, no el material: cada combinación es
  otra malla con los mismos materiales, que se comparte entre todas sus copias.
- **Tamaño y edad:** ``height`` manda; si no está, ``circumference`` (perímetro del tronco) da la edad y de ella
  la altura; ``diameter_crown`` da el ancho de la copa. Sin datos, una edad por semilla dentro del rango de
  alturas que el clima da a la familia: árboles jóvenes más bajos y de copa más angosta.
- **Hileras** (``natural=tree_row`` y arbolado de calle): todos los de una misma hilera comparten especie, forma,
  tono y edad aproximada, y van a distancia regular según la especie.

Sin estación: mapgen no tiene opción de mes, así que el follaje es el de verano en todos lados.
"""

from __future__ import annotations

import math
import re
import zlib

import numpy as np

from .gltf import MeshBuilder

FORMS = ("round", "oval", "spreading")  # formas de copa del modelo de hoja ancha
TONES = {
    "mid": (1.0, 1.0, 1.0),
    "dark": (0.68, 0.8, 0.72),
    "light": (1.18, 1.16, 0.82),
    "olive": (1.04, 0.97, 0.9),
}  # multiplica el color por vértice de las hojas
VARIANTS = {"round": 3, "oval": 2, "spreading": 2}  # modelos distintos por forma de hoja ancha

# Género -> (forma, tono). Solo árboles comunes en calles y parques de todo el mundo; lo que no está aquí sigue la
# regla del clima. Las palmeras, coníferas, cipreses y acacias ya los reconoce ``props.tagged_species``.
GENERA = {
    "acer": ("round", "mid"), "tilia": ("oval", "mid"), "quercus": ("round", "dark"), "fraxinus": ("oval", "mid"),
    "platanus": ("spreading", "light"), "ulmus": ("spreading", "mid"), "celtis": ("round", "mid"), "morus": ("round", "mid"),
    "ficus": ("spreading", "dark"), "magnolia": ("oval", "dark"), "liquidambar": ("oval", "mid"), "liriodendron": ("oval", "mid"),
    "ginkgo": ("oval", "light"), "prunus": ("round", "mid"), "pyrus": ("oval", "mid"), "malus": ("round", "mid"),
    "citrus": ("round", "dark"), "robinia": ("round", "light"), "gleditsia": ("spreading", "light"), "sophora": ("round", "mid"),
    "styphnolobium": ("round", "mid"), "salix": ("spreading", "light"), "betula": ("oval", "light"), "carpinus": ("oval", "mid"),
    "fagus": ("round", "dark"), "aesculus": ("round", "dark"), "catalpa": ("round", "light"), "paulownia": ("round", "mid"),
    "melia": ("round", "mid"), "jacaranda": ("spreading", "light"), "tipuana": ("spreading", "light"), "schinus": ("spreading", "olive"),
    "olea": ("round", "olive"), "eucalyptus": ("oval", "olive"), "ligustrum": ("round", "dark"), "laurus": ("oval", "dark"),
    "ceratonia": ("round", "dark"), "albizia": ("spreading", "light"), "delonix": ("spreading", "mid"), "tabebuia": ("round", "mid"),
    "handroanthus": ("round", "mid"), "erythrina": ("spreading", "mid"), "populus": ("oval", "light"), "alnus": ("oval", "mid"),
    "sorbus": ("oval", "mid"), "lagerstroemia": ("oval", "mid"), "koelreuteria": ("round", "light"), "zelkova": ("spreading", "mid"),
    "cercis": ("round", "mid"), "brachychiton": ("oval", "dark"), "quillaja": ("oval", "dark"), "peumus": ("round", "dark"),
    "maytenus": ("round", "dark"), "nothofagus": ("oval", "dark"), "persea": ("round", "dark"), "mangifera": ("round", "dark"),
    "tamarindus": ("spreading", "mid"), "swietenia": ("round", "dark"), "cinnamomum": ("round", "dark"), "pittosporum": ("round", "dark"),
    "juglans": ("round", "mid"), "castanea": ("round", "dark"), "pistacia": ("round", "olive"),
}  # fmt: skip

# Sin especie: formas y tonos que más se plantan en cada zona climática (claves de ``climate.PROFILES``).
CLIMATE_FORMS = {
    "tropical_wet": {"spreading": 0.45, "round": 0.4, "oval": 0.15}, "tropical_dry": {"spreading": 0.5, "round": 0.4, "oval": 0.1},
    "arid_hot": {"round": 0.5, "spreading": 0.4, "oval": 0.1}, "arid_cold": {"oval": 0.45, "round": 0.45, "spreading": 0.1},
    "mediterranean": {"round": 0.45, "spreading": 0.3, "oval": 0.25}, "subtropical": {"round": 0.45, "spreading": 0.3, "oval": 0.25},
    "temperate": {"round": 0.45, "oval": 0.35, "spreading": 0.2}, "boreal": {"oval": 0.6, "round": 0.4},
    "subpolar": {"oval": 0.6, "round": 0.4}, "alpine": {"oval": 0.6, "round": 0.4}, "polar": {"oval": 0.6, "round": 0.4},
}  # fmt: skip
CLIMATE_TONES = {
    "tropical_wet": {"dark": 0.6, "mid": 0.4}, "tropical_dry": {"mid": 0.6, "olive": 0.4}, "arid_hot": {"olive": 0.6, "mid": 0.4},
    "arid_cold": {"olive": 0.5, "light": 0.5}, "mediterranean": {"mid": 0.65, "dark": 0.35}, "subtropical": {"mid": 0.6, "dark": 0.4},
    "temperate": {"mid": 0.6, "light": 0.4}, "boreal": {"light": 0.6, "mid": 0.4}, "subpolar": {"light": 0.6, "mid": 0.4},
    "alpine": {"mid": 0.6, "dark": 0.4}, "polar": {"mid": 1.0},
}  # fmt: skip
# Tono de las familias que no son de hoja ancha (su modelo ya trae su color propio).
FAMILY_TONES = {"conifer": {"mid": 0.6, "dark": 0.4}, "cypress": {"mid": 1.0}, "palm": {"mid": 0.7, "light": 0.3},
                "acacia": {"mid": 0.6, "olive": 0.4}, "shrub": {"mid": 1.0}}  # fmt: skip
# Distancia entre árboles de una hilera, en metros, según la familia y la forma de copa.
ROW_SPACING = {"round": 8.0, "oval": 7.0, "spreading": 10.0, "conifer": 6.0, "palm": 6.0, "cypress": 4.0, "acacia": 9.0, "shrub": 2.0}


def _hash(value, salt: int) -> float:
    return (zlib.crc32(f"{value}:{salt}".encode()) & 0xFFFFFF) / 0xFFFFFF


def _pick(weights: dict[str, float], pick: float) -> str:
    total, run = sum(weights.values()) or 1.0, 0.0
    for name, weight in sorted(weights.items()):
        run += weight / total
        if pick < run:
            return name
    return max(weights, key=weights.get)


def genus_of(tags: dict) -> str | None:
    """Género en minúsculas según ``genus``, o la primera palabra de ``species``/``taxon``."""
    for key in ("genus", "species", "taxon"):
        text = str(tags.get(key, "")).strip().lower()
        if text:
            word = re.split(r"[\s;,_]+", text)[0]
            if word.isalpha():
                return word
    return None


def look(family: str, tags: dict, key, climate_code: str | None) -> tuple[str, str]:
    """(forma de copa, tono) de un árbol. ``key`` es la semilla: la misma para toda una hilera."""
    genus = genus_of(tags)
    known = GENERA.get(genus) if genus else None
    if family != "broadleaf":
        tone = _pick(FAMILY_TONES.get(family, {"mid": 1.0}), _hash(key, 31))
        return family, (known[1] if known and family == "acacia" else tone)
    if known:
        return known
    form = _pick(CLIMATE_FORMS.get(climate_code or "", CLIMATE_FORMS["temperate"]), _hash(key, 29))
    tones = CLIMATE_TONES.get(climate_code or "", CLIMATE_TONES["temperate"])
    if tags.get("leaf_cycle") == "evergreen":
        tones = {"dark": 0.6, "mid": 0.4}
    elif tags.get("leaf_cycle") == "deciduous":
        tones = {"mid": 0.5, "light": 0.5}
    return form, _pick(tones, _hash(key, 31))


def _metres(value) -> float | None:
    """Longitud de OSM en metros: '1.8', '180 cm', '1,8 m'."""
    if value is None:
        return None
    match = re.search(r"[-+]?\d+(?:[.,]\d+)?", str(value))
    if not match:
        return None
    number = float(match.group(0).replace(",", "."))
    text = str(value).lower()
    if "cm" in text:
        number /= 100.0
    elif "mm" in text:
        number /= 1000.0
    elif "'" in text or "ft" in text:
        number *= 0.3048
    return number if number > 0 else None


# Altura que alcanza un árbol con ese diámetro de tronco a la altura del pecho: crece rápido de joven y se frena
# al acercarse a su altura máxima (curva de Chapman-Richards simplificada). (máxima, rapidez) por familia.
GROWTH = {"broadleaf": (27.0, 2.0), "conifer": (35.0, 1.8), "cypress": (24.0, 2.2), "acacia": (12.0, 2.5), "shrub": (3.0, 3.0)}


def height_from_trunk(family: str, circumference: float) -> float | None:
    """Altura estimada por el perímetro del tronco (las palmeras no engrosan con la edad: no se estima)."""
    if family not in GROWTH or circumference <= 0:
        return None
    tallest, rate = GROWTH[family]
    return 1.3 + (tallest - 1.3) * (1.0 - math.exp(-rate * circumference / math.pi))


def size(family: str, tags: dict, low: float, high: float, row, seed, use_tags: bool = True) -> tuple[float, float, float | None]:
    """(altura en metros, factor de ancho de copa, diámetro de copa de OSM o ``None``).

    El factor de ancho (alrededor de 1) hace las copas de los jóvenes más angostas. ``seed`` es propia de cada
    árbol (el ``osm_id`` si lo tiene); en una hilera (``row`` no ``None``) la edad es casi la misma para todos."""
    own = _hash(seed, 23)
    age = own if row is None else min(1.0, max(0.0, 0.85 * _hash(row, 21) + 0.15 * own))
    height = _metres(tags.get("height")) if use_tags else None
    crown = _metres(tags.get("diameter_crown")) if use_tags else None
    circumference = _metres(tags.get("circumference")) if use_tags else None
    if height is None and circumference is not None:
        guess = height_from_trunk(family, circumference)
        if guess is not None:
            height = min(max(guess, low * 0.5), high * 1.5)
            age = min(1.0, max(0.0, (height - low) / max(0.1, high - low)))
    if height is None:
        height = low + (high - low) * age ** 0.8
    width = 0.82 + 0.3 * age + 0.1 * (_hash(seed, 25) - 0.5)
    return height, width, crown


def crown_scale(height_scale: float, width: float, crown: float | None, model_width: float) -> float:
    """Escala horizontal de una copia: la del alto por el factor de ancho, o la que da ``diameter_crown``."""
    if crown is None or model_width <= 0:
        return height_scale * width
    return float(np.clip(crown / model_width, height_scale * 0.6, height_scale * 1.7))


def model_width(prims) -> float:
    """Ancho (m) del modelo, medido en la copa: lo más ancho de sus mallas en planta."""
    pts = np.vstack([mesh.arrays()[0] for mesh, _ in prims])
    return float(max(np.ptp(pts[:, 0]), np.ptp(pts[:, 1])))


def tinted(model: dict, tone: str) -> dict:
    """El mismo modelo con el follaje (``leaves``/``cards``) de otro tono. El tronco no cambia."""
    factor = np.asarray(TONES.get(tone, TONES["mid"]), dtype=np.float32)
    if tone == "mid":
        return model
    out = {}
    for name, mesh in model.items():
        if name in ("leaves", "cards") and not mesh.empty:
            pos, nrm, uv, col, idx = mesh.arrays()
            copy = MeshBuilder()
            copy.add(pos, nrm, idx, uv, np.clip(col * factor, 0.0, 1.0))
            out[name] = copy
        else:
            out[name] = mesh
    return out


def row_points(line, spacing: float) -> list[tuple[float, float]]:
    """Puntos a distancia regular a lo largo de una hilera, centrados: el mismo margen en las dos puntas."""
    length = line.length
    if length < 1.0:
        return []
    count = max(1, int(length // spacing) + 1)
    if count == 1:
        p = line.interpolate(length / 2)
        return [(p.x, p.y)]
    gap = length / (count - 1) if length / (count - 1) <= spacing * 1.15 else spacing
    start = (length - gap * (count - 1)) / 2
    return [(p.x, p.y) for p in (line.interpolate(start + gap * k) for k in range(count))]


def street_keys(points, roads) -> list:
    """Clave de hilera de cada árbol de calle: la vía más cercana. Así toda una cuadra lleva la misma especie."""
    import shapely

    if not len(points) or not roads:
        return [None] * len(points)
    tree = shapely.STRtree([f.geom for f in roads])
    near = tree.nearest(shapely.points(np.asarray(points, dtype=np.float64)))
    return [("street", roads[int(i)].osm_id) for i in np.atleast_1d(near)]
