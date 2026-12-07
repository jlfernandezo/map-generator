"""Color de fachada cuando ni OSM ni las fotos lo dicen: material, paleta regional y conjuntos.

Antes, todo muro sin color conocido salía de una paleta neutra (blancos y beiges) y la ciudad se veía clonada.
Aquí el color se decide así, para cualquier ciudad del mundo:

1. **Material de OSM** (``building:facade:material`` o ``building:material``): adobe, piedra, arenisca, caliza,
   granito, mármol… tienen su tono propio (con un poco de variación).
2. **Paleta regional** según el clima (``mapgen.climate``): pasteles saturados en el trópico, blancos y ocres en el
   Mediterráneo y el desierto, rojos y amarillos de tierra en el norte frío, grises y cremas en el clima templado.
3. **Entorno visto desde arriba**: si hay imagen satelital, el tono de los techos del barrio inclina la paleta
   hacia los colores cálidos (barrios de tierra y tejas) o neutros (barrios de hormigón y planchas).
4. **Vecinos y conjuntos**: dos casas contiguas rara vez son del mismo color, así que un vecino que ya tiene un
   color fuerza a elegir otro; en cambio los bloques de un mismo conjunto (mismo tipo, misma planta y alto, misma
   época según ``start_date``, uno al lado del otro) comparten color con muy poca variación.
5. **Época**: con ``start_date``, lo antiguo sale algo más oscuro y gastado, y lo nuevo algo más claro.

Todo es determinista: la semilla es el ``osm_id`` (el menor del conjunto, si lo hay). Los colores van en RGB lineal
0..1, como ``COLOR_0`` y como el resto de ``mapgen.layers``.
"""

from __future__ import annotations

import math
import re
import zlib

import numpy as np
import shapely

# Estilos cuyo color no se toca: el vidrio, el ladrillo y los materiales a la vista llevan el de su textura.
KEEP_STYLES = {"office", "brick", "concrete", "metal", "wood", "industrial"}

HOUSE_KINDS = {"house", "detached", "semidetached_house", "terrace", "bungalow", "cabin", "farm", "hut"}
GENERIC_KINDS = {"yes", "", "building"}

# Tono del material a la vista (sRGB). El revoque, el estuco y el hormigón de una vivienda van pintados: paleta.
MATERIAL_TONES = {
    "adobe": "#b48c68", "mud": "#a88466", "earth": "#ad8a68", "rammed_earth": "#b08f6c", "cob": "#b09070",
    "clay": "#b88a6a", "sandstone": "#cdb085", "limestone": "#ddd3bc", "granite": "#a9a6a0", "marble": "#e8e4dc",
    "stone": "#bdb4a4", "masonry": "#bfb4a2", "piedra": "#bdb4a4", "basalt": "#7e7b78", "tuff": "#c9b48e",
    "slate": "#77797c", "travertine": "#d9ccb0",
}  # fmt: skip

# Paletas por clima: (color sRGB, peso). Los pesos dicen qué tan común es cada color en la calle.
PALETTES = {
    "mediterranean": [
        ("#ece8df", 5), ("#e8dcc0", 5), ("#d9c3a0", 4), ("#d6ae6e", 2), ("#d49a7a", 2), ("#eadaa0", 2),
        ("#cfcbc4", 3), ("#cdb894", 3), ("#e3c1b4", 2), ("#b9bfa6", 1), ("#b8c0c4", 1), ("#c98f6a", 1),
    ],
    "arid_hot": [
        ("#d8c29c", 5), ("#c9a46e", 3), ("#b98c68", 3), ("#eeebe3", 4), ("#ddb8a0", 2), ("#cfc9be", 2), ("#e2d2ae", 3),
    ],
    "arid_cold": [
        ("#d2c4a8", 4), ("#bdb8ae", 3), ("#a8876a", 2), ("#e2d8c2", 4), ("#c9b8a6", 2), ("#d8cdb6", 2), ("#b9a48a", 1),
    ],
    "tropical_wet": [
        ("#eeede6", 5), ("#eed98e", 3), ("#e8a98a", 2), ("#8cc6be", 2), ("#b7d8b0", 2), ("#e7b3be", 2), ("#a9c8de", 2),
        ("#d9ae62", 2), ("#c9b6d6", 1), ("#e8dcc0", 3),
    ],
    "tropical_dry": [
        ("#eeede6", 5), ("#eed98e", 3), ("#e8a98a", 2), ("#8cc6be", 1), ("#d9ae62", 3), ("#e7b3be", 2), ("#d8c29c", 3),
        ("#a9c8de", 1), ("#e8dcc0", 3),
    ],
    "subtropical": [
        ("#ebe6dc", 5), ("#e6dac0", 4), ("#cfccc5", 3), ("#d8c8a8", 3), ("#ead9a2", 2), ("#e2c0b2", 2), ("#b4bec6", 2),
        ("#c9a27a", 1), ("#bcc6ae", 1),
    ],
    "temperate": [
        ("#c8c6c0", 4), ("#d6cdb8", 4), ("#e4dcc8", 4), ("#eae8e2", 3), ("#e2d3a0", 2), ("#b6bba4", 1), ("#a9b2b8", 2),
        ("#d2a891", 1), ("#9c5a48", 1), ("#bdb3a2", 2),
    ],
    "boreal": [
        ("#8e3b2e", 3), ("#d9b25e", 3), ("#eae8e2", 4), ("#a9bca0", 2), ("#bcbdb8", 3), ("#8fa2b0", 2), ("#e4dcc8", 3),
        ("#c9a07a", 1),
    ],
}  # fmt: skip
PALETTES["subpolar"] = PALETTES["polar"] = PALETTES["alpine"] = PALETTES["boreal"]

GROUP_GAP = 22.0  # metros: más lejos que esto, dos bloques iguales ya no son del mismo conjunto
NEIGHBOUR_GAP = 3.0  # metros: a esta distancia dos edificios se ven uno junto al otro
SURROUNDINGS = 140.0  # metros: tamaño de la celda de barrio para el tono de los techos


def _hash01(value: int, salt: int = 0) -> float:
    return (zlib.crc32(f"wall:{value}:{salt}".encode()) & 0xFFFFFF) / 0xFFFFFF


def srgb(hex_colour: str) -> np.ndarray:
    digits = hex_colour.lstrip("#")
    return np.array([int(digits[i : i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def to_linear(rgb) -> np.ndarray:
    return np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0) ** 2.2


def warmth(rgb_srgb) -> float:
    """Qué tan cálido es un color (sRGB 0..1): rojo/ocre > 0, gris ~ 0, azul/verde < 0."""
    r, g, b = (float(c) for c in rgb_srgb[:3])
    hi = max(r, g, b, 1e-6)
    return float(np.clip((r - b) / hi + 0.3 * (r - g) / hi, -1.0, 1.0))


def palette(climate_code: str | None) -> tuple[np.ndarray, np.ndarray]:
    """(colores sRGB 0..1, pesos normalizados) de la paleta de ese clima; templado si no se conoce."""
    rows = PALETTES.get(climate_code or "", PALETTES["temperate"])
    colours = np.array([srgb(c) for c, _ in rows], dtype=np.float32)
    weights = np.array([w for _, w in rows], dtype=np.float64)
    return colours, weights / weights.sum()


def material_tone(tags: dict) -> np.ndarray | None:
    """Tono sRGB del material a la vista según OSM, o ``None`` (pintado, desconocido, o lo dibuja su estilo)."""
    for key in ("building:facade:material", "building:material"):
        value = str(tags.get(key, "")).strip().lower()
        if not value:
            continue
        for word in re.split(r"[;,\s]+", value):
            if word in MATERIAL_TONES:
                return srgb(MATERIAL_TONES[word])
    return None


def start_year(tags: dict) -> int | None:
    """Año de construcción de ``start_date`` (``1925``, ``1925-03``, ``~1930``, ``C19``…) o ``None``."""
    value = str(tags.get("start_date") or tags.get("construction_date") or "").strip()
    found = re.search(r"(1[0-9]{3}|20[0-9]{2})", value)
    if found:
        return int(found.group(1))
    century = re.match(r"^C(\d{2})$", value, re.IGNORECASE)
    return (int(century.group(1)) - 1) * 100 + 50 if century else None


def _kind(tags: dict) -> str:
    return str(tags.get("building") or tags.get("building:part") or "yes")


def _signature(tags: dict, poly, height: float) -> tuple:
    """Lo que tienen en común los bloques de un mismo conjunto: tipo, tamaño de planta, alto y década."""
    year = start_year(tags)
    return (_kind(tags), round(math.log(max(poly.area, 1.0)) * 8), round(height / 3.0), year // 10 if year else None)


def _house_like(tags: dict, poly, height: float) -> bool:
    kind = _kind(tags)
    return kind in HOUSE_KINDS or (kind in GENERIC_KINDS and poly.area < 260.0 and height < 9.5)


class _Groups:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, a: int, b: int) -> None:
        a, b = self.find(a), self.find(b)
        if a != b:
            self.parent[max(a, b)] = min(a, b)


def _age_shift(rgb: np.ndarray, year: int | None) -> np.ndarray:
    """Lo antiguo, algo más oscuro y amarillento; lo nuevo, algo más claro y limpio."""
    if year is None:
        return rgb
    if year < 1950:
        t = min(1.0, (1950 - year) / 120.0)
        return rgb * (1.0 - 0.10 * t) * np.array([1.0, 0.985, 0.95]) ** t
    if year >= 1995:
        t = min(1.0, (year - 1995) / 25.0)
        return rgb + (1.0 - rgb) * 0.12 * t
    return rgb


def _jitter(rgb: np.ndarray, seed: int, amount: float) -> np.ndarray:
    """Variación chica de luz y temperatura, para que dos muros del mismo color de paleta no sean idénticos."""
    light = 1.0 + (2 * _hash01(seed, 11) - 1) * amount
    temp = (2 * _hash01(seed, 12) - 1) * amount * 0.5
    return np.clip(rgb * light * np.array([1.0 + temp, 1.0, 1.0 - temp]), 0.0, 1.0)


def assign(items: list, climate_code: str | None, roof_rgb=None) -> dict[int, tuple[np.ndarray, str]]:
    """Color de fachada de cada edificio: {índice: (RGB lineal 0..1, fuente)}.

    ``items``: lista de (índice, osm_id, etiquetas, polígono, alto en metros). ``roof_rgb(polígono)`` devuelve el
    color sRGB 0..255 del techo visto desde arriba, o ``None`` (sin imagen satelital). La fuente es ``"material"``
    si salió del material de OSM y ``"paleta"`` si salió de la paleta regional."""
    if not items:
        return {}
    colours, weights = palette(climate_code)
    warm = np.array([warmth(c) for c in colours])
    n = len(items)
    polys = [it[3] for it in items]
    tree = shapely.STRtree(polys)

    # --- conjuntos: partes de un mismo edificio, mismo osm_id, y bloques iguales vecinos (no casas)
    groups = _Groups(n)
    by_id: dict[int, int] = {}
    sigs = [_signature(it[2], it[3], it[4]) for it in items]
    house = [_house_like(it[2], it[3], it[4]) for it in items]
    for i, (_, osm_id, tags, poly, _) in enumerate(items):
        if osm_id in by_id:
            groups.join(i, by_id[osm_id])
        by_id.setdefault(osm_id, i)
    pairs = tree.query(polys, predicate="dwithin", distance=GROUP_GAP)
    for i, j in zip(*pairs):
        i, j = int(i), int(j)
        if j <= i:
            continue
        ti, tj = items[i][2], items[j][2]
        if "building:part" in ti and "building:part" in tj and polys[i].distance(polys[j]) < 0.5:
            groups.join(i, j)  # las partes de un mismo edificio comparten el muro
        elif not house[i] and not house[j] and sigs[i] == sigs[j] and _kind(ti) not in GENERIC_KINDS | {"commercial", "retail"}:
            groups.join(i, j)
        elif not house[i] and not house[j] and sigs[i] == sigs[j] and sigs[i][3] is not None:
            groups.join(i, j)  # misma época declarada: un conjunto aunque el tipo sea genérico
    members: dict[int, list[int]] = {}
    for i in range(n):
        members.setdefault(groups.find(i), []).append(i)

    # --- entorno: tono de los techos del barrio, si hay imagen
    cell_warmth: dict[tuple, float] = {}
    if roof_rgb is not None:
        samples: dict[tuple, list[float]] = {}
        for poly in polys:
            seen = roof_rgb(poly)
            if seen is None:
                continue
            rgb = np.asarray(seen, dtype=np.float32)[:3] / 255.0
            hi, lo = float(rgb.max()), float(rgb.min())
            if hi < 0.12 or rgb[1] > rgb[0] * 1.04:  # sombra o vegetación: no dice nada del barrio
                continue
            c = polys[0].centroid if poly.is_empty else poly.centroid
            key = (int(c.x // SURROUNDINGS), int(c.y // SURROUNDINGS))
            samples.setdefault(key, []).append(warmth(rgb) if hi - lo > 0.06 else 0.0)
        cell_warmth = {k: float(np.median(v)) for k, v in samples.items() if len(v) >= 3}

    # --- elección: por conjunto, en orden de osm_id, evitando el color del vecino contiguo
    unit_seed = {root: min(items[i][1] for i in idx) for root, idx in members.items()}
    order = sorted(members, key=lambda root: unit_seed[root])
    chosen: dict[int, int] = {}  # raíz del conjunto -> índice de paleta
    near = tree.query(polys, predicate="dwithin", distance=NEIGHBOUR_GAP)
    neighbours: dict[int, set] = {}
    for i, j in zip(*near):
        if groups.find(int(i)) != groups.find(int(j)):
            neighbours.setdefault(groups.find(int(i)), set()).add(groups.find(int(j)))
    result: dict[int, tuple[np.ndarray, str]] = {}
    for root in order:
        idx = members[root]
        seed = unit_seed[root]
        c = shapely.unary_union([polys[i] for i in idx]).centroid if len(idx) > 1 else polys[idx[0]].centroid
        w = weights.copy()
        local = cell_warmth.get((int(c.x // SURROUNDINGS), int(c.y // SURROUNDINGS)))
        if local is not None:
            w = w * np.exp(2.2 * np.clip(local, -0.5, 0.6) * warm)
        taken = {chosen[o] for o in neighbours.get(root, ()) if o in chosen}
        if len(taken) < len(w):
            w[list(taken)] = 0.0
        w = w / w.sum()
        pick = int(np.searchsorted(np.cumsum(w), _hash01(seed, 1) * 0.999999, side="right"))
        chosen[root] = min(pick, len(w) - 1)
        base = colours[chosen[root]]
        many = len({items[i][1] for i in idx}) > 1
        for i in idx:
            _, osm_id, tags, _, _ = items[i]
            tone = material_tone(tags)
            source = "material" if tone is not None else "paleta"
            rgb = tone if tone is not None else base
            # En un conjunto la variación es mínima; una casa suelta varía más.
            rgb = _jitter(rgb, osm_id, 0.025 if many else 0.07 if house[i] else 0.045)
            rgb = _age_shift(rgb, start_year(tags))
            result[items[i][0]] = (to_linear(rgb), source)
    return result
