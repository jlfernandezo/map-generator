"""Relieve urbano de la lejanía: la ciudad lejana como bloques con alturas, no como un llano.

Alrededor de la franja (fuera de ella y de su margen) se tiende una grilla de celdas de 100–200 m. Cada celda
recibe una altura:

1. **Datos de OSM.** Los edificios con ``height`` o ``building:levels`` (consulta liviana: solo su centro y sus
   etiquetas) caen en su celda; la altura de la celda es un percentil de las alturas de la celda (la masa del
   barrio, no la torre que sobresale: las torres de 40 m o más ya van como prismas en ``backdrop``).
2. **Uso de suelo.** Donde OSM no da alturas, el ``landuse`` urbano (residencial, comercial, industrial…) da una
   altura plausible baja.
3. **Satélite.** Sin datos de OSM (sin red, sin caché), la imagen satelital dice qué celdas parecen ciudad
   (poca vegetación y mucho contraste: techos y calles) y les da una altura baja.

Las alturas varían un poco por celda, de forma determinista (semilla por índice de celda), para que el perfil no
sea una mesa. Cada celda lleva de uno a tres bloques en sus cuartos, con calles entre ellos y alturas escalonadas; un bloque
en ladera no va. Cada anillo es una sola malla sin textura: techos con el color de la foto, paredes en tono
neutro según su orientación, todo perdiéndose en la bruma con la distancia.
"""

from __future__ import annotations

import json

import numpy as np
import shapely

from .gltf import MeshBuilder

LEVEL = 3.0
MIN_KNOWN = 6.0  # metros: más bajo que esto la celda no se levanta (el suelo con su foto basta)
QUERY_LEVELS = 3  # la consulta pide edificios de 3 pisos o más, o con ``height``
PERCENTILE = 60.0
STEP = 3.0  # metros: un piso
STEEP = 0.15  # desnivel por metro de celda desde el que una celda sin datos de OSM se tiene por cerro
MAX_CELLS = 60_000  # por anillo: si la grilla pasa de esto, las celdas se agrandan

# Altura típica de cada uso de suelo urbano, en metros (lo que se ve de lejos: techos de 1–4 pisos).
LANDUSE_HEIGHT = {
    "commercial": 13.0,
    "retail": 10.0,
    "residential": 7.5,
    "industrial": 9.0,
    "education": 9.0,
    "institutional": 10.0,
    "civic": 10.0,
    "military": 6.0,
    "garages": 3.5,
}

BASE = np.array([0.36, 0.35, 0.33], dtype=np.float32)  # hormigón y techos, atenuados (lineal, como en glTF)
HAZE = np.array([0.55, 0.60, 0.68], dtype=np.float32)  # el cielo bajo del horizonte
HAZE_M = 9_000.0  # a esta distancia el color ya es casi dos tercios bruma


def building_height(tags: dict) -> float | None:
    """Alto de un edificio según ``height``/``building:levels``, o None."""
    for key in ("height", "building:height"):
        raw = str(tags.get(key, "")).replace(",", ".").replace("m", "").strip()
        try:
            v = float(raw.split()[0])
            if 0 < v < 1000:
                return v
        except (ValueError, IndexError):
            pass
    try:
        lv = float(str(tags.get("building:levels", "")).replace(",", ".").split()[0])
    except (ValueError, IndexError):
        return None
    return lv * LEVEL + 1.5 if 0 < lv < 300 else None


def buildings_query(south: float, west: float, north: float, east: float) -> str:
    """Consulta liviana: solo centro y etiquetas de los edificios con alto o de varios pisos."""
    box = f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}"
    levels = f"^([{QUERY_LEVELS}-9]|[1-9][0-9])"
    return ("[out:json][timeout:180];("
            f"way[\"building\"][\"height\"]({box});way[\"building\"][\"building:levels\"~\"{levels}\"]({box});"
            ");out tags center qt;")  # fmt: skip


def landuse_query(south: float, west: float, north: float, east: float) -> str:
    box = f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}"
    kinds = "|".join(LANDUSE_HEIGHT)
    return f"[out:json][timeout:180];way[\"landuse\"~\"^({kinds})$\"]({box});out tags geom qt;"


def centres(elements: list[dict], to_local) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(x, y, alto) de los edificios de una respuesta con ``center`` (o ``geometry``)."""
    lat, lon, hs = [], [], []
    for el in elements:
        h = building_height(el.get("tags") or {})
        if h is None:
            continue
        c = el.get("center")
        if c is None and el.get("geometry"):
            g = el["geometry"]
            c = {"lat": sum(p["lat"] for p in g) / len(g), "lon": sum(p["lon"] for p in g) / len(g)}
        if c is None:
            continue
        lat.append(c["lat"])
        lon.append(c["lon"])
        hs.append(h)
    if not hs:
        e = np.zeros(0)
        return e, e, e
    x, y = to_local(np.array(lat), np.array(lon))
    return np.asarray(x, float), np.asarray(y, float), np.asarray(hs, float)


def landuse_polygons(elements: list[dict], to_local) -> list[tuple[shapely.Geometry, float]]:
    """(polígono local, altura típica) de cada ``landuse`` urbano de la respuesta."""
    out = []
    for el in elements:
        kind = (el.get("tags") or {}).get("landuse")
        geom = el.get("geometry") or []
        if kind not in LANDUSE_HEIGHT or len(geom) < 4:
            continue
        x, y = to_local(np.array([g["lat"] for g in geom]), np.array([g["lon"] for g in geom]))
        poly = shapely.Polygon(np.column_stack([x, y]))
        if not poly.is_valid:
            poly = poly.buffer(0)
        if not poly.is_empty and poly.area > 100.0:
            out.append((poly, LANDUSE_HEIGHT[kind]))
    return out


def urban_score(rgb: np.ndarray) -> float:
    """Cuánto parece ciudad un trozo de imagen satelital (0–1): poca vegetación, poca agua y mucho contraste."""
    px = np.asarray(rgb, dtype=np.float32).reshape(-1, 3)
    if len(px) == 0:
        return 0.0
    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    green = (2 * g - r - b) > 18.0
    water = (b > r + 12.0) & (b > g) & ((r + g + b) < 300.0)
    bare = ~(green | water)
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    texture = float(np.clip((np.std(lum) - 8.0) / 22.0, 0.0, 1.0))
    return float(bare.mean() * texture)


class Grid:
    """Grilla de celdas de ``cell`` m alineada a múltiplos de ``cell`` que cubre ``bounds``."""

    def __init__(self, bounds, cell: float):
        x0, y0, x1, y1 = bounds
        self.cell = cell
        self.i0, self.j0 = int(np.floor(x0 / cell)), int(np.floor(y0 / cell))
        self.nx = max(1, int(np.ceil(x1 / cell)) - self.i0)
        self.ny = max(1, int(np.ceil(y1 / cell)) - self.j0)
        ii, jj = np.meshgrid(np.arange(self.nx) + self.i0, np.arange(self.ny) + self.j0)
        self.ii, self.jj = ii, jj
        self.cx, self.cy = (ii + 0.5) * cell, (jj + 0.5) * cell

    def index(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        i = np.floor(np.asarray(x) / self.cell).astype(np.int64) - self.i0
        j = np.floor(np.asarray(y) / self.cell).astype(np.int64) - self.j0
        ok = (i >= 0) & (i < self.nx) & (j >= 0) & (j < self.ny)
        return i, j, ok


def _jitter(ii: np.ndarray, jj: np.ndarray, salt: int = 0) -> np.ndarray:
    """Número en [0, 1) fijo para cada celda (hash entero del índice): las mismas alturas en cada corrida."""
    h = (ii.astype(np.int64) * 73856093) ^ (jj.astype(np.int64) * 19349663) ^ (salt * 83492791)
    h = (h ^ (h >> 13)) * 1274126177
    return ((h ^ (h >> 16)) & 0xFFFF).astype(np.float64) / 65536.0


def cell_heights(grid: Grid, mask: np.ndarray, known=None, landuse=None, satellite=None, cap: float | None = None,
                 percentile: float = PERCENTILE) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """Altura de cada celda de ``grid`` (0 = sin bloque) y de dónde salió (0 nada, 1 OSM, 2 uso de suelo, 3 satélite).

    ``known`` es (x, y, alto) de edificios; ``landuse`` una lista de (polígono, alto); ``satellite`` una función
    ``score(cx, cy, cell) -> 0..1`` con el aspecto urbano de cada celda."""
    H = np.zeros((grid.ny, grid.nx))
    src = np.zeros((grid.ny, grid.nx), dtype=np.int8)
    jit = _jitter(grid.ii, grid.jj)
    fallback = np.zeros_like(H)
    if landuse:
        polys = [p for p, _ in landuse]
        tree = shapely.STRtree(polys)
        pts = shapely.points(grid.cx[mask], grid.cy[mask])
        pi, gi = tree.query(pts, predicate="within")
        vals = np.zeros(int(mask.sum()))
        np.maximum.at(vals, pi, np.array([landuse[k][1] for k in gi]) if len(gi) else np.zeros(0))
        fallback[mask] = vals
        src[mask & (fallback > 0)] = 2
    if satellite is not None:
        need = mask & (fallback <= 0)
        if need.any():
            score = np.asarray(satellite(grid.cx[need], grid.cy[need], grid.cell), dtype=float)
            sat_h = np.where(score > 0.45, 4.0 + 6.0 * np.clip((score - 0.45) / 0.4, 0, 1), 0.0)
            fallback[need] = sat_h
            src[need & (fallback > 0)] = 3
    # Variación de ±25 % por celda para el uso de suelo y el satélite: alturas plausibles, no una mesa.
    H = np.where(fallback > 0, fallback * (0.75 + 0.5 * jit), 0.0)
    if known is not None and len(known[0]):
        i, j, ok = grid.index(known[0], known[1])
        i, j, hs = i[ok], j[ok], np.asarray(known[2])[ok]
        if len(hs):
            flat = j * grid.nx + i
            order = np.argsort(flat, kind="stable")
            flat, hs = flat[order], hs[order]
            keys, start, counts = np.unique(flat, return_index=True, return_counts=True)
            for k, s, c in zip(keys, start, counts):
                jj, ii = divmod(int(k), grid.nx)
                if not mask[jj, ii]:
                    continue
                h = float(np.percentile(hs[s : s + c], percentile))
                if c < 3:  # pocos datos: no más que lo que dicen, pero sin bajar del barrio que los rodea
                    h = max(H[jj, ii], 0.7 * h)
                H[jj, ii] = h
                src[jj, ii] = 1
    if cap is not None:
        H = np.minimum(H, cap)
    H[~mask] = 0.0
    low = H < MIN_KNOWN
    H[low] = 0.0
    src[low] = 0
    return H, src


# Tono de cada orientación de pared (oeste, este, sur, norte): de lejos se lee el volumen y no un cartón plano.
WALL_SHADE = {(-1, 0): 0.74, (1, 0): 0.9, (0, -1): 0.8, (0, 1): 0.96}
MAX_SLOPE = 0.12  # desnivel por metro de lado desde el que un bloque se tiene por ladera y no va


def block_layout(grid: Grid, H: np.ndarray, max_per_cell: int = 3) -> dict:
    """Los bloques de cada celda: de 1 a ``max_per_cell`` en los cuartos de la celda, con calles entre ellos.

    Cuántos depende de la altura (lo bajo, un bloque; lo alto, más); cuáles cuartos, cuánto se retiran del
    borde (la calle) y qué tan altos (alrededor de la altura de la celda) sale de una semilla por celda, así
    que el resultado es siempre el mismo. Devuelve arreglos por bloque: x0, y0, x1, y1, alto y la celda."""
    jj, ii = np.nonzero(H > 0)
    if not len(jj):
        e = np.zeros(0)
        return {"x0": e, "y0": e, "x1": e, "y1": e, "h": e, "j": e.astype(int), "i": e.astype(int)}
    gi, gj = grid.ii[jj, ii], grid.jj[jj, ii]
    h = H[jj, ii]
    want = np.clip(1 + (h >= 10.0) + (h >= 20.0), 1, max_per_cell)
    # Rango de cada cuarto en su celda según una semilla: los primeros ``want`` llevan bloque.
    keys = np.stack([_jitter(gi, gj, 11 + q) for q in range(4)], axis=1)
    rank = np.argsort(np.argsort(keys, axis=1), axis=1)
    pick = rank < want[:, None]
    c, half = grid.cell, grid.cell / 2
    out = {k: [] for k in ("x0", "y0", "x1", "y1", "h", "j", "i")}
    for q, (qx, qy) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
        sel = pick[:, q]
        if not sel.any():
            continue
        si, sj = gi[sel], gj[sel]
        bx0, by0 = si * c + qx * half, sj * c + qy * half
        # Retiro de cada lado: entre 8 y 24 % del cuarto (calles de unos 10–40 m entre bloques en celdas de 100–200 m).
        r = [(0.08 + 0.16 * _jitter(si, sj, 20 + 4 * q + k)) * half for k in range(4)]
        # Si el cuarto vecino de la celda está vacío, el bloque se estira hacia allá (manzanas de forma variada).
        grow_x = ~pick[sel, q ^ 1] & (_jitter(si, sj, 40 + q) < 0.3)
        grow_y = ~pick[sel, q ^ 2] & (_jitter(si, sj, 50 + q) < 0.3)
        x0 = bx0 + r[0] - np.where(grow_x & (qx == 1), half, 0.0)
        x1 = bx0 + half - r[1] + np.where(grow_x & (qx == 0), half, 0.0)
        y0 = by0 + r[2] - np.where(grow_y & (qy == 1), half, 0.0)
        y1 = by0 + half - r[3] + np.where(grow_y & (qy == 0), half, 0.0)
        hv = h[sel] * (0.5 + 1.0 * _jitter(si, sj, 60 + q)) * np.where(_jitter(si, sj, 70 + q) < 0.12, 1.7, 1.0)  # alguno sobresale
        out["x0"].append(x0), out["y0"].append(y0), out["x1"].append(x1), out["y1"].append(y1)
        out["h"].append(np.maximum(np.round(hv / STEP) * STEP, STEP * 2))
        out["j"].append(jj[sel]), out["i"].append(ii[sel])
    return {k: np.concatenate(v) for k, v in out.items()}


def blocks(grid: Grid, H: np.ndarray, ground, dist: np.ndarray, sink: float = 1.5, roof=None, max_per_cell: int = 3,
           fade=None) -> MeshBuilder:  # fmt: skip
    """Una malla con los bloques de todas las celdas (ver ``block_layout``): techo y cuatro paredes cada uno.

    ``ground(x, y)`` (vectorizada) da el suelo; el bloque se apoya en el punto más bajo de sus esquinas y no va si
    el suelo bajo él tiene mucha pendiente (una ladera). ``roof`` (ny, nx, 3), si está, es el color lineal de
    los techos de cada celda (el de la imagen satelital): de arriba la ciudad sigue pareciéndose a la foto. Las
    paredes van en tono neutro, más claro o más oscuro según hacia dónde miran, y todo se pierde en la bruma: con
    ``fade(colores, distancia, altura)`` (``mapgen.aerial.fade``), la del lugar; sin él, un tono fijo."""
    m = MeshBuilder()
    L = block_layout(grid, H, max_per_cell)
    if not len(L["h"]):
        return m
    x0, y0, x1, y1 = L["x0"], L["y0"], L["x1"], L["y1"]
    corners = np.stack([np.asarray(ground(px, py), dtype=float) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])
    lo, hi = corners.min(axis=0), corners.max(axis=0)
    side = np.maximum(x1 - x0, y1 - y0)
    ok = (hi - lo) <= MAX_SLOPE * side + 1.0
    if not ok.any():
        return m
    x0, y0, x1, y1, j, i = x0[ok], y0[ok], x1[ok], y1[ok], L["j"][ok], L["i"][ok]
    bottom = lo[ok] - sink
    top = hi[ok] + L["h"][ok]
    n = len(top)
    haze = (1.0 - np.exp(-np.asarray(dist)[j, i] / HAZE_M))[:, None]
    tint = (0.82 + 0.3 * _jitter(np.round(x0).astype(np.int64), np.round(y0).astype(np.int64), 7))[:, None]
    base = BASE * tint
    roof_c = base
    if roof is not None:
        rc = roof[j, i]
        roof_c = np.where(np.isfinite(rc).all(axis=1, keepdims=True), np.nan_to_num(rc), base)
    quad = np.array([0, 1, 2, 0, 2, 3])

    def emit(pos, normal, colour):
        k = len(pos)
        m.add(pos.reshape(-1, 3), np.asarray(normal, dtype=np.float32), (np.arange(k)[:, None] * 4 + quad).ravel(),
              None, np.repeat(far_colour(colour), 4, axis=0))  # fmt: skip

    def far_colour(colour):
        if fade is not None:
            return fade(np.broadcast_to(colour, (n, 3)), np.asarray(dist)[j, i], (bottom + top) / 2.0)
        return (colour * (1 - haze) + HAZE * haze).astype(np.float32)

    t = top
    emit(np.stack([np.stack([x0, y0, t], -1), np.stack([x1, y0, t], -1), np.stack([x1, y1, t], -1), np.stack([x0, y1, t], -1)], 1),
         (0.0, 0.0, 1.0), roof_c * 0.95)  # fmt: skip
    b = bottom
    walls = [((-1, 0), (x0, y1), (x0, y0)), ((1, 0), (x1, y0), (x1, y1)), ((0, -1), (x0, y0), (x1, y0)), ((0, 1), (x1, y1), (x0, y1))]
    for (nx_, ny_), (px, py), (qx, qy) in walls:
        shade = WALL_SHADE[(nx_, ny_)] * (0.92 + 0.16 * _jitter(np.arange(n), np.full(n, nx_ * 3 + ny_), 9))
        pos = np.stack([np.stack([px, py, b], -1), np.stack([qx, qy, b], -1), np.stack([qx, qy, t], -1), np.stack([px, py, t], -1)], 1)
        emit(pos, (nx_, ny_, 0.0), base * shade[:, None])
    return m


def ring_grid(area, cell: float) -> Grid:
    """Grilla para ``area``; con celdas más grandes si se pasaría de ``MAX_CELLS``."""
    x0, y0, x1, y1 = area.bounds
    while ((x1 - x0) / cell) * ((y1 - y0) / cell) > MAX_CELLS * 4 and cell < 400.0:
        cell *= 1.25
    return Grid(area.bounds, cell)


def ring_mesh(area, hole, cell: float, ground, strip, known=None, landuse=None, satellite=None, cap=None,
              percentile: float = PERCENTILE, max_per_cell: int = 3, min_height: float = MIN_KNOWN, fade=None) -> tuple[MeshBuilder, dict]:  # fmt: skip
    """La malla de un anillo: celdas con el centro en ``area`` que no tocan ``hole`` (la franja con su margen).

    ``ground(x, y)`` (vectorizada) da la altura del suelo ya medida desde el origen."""
    grid = ring_grid(area, cell)
    mask = shapely.contains_xy(area, grid.cx, grid.cy)
    if hole is not None and not hole.is_empty:
        mask &= ~shapely.contains_xy(hole.buffer(grid.cell * 0.72), grid.cx, grid.cy)
    H, src = cell_heights(grid, mask, known, landuse, satellite, cap, percentile)
    low = H < min_height  # en el anillo lejano lo de uno o dos pisos queda tapado: no vale sus triángulos
    H[low], src[low] = 0.0, 0
    on = H > 0
    guess = on & (src != 1)
    if guess.any():  # en ladera empinada (un cerro) una altura supuesta haría terrazas: solo con datos de OSM
        x, y, h = grid.cx[guess], grid.cy[guess], grid.cell / 2
        z = np.stack([np.asarray(ground(x + dx, y + dy), dtype=float) for dx, dy in ((-h, -h), (h, -h), (h, h), (-h, h))])
        steep = np.zeros_like(guess)
        steep[guess] = (z.max(axis=0) - z.min(axis=0)) > STEEP * grid.cell
        H[steep], src[steep] = 0.0, 0
        on = H > 0
    dist = np.zeros_like(H)
    if on.any():
        dist[on] = shapely.distance(strip, shapely.points(grid.cx[on], grid.cy[on]))
    roof = None
    if satellite is not None and hasattr(satellite, "colour") and on.any():
        roof = np.full(H.shape + (3,), np.nan)
        roof[on] = satellite.colour(grid.cx[on], grid.cy[on], grid.cell)
    mesh = blocks(grid, H, ground, dist, roof=roof, max_per_cell=max_per_cell, fade=fade)
    stats = {"cell_m": round(grid.cell, 1), "cells": int(on.sum()), "from_osm": int((src == 1).sum()),
             "from_landuse": int((src == 2).sum()), "from_satellite": int((src == 3).sum())}  # fmt: skip
    if on.any():
        stats["p90_m"] = round(float(np.percentile(H[on], 90)), 1)
    return mesh, stats


class satellite_sampler:
    """Muestreo de una imagen PIL que cubre ``rect`` (x0, y0, x1, y1; arriba el norte), celda por celda.

    Llamada como ``score(cx, cy, cell)`` da el aspecto urbano (0–1); ``colour`` el color medio lineal."""

    def __init__(self, image, rect):
        self.arr = np.asarray(image.convert("RGB"), dtype=np.uint8)  # en bytes: la imagen lejana es grande
        self.rect = rect

    def _patches(self, cx, cy, cell):
        h, w = self.arr.shape[:2]
        x0, y0, x1, y1 = self.rect
        half = cell / 2
        for x, y in zip(cx, cy):
            c0 = max(int((x - half - x0) / (x1 - x0) * w), 0)
            c1 = min(int(np.ceil((x + half - x0) / (x1 - x0) * w)), w)
            r0 = max(int((y1 - (y + half)) / (y1 - y0) * h), 0)
            r1 = min(int(np.ceil((y1 - (y - half)) / (y1 - y0) * h)), h)
            yield self.arr[r0:r1, c0:c1].astype(np.float32) if c1 - c0 >= 2 and r1 - r0 >= 2 else None

    def __call__(self, cx, cy, cell):
        return np.array([urban_score(p) if p is not None else 0.0 for p in self._patches(cx, cy, cell)])

    def colour(self, cx, cy, cell):
        out = np.full((len(cx), 3), np.nan)
        for k, p in enumerate(self._patches(cx, cy, cell)):
            if p is not None:
                out[k] = (p.reshape(-1, 3).mean(axis=0) / 255.0) ** 2.2
        return out


def fetch_osm(fetcher, proj, bounds) -> tuple[tuple | None, list | None, list[str]]:
    """Edificios con alto y uso de suelo urbano del rectángulo local ``bounds``. Lo que falle queda en None."""
    from .fetch import FetchError
    from .osm import OVERPASS_URLS, _complete

    lat_s, lon_w = proj.to_geo(bounds[0], bounds[1])
    lat_n, lon_e = proj.to_geo(bounds[2], bounds[3])
    box = (float(lat_s), float(lon_w), float(lat_n), float(lon_e))
    notes: list[str] = []
    known = landuse = None
    for name, maker in (("edificios", buildings_query), ("uso de suelo", landuse_query)):
        query = maker(*box)
        try:
            data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query, rounds=2, check=_complete))
        except (FetchError, ValueError) as exc:
            notes.append(f"Relieve urbano sin {name} de OSM: {exc}")
            continue
        elements = [e for e in data.get("elements", []) if e.get("type") == "way"]
        if maker is buildings_query:
            known = centres(elements, proj.to_local)
        else:
            landuse = landuse_polygons(elements, proj.to_local)
    return known, landuse, notes
