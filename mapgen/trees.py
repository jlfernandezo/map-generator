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
  tono y edad aproximada, y van a distancia regular según la especie. Los árboles sueltos de OSM sin especie que
  bordean una misma calle también se tratan como su hilera.
- **Especie por omisión:** sin ``species``/``genus``, la familia sale de la mezcla del clima y la especie de una
  tabla por clima (``DEFAULT_SPECIES``): lo que de verdad se planta en veredas y en parques de esa clase de clima.
  Las palmeras solo están en las tablas de climas cálidos. En una calle, la misma especie para toda la cuadra; en
  un parque, cada árbol la suya.
- **Jóvenes con tutor:** algunas hileras de calle (y los árboles con ``start_date`` reciente, ``height`` bajo o en
  una calle con ``start_date`` reciente) son árboles recién plantados, bajos, de copa angosta y con tutor.
- **Estación:** los de hoja caduca (``leaf_cycle``, el género o el clima) brotan en primavera, amarillean o se
  ponen rojizos en otoño y quedan sin hojas en invierno, según la fecha (opción ``date`` o el mes del cielo;
  sin ninguna, todos con hojas) y el hemisferio. En el trópico no cambian.
"""

from __future__ import annotations

import datetime as _dt
import io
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
    "spring": (1.12, 1.22, 0.7),  # brote nuevo: verde claro y amarillento
    # Otoño: las láminas pasan a la textura amarilla (``autumn_cards``) y esto la lleva a dorado, rojo o pardo.
    "autumn_yellow": (1.0, 0.97, 0.85),
    "autumn_red": (1.0, 0.5, 0.42),
    "autumn_russet": (0.86, 0.6, 0.45),
}  # multiplica el color por vértice de las hojas
AUTUMN_FILL = (0.95, 0.62, 0.35)  # el relleno de la copa en otoño: que no asome verde entre las hojas amarillas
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
    "azadirachta": ("round", "dark"), "terminalia": ("spreading", "mid"), "elaeagnus": ("round", "olive"),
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


def size(family: str, tags: dict, low: float, high: float, row, seed, use_tags: bool = True, young: bool = False) -> tuple[float, float, float | None]:
    """(altura en metros, factor de ancho de copa, diámetro de copa de OSM o ``None``).

    El factor de ancho (alrededor de 1) hace las copas de los jóvenes más angostas. ``seed`` es propia de cada
    árbol (el ``osm_id`` si lo tiene); en una hilera (``row`` no ``None``) la edad es casi la misma para todos.
    ``young``: recién plantado (ver ``is_young``), de 2,6 a 4 m salvo que ``height`` diga otra cosa."""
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
    if height is None and young:
        height, width = young_size(seed if row is None else row)
        return height * (0.95 + 0.1 * own), width, None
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


def _recoloured(mesh: MeshBuilder, factor) -> MeshBuilder:
    pos, nrm, uv, col, idx = mesh.arrays()
    copy = MeshBuilder()
    copy.add(pos, nrm, idx, uv, np.clip(col * np.asarray(factor, dtype=np.float32), 0.0, 1.0))
    return copy


def tinted(model: dict, tone: str) -> dict:
    """El mismo modelo con el follaje (``leaves``/``cards``) de otro tono. El tronco no cambia.

    ``bare`` quita el follaje (árbol de hoja caduca en invierno: quedan tronco y ramas). Los tonos de otoño pasan
    las láminas a ``autumn_cards``, que usa la textura amarilla, y oscurecen el relleno de la copa."""
    if tone == "mid":
        return model
    if tone == "bare":
        return {name: mesh for name, mesh in model.items() if name not in ("leaves", "cards")}
    factor = TONES.get(tone, TONES["mid"])
    autumn = tone.startswith("autumn")
    out = {}
    for name, mesh in model.items():
        if name in ("leaves", "cards") and not mesh.empty:
            if autumn and name == "cards":
                out["autumn_cards"] = _recoloured(mesh, factor)
            else:
                out[name] = _recoloured(mesh, AUTUMN_FILL if autumn else factor)
        else:
            out[name] = mesh
    return out


def model_top(model: dict) -> float:
    """Altura del punto más alto del modelo (con follaje: la escala de un árbol pelado se mide con su copa)."""
    return max(float(mesh.arrays()[0][:, 2].max()) for mesh in model.values() if not mesh.empty)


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


# -------------------------------------------------------------------- especie por omisión

# Lo que se planta de verdad en cada clase de clima (claves de ``climate.PROFILES``): en veredas (``street``) y en
# parques, plazas y árboles sueltos (``park``). Nombre científico -> peso. La familia (hoja ancha, conífera, palmera,
# ciprés, acacia) sale del nombre con ``props.tagged_species``; solo los climas cálidos tienen palmeras.
DEFAULT_SPECIES = {
    "temperate": {
        "street": {"Platanus x acerifolia": 3, "Tilia cordata": 3, "Acer platanoides": 2.5, "Fraxinus excelsior": 1, "Aesculus hippocastanum": 1,
                   "Prunus serrulata": 1, "Gleditsia triacanthos": 1, "Carpinus betulus": 1, "Robinia pseudoacacia": 1, "Quercus robur": 0.5,
                   "Pinus nigra": 0.6, "Thuja occidentalis": 0.4},
        "park": {"Quercus robur": 2, "Fagus sylvatica": 1.5, "Acer pseudoplatanus": 2, "Tilia x europaea": 1, "Betula pendula": 1.2,
                 "Aesculus hippocastanum": 1, "Salix alba": 0.6, "Platanus x acerifolia": 1, "Pinus sylvestris": 1, "Picea abies": 0.8,
                 "Taxus baccata": 0.3, "Thuja occidentalis": 0.3},
    },
    "mediterranean": {
        "street": {"Platanus x acerifolia": 3, "Melia azedarach": 1.5, "Celtis australis": 1.5, "Robinia pseudoacacia": 1, "Jacaranda mimosifolia": 1,
                   "Ligustrum lucidum": 1, "Citrus x aurantium": 1, "Olea europaea": 0.5, "Quercus ilex": 1, "Acer negundo": 1, "Schinus molle": 0.8,
                   "Washingtonia robusta": 0.8, "Phoenix canariensis": 0.6, "Cupressus sempervirens": 0.5, "Pinus pinea": 0.5},
        "park": {"Quercus ilex": 2, "Pinus pinea": 1.5, "Cupressus sempervirens": 1, "Phoenix canariensis": 0.8, "Olea europaea": 1,
                 "Ceratonia siliqua": 0.6, "Schinus molle": 1, "Platanus x acerifolia": 1, "Celtis australis": 1, "Populus alba": 0.6,
                 "Magnolia grandiflora": 0.6, "Acacia dealbata": 0.4, "Laurus nobilis": 0.4},
    },
    "subtropical": {
        "street": {"Jacaranda mimosifolia": 1.5, "Lagerstroemia indica": 1.5, "Ligustrum lucidum": 1, "Magnolia grandiflora": 1,
                   "Quercus virginiana": 1, "Cinnamomum camphora": 1, "Platanus x acerifolia": 1, "Liquidambar styraciflua": 1, "Tipuana tipu": 1,
                   "Ficus microcarpa": 1, "Syagrus romanzoffiana": 0.8, "Washingtonia robusta": 0.4, "Pinus taeda": 0.5, "Juniperus chinensis": 0.3},
        "park": {"Ficus microcarpa": 1, "Quercus virginiana": 1.5, "Magnolia grandiflora": 1, "Cinnamomum camphora": 1, "Liquidambar styraciflua": 1,
                 "Pinus elliottii": 1, "Syagrus romanzoffiana": 0.7, "Erythrina crista-galli": 0.6, "Celtis sinensis": 0.8, "Juniperus virginiana": 0.4},
    },
    "tropical_wet": {
        "street": {"Ficus benjamina": 1.5, "Delonix regia": 1.5, "Handroanthus impetiginosus": 1, "Terminalia catappa": 1, "Swietenia macrophylla": 1,
                   "Mangifera indica": 1, "Roystonea regia": 1.2, "Cocos nucifera": 0.6},
        "park": {"Ficus benjamina": 2, "Swietenia macrophylla": 1, "Mangifera indica": 1, "Tamarindus indica": 0.7, "Roystonea regia": 1,
                 "Cocos nucifera": 0.8, "Erythrina poeppigiana": 0.6, "Araucaria heterophylla": 0.3},
    },
    "tropical_dry": {
        "street": {"Azadirachta indica": 1.5, "Delonix regia": 1.5, "Tamarindus indica": 1, "Tabebuia rosea": 1, "Ficus benghalensis": 1,
                   "Prosopis juliflora": 1, "Phoenix dactylifera": 1, "Terminalia catappa": 0.6},
        "park": {"Azadirachta indica": 1, "Tamarindus indica": 1, "Ficus benghalensis": 1, "Mangifera indica": 0.6, "Vachellia tortilis": 1,
                 "Delonix regia": 1, "Phoenix dactylifera": 0.8},
    },
    "arid_hot": {
        "street": {"Phoenix dactylifera": 2, "Washingtonia filifera": 1.5, "Prosopis juliflora": 1.5, "Ficus microcarpa": 1, "Olea europaea": 0.6,
                   "Tamarix aphylla": 0.8, "Melia azedarach": 0.6, "Eucalyptus camaldulensis": 0.6, "Ziziphus spina-christi": 0.6},
        "park": {"Phoenix dactylifera": 1.5, "Prosopis juliflora": 1.5, "Vachellia tortilis": 1, "Ficus microcarpa": 1, "Tamarix aphylla": 0.8,
                 "Eucalyptus camaldulensis": 0.8, "Olea europaea": 0.6, "Washingtonia filifera": 0.8},
    },
    "arid_cold": {
        "street": {"Ulmus pumila": 2, "Populus alba": 1, "Fraxinus pennsylvanica": 1, "Robinia pseudoacacia": 1, "Elaeagnus angustifolia": 1,
                   "Acer negundo": 1, "Populus nigra Italica": 1, "Pinus sylvestris": 0.6, "Juniperus scopulorum": 0.4},
        "park": {"Ulmus pumila": 1, "Populus alba": 1, "Elaeagnus angustifolia": 1, "Salix alba": 0.6, "Picea pungens": 0.6, "Pinus nigra": 0.6,
                 "Populus nigra Italica": 0.6, "Juniperus scopulorum": 0.4},
    },
    "boreal": {
        "street": {"Tilia cordata": 2, "Betula pendula": 2, "Acer platanoides": 2, "Sorbus aucuparia": 1, "Populus tremula": 0.6, "Malus baccata": 0.6,
                   "Ulmus glabra": 0.6, "Picea abies": 0.6, "Pinus sylvestris": 0.6},
        "park": {"Betula pendula": 2, "Picea abies": 2, "Pinus sylvestris": 2, "Populus tremula": 1, "Sorbus aucuparia": 1, "Acer platanoides": 1,
                 "Larix sibirica": 0.5},
    },
    "subpolar": {
        "street": {"Betula pubescens": 3, "Sorbus aucuparia": 1.5, "Salix caprea": 1, "Picea abies": 1.5, "Pinus sylvestris": 1},
        "park": {"Betula pubescens": 3, "Sorbus aucuparia": 1, "Salix caprea": 1, "Picea abies": 2, "Pinus sylvestris": 1.5},
    },
    "alpine": {
        "street": {"Picea abies": 2, "Pinus cembra": 1.5, "Larix decidua": 1, "Betula pendula": 1, "Sorbus aucuparia": 1, "Acer pseudoplatanus": 0.6},
        "park": {"Picea abies": 2, "Pinus cembra": 1.5, "Larix decidua": 1, "Betula pendula": 1, "Sorbus aucuparia": 1},
    },
    "polar": {
        "street": {"Betula pubescens": 2, "Salix caprea": 1, "Picea abies": 1, "Pinus sylvestris": 1},
        "park": {"Betula pubescens": 2, "Salix caprea": 1, "Picea abies": 1, "Pinus sylvestris": 1},
    },
}  # fmt: skip
# Cuando el clima no tiene en su tabla la familia que tocó (p. ej. palmeras que el lugar sí tiene etiquetadas).
FAMILY_FALLBACK = {"broadleaf": {"Acer platanoides": 1, "Tilia cordata": 1, "Celtis australis": 1}, "conifer": {"Pinus sylvestris": 1},
                   "palm": {"Phoenix canariensis": 1, "Washingtonia robusta": 1}, "cypress": {"Cupressus sempervirens": 1},
                   "acacia": {"Acacia caven": 1}}  # fmt: skip

# Hoja perenne o caduca. Primero la especie (``Quercus ilex`` es perenne, ``Quercus robur`` caduco), luego el género.
EVERGREEN_SPECIES = {"quercus ilex", "quercus suber", "quercus virginiana", "magnolia grandiflora", "nothofagus dombeyi", "tipuana tipu"}
EVERGREEN_GENERA = {"olea", "ligustrum", "citrus", "schinus", "cinnamomum", "ficus", "ceratonia", "laurus", "eucalyptus", "mangifera", "swietenia",
                    "quillaja", "peumus", "maytenus", "pittosporum", "persea", "tamarindus", "azadirachta", "brachychiton", "vachellia", "acacia"}  # fmt: skip
DECIDUOUS_GENERA = {"platanus", "tilia", "acer", "fraxinus", "aesculus", "prunus", "gleditsia", "carpinus", "robinia", "betula", "fagus", "salix",
                    "populus", "ulmus", "celtis", "morus", "melia", "sorbus", "liquidambar", "liriodendron", "ginkgo", "pyrus", "malus", "catalpa",
                    "paulownia", "sophora", "styphnolobium", "quercus", "juglans", "castanea", "koelreuteria", "zelkova", "cercis", "lagerstroemia",
                    "alnus", "elaeagnus", "tamarix", "prosopis", "albizia", "jacaranda", "magnolia", "nothofagus", "erythrina"}  # fmt: skip
# Sin especie ni ``leaf_cycle``: parte de los árboles de hoja ancha que son caducos en cada clima.
CLIMATE_DECIDUOUS = {"temperate": 0.9, "boreal": 0.95, "subpolar": 0.95, "alpine": 0.9, "polar": 0.95, "arid_cold": 0.9, "mediterranean": 0.55,
                     "subtropical": 0.4, "arid_hot": 0.3, "tropical_dry": 0.0, "tropical_wet": 0.0}  # fmt: skip
SEASONAL_FAMILIES = ("broadleaf", "acacia")  # las coníferas (salvo el alerce, que se deja verde), palmeras y cipreses no cambian


def _family_of(name: str) -> str:
    from .props import tagged_species

    return tagged_species({"species": name}) or "broadleaf"


def evergreen_name(name: str) -> bool | None:
    """``True`` si la especie es de hoja perenne, ``False`` si es caduca, ``None`` si no se sabe."""
    text = " ".join(str(name).lower().replace("×", "x").split())
    if any(text.startswith(sp) for sp in EVERGREEN_SPECIES):
        return True
    genus = genus_of({"species": text})
    if genus in EVERGREEN_GENERA:
        return True
    if genus in DECIDUOUS_GENERA:
        return False
    return None


def default_species(family: str, climate_code: str | None, setting: str, pick: float, cycle: str | None = None) -> str | None:
    """Especie por omisión de esa familia en ese clima, en la calle (``street``) o en un parque (``park``)."""
    if family == "shrub":
        return None
    table = DEFAULT_SPECIES.get(climate_code or "", DEFAULT_SPECIES["temperate"]).get("street" if setting == "street" else "park", {})
    options = {name: w for name, w in table.items() if _family_of(name) == family}
    if cycle in ("evergreen", "deciduous"):
        fitting = {name: w for name, w in options.items() if evergreen_name(name) is not (cycle == "deciduous")}
        options = fitting or options
    if not options:
        options = FAMILY_FALLBACK.get(family, {})
    return _pick(options, pick) if options else None


def choose(tags: dict, chance: float, lat: float | None, mix: dict | None, climate_code: str | None, setting: str, key) -> tuple[str, dict]:
    """(familia, etiquetas) de un árbol. Sin ``species``/``genus``/``taxon`` le pone la especie por omisión del clima.

    ``chance`` elige la familia como siempre (``props.species_for``) y ``key`` la especie dentro de ella: en una
    hilera ambas son las de la hilera, así que toda la cuadra lleva el mismo árbol."""
    from .props import species_for

    family = species_for(tags, chance, lat, mix)
    if genus_of(tags) or family == "shrub":
        return family, tags
    name = default_species(family, climate_code, setting, _hash(key, 13), tags.get("leaf_cycle"))
    return (family, {**tags, "species": name}) if name else (family, tags)


def deciduous(family: str, tags: dict, climate_code: str | None, key) -> bool:
    """Si el árbol pierde las hojas en invierno: ``leaf_cycle`` de OSM, la especie o el género, o el clima."""
    if family not in SEASONAL_FAMILIES:
        return False
    cycle = str(tags.get("leaf_cycle", "")).lower()
    if cycle in ("deciduous", "semi_deciduous"):
        return True
    if cycle in ("evergreen", "semi_evergreen"):
        return False
    for field in ("species", "taxon", "genus"):
        if tags.get(field):
            known = evergreen_name(tags[field])
            if known is not None:
                return not known
    return _hash(key, 41) < CLIMATE_DECIDUOUS.get(climate_code or "", 0.6)


# Calendario de los caducos, en días del año del hemisferio norte: (brotan, amarillean, quedan sin hojas). En el
# hemisferio sur se corre medio año. Inviernos suaves: brotan antes y botan las hojas más tarde.
PHENOLOGY = {"temperate": (105, 270, 315), "boreal": (135, 250, 288), "subpolar": (145, 242, 278), "alpine": (145, 248, 282),
             "polar": (160, 232, 262), "arid_cold": (110, 266, 308), "mediterranean": (85, 292, 338), "subtropical": (75, 302, 348),
             "arid_hot": (70, 305, 350)}  # fmt: skip
SPRING_DAYS = 30  # días de brote verde claro
TROPICS = 20.0  # bajo esta latitud no hay estaciones de follaje


def parse_date(text) -> _dt.date | None:
    """Fecha de ``AAAA-MM-DD``, ``AAAA-MM`` o ``MM`` (el día 15 de ese mes del año en curso); ``None`` si no se entiende."""
    if text is None or text == "":
        return None
    if isinstance(text, _dt.date):
        return text
    raw = str(text).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", raw):
            return _dt.date.fromisoformat("-".join(part.zfill(2) for part in raw.split("-")))
        if re.fullmatch(r"\d{4}-\d{1,2}", raw):
            year, month = raw.split("-")
            return _dt.date(int(year), int(month), 15)
        if re.fullmatch(r"\d{1,2}", raw) and 1 <= int(raw) <= 12:
            return _dt.date(REFERENCE_DAY.year, int(raw), 15)
    except ValueError:
        return None
    return None


REFERENCE_DAY = _dt.date(2025, 1, 1)  # sin fecha pedida, la edad de árboles y calles se mide a este día: no cambia al regenerar


def scene_date(option=None, month: int | None = None) -> _dt.date | None:
    """Fecha del follaje: la opción ``date``, si no el mes del cielo (día 15). Sin ninguna, ``None``: los árboles
    quedan con hojas, para que un mapa no salga distinto según el día en que se genera."""
    found = parse_date(option)
    if found is not None:
        return found
    if option not in (None, ""):
        raise ValueError(f"Fecha no válida: {option!r} (se espera AAAA-MM-DD, AAAA-MM o el número del mes)")
    if month and 1 <= int(month) <= 12:
        return _dt.date(REFERENCE_DAY.year, int(month), 15)
    return None


def local_day(day: _dt.date, lat: float) -> int:
    """Día del año visto como si fuera el hemisferio norte: en el sur, el 15 de julio es como el 15 de enero."""
    doy = day.timetuple().tm_yday
    return doy if lat >= 0 else (doy + 182 - 1) % 365 + 1


def season_name(day: _dt.date, lat: float) -> str:
    """Estación astronómica aproximada del lugar (para el resumen)."""
    if abs(lat) < TROPICS:
        return "sin estaciones (trópico)"
    d = local_day(day, lat)
    return "invierno" if d < 80 or d >= 355 else "primavera" if d < 172 else "verano" if d < 266 else "otoño"


def foliage(is_deciduous: bool, day: _dt.date, lat: float, climate_code: str | None, key) -> str:
    """Estado del follaje: ``leaf`` (verano), ``spring`` (brote), ``autumn`` (amarillo) o ``bare`` (sin hojas).

    Cada árbol (o cada hilera, con la misma ``key``) se adelanta o atrasa hasta una semana."""
    phen = PHENOLOGY.get(climate_code or "")
    if not is_deciduous or phen is None or abs(lat) < TROPICS:
        return "leaf"
    leaf_out, turn, drop = phen
    d = local_day(day, lat) + (_hash(key, 43) - 0.5) * 14.0
    if d < leaf_out or d >= drop:
        return "bare"
    if d < leaf_out + SPRING_DAYS:
        return "spring"
    if d >= turn:
        return "autumn"
    return "leaf"


AUTUMN_COLOURS = {"acer": "autumn_red", "liquidambar": "autumn_red", "prunus": "autumn_red", "pyrus": "autumn_red", "sorbus": "autumn_red",
                  "lagerstroemia": "autumn_red", "cercis": "autumn_red", "quercus": "autumn_russet", "fagus": "autumn_russet",
                  "platanus": "autumn_russet", "castanea": "autumn_russet", "aesculus": "autumn_russet", "carpinus": "autumn_russet"}  # fmt: skip


def season_tone(tone: str, state: str, tags: dict) -> str:
    """El tono con que se dibuja el árbol en su estado de follaje."""
    if state == "spring":
        return "spring"
    if state == "bare":
        return "bare"
    if state == "autumn":
        return AUTUMN_COLOURS.get(genus_of(tags) or "", "autumn_yellow")
    return tone


def autumn_cards(png: bytes) -> bytes:
    """La lámina de hojas caladas pasada a amarillo de otoño: lo verde se vuelve dorado, las ramitas quedan."""
    from PIL import Image

    img = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA")).astype(np.float32)
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    leaf = g > r * 1.15
    out = img.copy()
    out[..., 0] = np.where(leaf, np.clip(g * 2.25, 0, 255), r)
    out[..., 1] = np.where(leaf, np.clip(g * 1.7, 0, 255), g)
    out[..., 2] = np.where(leaf, b * 0.5, b)
    buf = io.BytesIO()
    Image.fromarray(out.astype(np.uint8), "RGBA").save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# -------------------------------------------------------------------- árboles jóvenes

YOUNG_ROW_SHARE = 0.08  # parte de las hileras de calle recién plantadas (calles nuevas o replantadas)
YOUNG_YEARS = 5  # un árbol (o una calle) con ``start_date`` de hace menos años que esto es joven
STAKED_FAMILIES = ("broadleaf", "acacia", "conifer", "cypress")


def recent(tags: dict, day: _dt.date, years: int = YOUNG_YEARS) -> bool:
    """Si ``start_date`` (o ``planted``/``planted_date``) dice que es de hace menos de ``years`` años."""
    for field in ("start_date", "planted", "planted_date"):
        match = re.search(r"(1[89]|20)\d\d", str(tags.get(field, "")))
        if match:
            return day.year - int(match.group(0)) < years
    return False


def is_young(family: str, origin: str, tags: dict, row, day: _dt.date, new_street: bool = False) -> bool:
    """Árbol recién plantado: bajo, de copa angosta y, en la ciudad, con tutor."""
    if family not in STAKED_FAMILIES or origin not in ("tree", "row", "street", "park"):
        return False
    height = _metres(tags.get("height"))
    if height is not None:
        return height < 4.0
    if recent(tags, day) or new_street:
        return True
    return origin in ("row", "street") and row is not None and _hash(row, 47) < YOUNG_ROW_SHARE


def young_size(seed) -> tuple[float, float]:
    """(altura, factor de ancho) de un árbol recién plantado: 2,6 a 4 m, copa angosta."""
    own = _hash(seed, 49)
    return 2.6 + 1.4 * own, 0.55 + 0.12 * own


def stake() -> dict:
    """Tutor de un árbol joven: dos palos de madera a los lados del tronco, unidos por un travesaño a media altura."""
    from .props import tube

    wood = MeshBuilder()
    colour = (0.78, 0.66, 0.5)
    for side in (-1, 1):
        tube(wood, [[0.28 * side, 0, -0.3], [0.28 * side, 0, 1.9]], 0.03, 6, colour, cap=True, uv_scale=0.4)
    tube(wood, [[-0.3, 0, 1.45], [0.3, 0, 1.45]], 0.018, 5, colour, cap=True, uv_scale=0.4)
    return {"bark": wood}


def street_neighbours(points, roads, reach: float = 8.0, least: int = 3) -> list:
    """Clave de hilera para árboles sueltos (sin especie) que bordean una calle: la de la calle más cercana si está
    a menos de ``reach`` metros y la bordean al menos ``least`` de ellos; si no, ``None``."""
    import shapely

    if not len(points) or not roads:
        return [None] * len(points)
    pts = shapely.points(np.asarray(points, dtype=np.float64))
    geoms = [f.geom for f in roads]
    near = np.atleast_1d(shapely.STRtree(geoms).nearest(pts))
    gap = shapely.distance(np.array(geoms, dtype=object)[near], pts)
    keys = [("street", roads[int(i)].osm_id) if d <= reach else None for i, d in zip(near, gap)]
    counts: dict = {}
    for k in keys:
        if k is not None:
            counts[k] = counts.get(k, 0) + 1
    return [k if k is not None and counts[k] >= least else None for k in keys]
