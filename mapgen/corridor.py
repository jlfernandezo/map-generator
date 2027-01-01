"""Modo corredor: el mapa solo en una franja alrededor de una línea (el trazado de un metro o un tren).

La franja se parte en tramos a lo largo del eje y cada tramo se genera por separado, bajando solo sus
datos, con el mismo generador de ``mapgen generate``. Para que los tramos calcen:

* Todos comparten un origen geográfico y una grilla de terreno global: cada tramo se calcula en un
  cuadrado (su parte de la franja más un margen de contexto) cuyas esquinas caen en esa grilla.
* La franja se reparte sin traslapes: a cada tramo le toca lo que queda más cerca de su parte del eje.
  Suelo, agua y calles se cortan exactamente en ese límite; edificios, árboles y mobiliario van enteros
  al tramo que contiene su centro.
* El relieve de cada tramo se cose al de los vecinos ya generados, así el corte no deja escalón.

Cada ``.glb`` queda en metros alrededor del centro de su cuadrado; ``corredor.json`` dice dónde va ese
centro respecto del origen común (``offset``). Ver ``generate_corridor``.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import time
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Callable

import numpy as np
import shapely
import shapely.affinity
from shapely.geometry import LineString, MultiPoint, Polygon
from shapely.ops import substring, unary_union

from .geo import Projection
from .gltf import MeshBuilder, Node

INDEX = "corredor.json"
STATE = "_estado"  # carpeta con lo necesario para continuar una corrida interrumpida
PLAN_VERSION = 2  # cambia cuando cambia el reparto de la franja: los tramos de una corrida anterior ya no sirven
MARGIN = 40.0  # contexto alrededor de cada tramo: lo que se calcula de más para que el borde salga igual en los dos vecinos
SAMPLE = 20.0  # cada cuántos metros se muestrea el eje para repartir la franja
# Nodos que no se cortan: los edificios van enteros y las señales ya vienen filtradas por su poste.
WHOLE = ("PowerLines", "PowerDistant", "PowerTowers", "PowerPoles", "Buildings", "Details", "Signs", "FrontFences", "FrontYards")  # los lotes van enteros en el tramo de su casa


@dataclass(frozen=True)
class Shifted(Projection):
    """Proyección del origen común, con las coordenadas medidas desde el centro de un tramo."""

    dx: float = 0.0
    dy: float = 0.0

    def to_local(self, lat, lon):
        x, y = super().to_local(lat, lon)
        return x - self.dx, y - self.dy

    def to_geo(self, x, y):
        return super().to_geo(np.asarray(x, dtype=np.float64) + self.dx, np.asarray(y, dtype=np.float64) + self.dy)


# ------------------------------------------------------------------ lectura del trazado


def _as_lines(geometry: dict) -> list[list]:
    kind = geometry.get("type")
    if kind == "LineString":
        return [geometry["coordinates"]]
    if kind == "MultiLineString":
        return list(geometry["coordinates"])
    if kind == "GeometryCollection":
        return [line for g in geometry.get("geometries", []) for line in _as_lines(g)]
    return []


def _geojson_geometries(data: dict) -> list[dict]:
    if data.get("type") == "FeatureCollection":
        return [f["geometry"] for f in data.get("features", []) if f.get("geometry")]
    if data.get("type") == "Feature":
        return [data["geometry"]]
    return [data]


def parse_path(text: str, name: str = "") -> list[np.ndarray]:
    """Trazado como lista de líneas, cada una un arreglo de (lat, lon).

    Acepta GeoJSON (``LineString`` o ``MultiLineString``, solo o dentro de ``Feature`` / ``FeatureCollection``,
    con coordenadas lon, lat como manda el formato), un ``.json`` con una lista de puntos ``[lat, lon]`` (o
    una lista de listas, una por línea) y un ``.csv`` con una fila ``lat,lon`` por punto.
    """
    lines: list[np.ndarray] = []
    stripped = text.lstrip("﻿ \t\r\n")
    if stripped[:1] in "{[":
        data = json.loads(stripped)
        if isinstance(data, dict):
            for geometry in _geojson_geometries(data):
                for coords in _as_lines(geometry):
                    arr = np.asarray(coords, dtype=np.float64)
                    lines.append(arr[:, [1, 0]])  # GeoJSON trae lon, lat
        else:
            groups = data if data and isinstance(data[0][0], (list, tuple)) else [data]
            lines = [np.asarray(group, dtype=np.float64)[:, :2] for group in groups]
    else:
        rows = []
        for row in csv.reader(stripped.splitlines()):
            try:
                rows.append((float(row[0]), float(row[1])))
            except (ValueError, IndexError):
                continue  # encabezado o línea en blanco
        lines = [np.asarray(rows, dtype=np.float64)] if rows else []
    lines = [line for line in lines if len(line) >= 2]
    if not lines:
        raise ValueError(f"El trazado {name or 'indicado'} no tiene ninguna línea: se espera GeoJSON LineString/MultiLineString, o puntos lat,lon")
    for line in lines:
        if np.abs(line[:, 0]).max() > 85.0 or np.abs(line[:, 1]).max() > 180.0:
            raise ValueError("El trazado tiene coordenadas fuera de rango (¿lat y lon al revés?)")
    return lines


def read_path(path: str) -> list[np.ndarray]:
    return parse_path(Path(path).read_text(encoding="utf-8"), str(path))


def parse_polygons(text: str) -> list[list[np.ndarray]]:
    """Polígonos de un GeoJSON, cada uno como lista de anillos (lat, lon); el primero es el contorno."""
    out = []
    for geometry in _geojson_geometries(json.loads(text.lstrip("﻿ \t\r\n"))):
        kind = geometry.get("type")
        groups = [geometry["coordinates"]] if kind == "Polygon" else geometry["coordinates"] if kind == "MultiPolygon" else []
        for rings in groups:
            out.append([np.asarray(ring, dtype=np.float64)[:, [1, 0]] for ring in rings])
    return out


def parse_ranges(text: str | None) -> list[tuple[float, float]]:
    """``"1200-1850,4000-4600"`` -> [(1200, 1850), (4000, 4600)], en metros a lo largo del eje."""
    out = []
    for part in (text or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            a, b = (float(v) for v in part.replace(":", "-").split("-"))
        except ValueError:
            raise ValueError(f"Tramo a excluir mal escrito: «{part}». Se escribe DESDE-HASTA en metros, por ejemplo 1200-1850") from None
        out.append((min(a, b), max(a, b)))
    return out


def parse_widths(text: str | None) -> list[tuple[float, float, float]]:
    """``"1200-1850:350,4000-4600:120"`` -> [(1200, 1850, 350), (4000, 4600, 120)]: otro ancho por lado en esos tramos."""
    out = []
    for part in (text or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            span, w = part.rsplit(":", 1)
            a, b = (float(v) for v in span.split("-"))
            w = float(w)
        except ValueError:
            raise ValueError(f"Ancho por tramo mal escrito: «{part}». Se escribe DESDE-HASTA:ANCHO en metros, por ejemplo 1200-1850:350") from None
        if w < 10.0:
            raise ValueError(f"El ancho del tramo «{part}» debe ser de al menos 10 metros por lado")
        out.append((min(a, b), max(a, b), w))
    return out


ELEVATED_QUERY = """[out:json][timeout:60][bbox:{s},{w},{n},{e}];
(
  way["railway"~"^(rail|subway|light_rail|monorail|narrow_gauge|tram)$"]["bridge"]["bridge"!="no"];
  way["railway"~"^(rail|subway|light_rail|monorail|narrow_gauge|tram)$"]["layer"~"^[1-9]"];
);
out geom;"""
ELEVATED_NEAR = 25.0  # m: el eje corre en alto donde pasa a esta distancia de una vía en puente o con capa sobre cero
ELEVATED_MIN = 60.0  # m: tramos en alto más cortos que esto (un paso sobre una calle) no cambian el ancho


def elevated_ranges(lines: list[LineString], elevated: list[LineString], near: float = ELEVATED_NEAR,
                    shortest: float = ELEVATED_MIN) -> list[tuple[float, float]]:
    """Tramos del eje (distancias acumuladas sobre todas las líneas) que van junto a una vía en alto."""
    if not elevated:
        return []
    zone = unary_union([g.buffer(near, cap_style="flat") for g in elevated])
    out = []
    base = 0.0
    for line in lines:
        for piece in getattr(line.intersection(zone), "geoms", [line.intersection(zone)]):
            if piece.is_empty or piece.geom_type != "LineString" or piece.length < shortest:
                continue
            ends = [line.project(shapely.Point(piece.coords[0])), line.project(shapely.Point(piece.coords[-1]))]
            out.append((base + min(ends), base + max(ends)))
        base += line.length
    out.sort()
    merged: list[tuple[float, float]] = []
    for a, b in out:
        if merged and a <= merged[-1][1] + shortest:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def fetch_elevated(fetcher, lines_geo: list[np.ndarray], proj: Projection) -> list[LineString]:
    """Vías férreas en puente o en alto en el recuadro del trazado, en metros del origen. Si no sale, ninguna."""
    from .osm import OVERPASS_URLS, _complete

    allpts = np.vstack(lines_geo)
    pad = 0.002
    query = ELEVATED_QUERY.format(s=f"{allpts[:, 0].min() - pad:.6f}", w=f"{allpts[:, 1].min() - pad:.6f}",
                                  n=f"{allpts[:, 0].max() + pad:.6f}", e=f"{allpts[:, 1].max() + pad:.6f}")  # fmt: skip
    key = "overpass:" + query
    try:
        if getattr(fetcher, "offline", False) and fetcher._read_cache(key, _complete) is None:
            return []
        data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key=key, rounds=1, timeout=65.0, check=_complete))
    except Exception:
        return []
    out = []
    for el in data.get("elements", []):
        geometry = el.get("geometry") or []
        if len(geometry) >= 2:
            x, y = proj.to_local(np.array([g["lat"] for g in geometry]), np.array([g["lon"] for g in geometry]))
            out.append(LineString(np.column_stack([x, y])))
    return out


# ------------------------------------------------------------------ reparto de la franja en tramos


@dataclass
class Part:
    """Un tramo de la franja, en metros del origen común (x al este, y al norte)."""

    index: int
    line: int
    start: float  # distancia a lo largo del eje donde empieza (acumulada sobre todas las líneas)
    end: float
    clip: object  # su parte de la franja: aquí se corta el suelo y se deciden árboles y mobiliario
    cell: object  # todo lo que queda más cerca de su parte del eje, dentro o fuera de la franja: decide los edificios
    centre: tuple[float, float] = (0.0, 0.0)
    radius: float = 0.0
    chunk_size: float = 512.0

    @property
    def name(self) -> str:
        return f"parte_{self.index:03d}"


@dataclass
class Plan:
    origin: tuple[float, float]
    width: float
    chunk: float
    lines: list  # LineString en metros del origen
    strip: object  # la franja completa, ya sin lo excluido
    parts: list[Part]
    widest: float = 0.0  # el mayor ancho por lado de algún tramo

    @property
    def length(self) -> float:
        return float(sum(line.length for line in self.lines))


def _square(bounds, step: float, chunk_size: float, margin: float, anchor: tuple[float, float] = (0.0, 0.0)) -> tuple[tuple[float, float], float, float]:
    """Cuadrado de trabajo: centro, radio y lado de baldosa, con las esquinas en la grilla global.

    ``anchor`` es un punto cualquiera de esa grilla (la esquina del relieve de un mapa ya generado).
    """
    unit = 16.0 * step  # la grilla del terreno y las de los cortes de calles y agua son divisores de esto
    x0 = anchor[0] + math.floor((bounds[0] - margin - anchor[0]) / unit) * unit
    y0 = anchor[1] + math.floor((bounds[1] - margin - anchor[1]) / unit) * unit
    need = max(bounds[2] + margin - x0, bounds[3] + margin - y0, 2 * unit)
    n = max(1, math.ceil(need / chunk_size - 1e-9))
    while True:
        side = math.ceil(need / (n * unit) - 1e-9) * n * unit
        again = max(1, math.ceil(side / chunk_size - 1e-9))
        if again <= n:
            break
        n = again
    return (x0 + side / 2, y0 + side / 2), side / 2, side / n


def plan(lines_geo: list[np.ndarray], origin: tuple[float, float] | None = None, width: float = 200.0, chunk: float = 400.0,
         step: float = 4.0, chunk_size: float = 512.0, skip: list[tuple[float, float]] | None = None,
         skip_polygons: list | None = None, margin: float = MARGIN, widths: list[tuple[float, float, float]] | None = None) -> Plan:  # fmt: skip
    """Reparte la franja de ``width`` metros a cada lado del trazado en tramos de ``chunk`` metros de eje.

    ``skip`` son rangos de distancia a lo largo del eje que no se generan (un túnel) y ``skip_polygons``,
    polígonos (anillos lat, lon) que tampoco. ``widths``: (desde, hasta, ancho) de los tramos con otro ancho
    por lado (por ejemplo, más ancho donde la línea va en viaducto y se ve más lejos); el cambio de ancho es
    gradual, con el borde redondeado de la franja.
    """
    if width < 10.0:
        raise ValueError("El ancho del corredor debe ser de al menos 10 metros por lado")
    if chunk < 50.0:
        raise ValueError("El largo de cada tramo debe ser de al menos 50 metros")
    if origin is None:
        origin = (float(lines_geo[0][0, 0]), float(lines_geo[0][0, 1]))
    proj = Projection(*origin)
    lines = []
    for geo in lines_geo:
        x, y = proj.to_local(geo[:, 0], geo[:, 1])
        xy = np.column_stack([x, y])
        xy = xy[np.concatenate([[True], np.abs(np.diff(xy, axis=0)).sum(axis=1) > 1e-6])]
        if len(xy) >= 2 and LineString(xy).length > 1.0:
            lines.append(LineString(xy))
    if not lines:
        raise ValueError("El trazado es demasiado corto")
    pieces = [line.buffer(width, quad_segs=6) for line in lines]
    widest = width
    if widths:
        narrow = []
        base = 0.0
        for line in lines:
            for a, b, w in widths:
                a0, b0 = max(0.0, a - base), min(line.length, b - base)
                if b0 - a0 < 1.0:
                    continue
                band = substring(line, a0, b0).buffer(w, quad_segs=6)
                if w >= width:
                    pieces.append(band)
                    widest = max(widest, w)
                else:  # más angosto: se recorta la franja normal en ese tramo
                    narrow.append((substring(line, a0, b0).buffer(width + 1.0, cap_style="flat"), band))
            base += line.length
        strip = unary_union(pieces)
        for cut, keep in narrow:
            strip = strip.difference(cut.difference(keep))
    else:
        strip = unary_union(pieces)

    # Tramos y puntos de muestra: cada punto del plano es del tramo cuyo eje le queda más cerca.
    spans: list[tuple[int, float, float]] = []  # línea, inicio y fin (acumulados)
    points: list[tuple[float, float]] = []
    owner: list[int] = []
    along: list[float] = []
    base = 0.0
    for number, line in enumerate(lines):
        count = max(1, math.ceil(line.length / chunk - 1e-9))
        if count > 1 and line.length - (count - 1) * chunk < 0.25 * chunk:
            count -= 1  # un resto corto se suma al último tramo
        for k in range(count):
            s0, s1 = k * chunk, line.length if k == count - 1 else (k + 1) * chunk
            # La primera y la última muestra quedan a la misma distancia del corte en todos los tramos:
            # así el límite entre dos tramos cae justo donde cambia el tramo, perpendicular al eje.
            m = max(2, math.ceil((s1 - s0) / SAMPLE))
            inset = min(SAMPLE / 2, (s1 - s0) / 4)
            for s in np.linspace(s0 + inset, s1 - inset, m):
                p = line.interpolate(float(s))
                points.append((p.x, p.y))
                owner.append(len(spans))
                along.append(base + s)
            spans.append((number, base + s0, base + s1))
        base += line.length
    pts = np.asarray(points)
    _, first = np.unique(np.round(pts, 3), axis=0, return_index=True)  # un eje que pasa dos veces por el mismo punto
    keep = np.sort(first)
    pts, owner_arr, along_arr = pts[keep], np.asarray(owner)[keep], np.asarray(along)[keep]
    reach = shapely.box(*strip.bounds).buffer(widest + 1000.0)
    if len(pts) >= 2:
        cells = [g for g in shapely.voronoi_polygons(MultiPoint(pts), extend_to=reach).geoms]
        tree = shapely.STRtree(cells)
        point_of, cell_of = tree.query(shapely.points(pts), predicate="intersects")  # (índice del punto, índice de la celda)
        cell_owner = {int(c): int(p) for c, p in zip(cell_of[::-1], point_of[::-1])}
    else:
        cells, cell_owner = [reach], {0: 0}
    skipped = np.zeros(len(pts), dtype=bool)
    for a, b in skip or []:
        skipped |= (along_arr >= a) & (along_arr <= b)
    allowed = strip
    gone = [cells[c].intersection(reach) for c, p in cell_owner.items() if skipped[p]]
    for rings in skip_polygons or []:
        x, y = proj.to_local(rings[0][:, 0], rings[0][:, 1])
        gone.append(Polygon(np.column_stack([x, y])).buffer(0))
    if gone:
        allowed = strip.difference(unary_union(gone))
    grouped: dict[int, list] = {}
    for c, p in cell_owner.items():
        grouped.setdefault(int(owner_arr[p]), []).append(cells[c].intersection(reach))
    parts: list[Part] = []
    for number, (line_index, s0, s1) in enumerate(spans):
        if number not in grouped:
            continue
        cell = unary_union(grouped[number])
        clip = cell.intersection(allowed).buffer(0)
        if clip.is_empty or clip.area < 1.0:
            continue  # todo el tramo quedó excluido
        part = Part(len(parts), line_index, round(s0, 2), round(s1, 2), clip, cell)
        part.centre, part.radius, part.chunk_size = _square(clip.bounds, step, chunk_size, margin)
        parts.append(part)
    if not parts:
        raise ValueError("No queda nada que generar: todo el trazado está excluido")
    return Plan(origin, width, chunk, lines, allowed, parts, widest)


# ------------------------------------------------------------------ corte de mallas


def _reanchor_uv(pos: np.ndarray, uv: np.ndarray, offset: tuple[float, float]) -> np.ndarray:
    """Las texturas que se repiten por metro (uv = posición / tamaño) siguen el patrón del origen común.

    Así el dibujo de una vereda o del pasto no salta al pasar de un tramo al siguiente.
    """
    if len(pos) < 3:
        return uv
    spread = np.ptp(pos[:, 0])
    if spread < 1e-3 or np.ptp(uv[:, 0]) < 1e-9:
        return uv
    scale = np.ptp(uv[:, 0]) / spread
    if scale <= 0 or np.abs(uv[:, :2] - pos[:, :2] * scale).max() > 2e-3:
        return uv
    shift = np.array([math.fmod(offset[0] * scale, 1.0), math.fmod(offset[1] * scale, 1.0)], dtype=np.float32)
    # UV2 carries shoreline attenuation and must not move with the material.
    anchored = uv.copy()
    anchored[:, :2] += shift
    return anchored


def _weights(points: np.ndarray, corners: np.ndarray, det: float) -> np.ndarray:
    """Coordenadas baricéntricas de cada punto dentro del triángulo ``corners`` (3 x 2)."""
    pa, pb, pc = corners
    wb = ((points[:, 0] - pa[0]) * (pc[1] - pa[1]) - (points[:, 1] - pa[1]) * (pc[0] - pa[0])) / det
    wc = ((pb[0] - pa[0]) * (points[:, 1] - pa[1]) - (pb[1] - pa[1]) * (points[:, 0] - pa[0])) / det
    return np.column_stack([1.0 - wb - wc, wb, wc])


def clip_mesh(mesh: MeshBuilder, area, prepared: bool = False) -> MeshBuilder:
    """La parte de la malla que cae dentro de ``area`` (en planta), con los triángulos del borde cortados.

    Los triángulos verticales (una solera, el costado de un puente, un muro) no tienen área en planta:
    se cortan en su propio plano, por donde su traza cruza el borde.
    """
    from .layers import polygons_of, triangulate

    out = MeshBuilder()
    if mesh.empty:
        return out
    if not prepared:
        shapely.prepare(area)
    pos, nrm, uv, col, idx = mesh.arrays()
    extra = mesh.attributes()
    tris = idx.reshape(-1, 3)
    p = pos[tris].astype(np.float64)  # (n, 3, 3)
    a, b, c = p[:, 0, :2], p[:, 1, :2], p[:, 2, :2]
    cross = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    flat = np.abs(cross) > 1e-7
    x0, y0, x1, y1 = area.bounds
    lo, hi = p[:, :, :2].min(axis=1), p[:, :, :2].max(axis=1)
    reach = (hi[:, 0] >= x0) & (lo[:, 0] <= x1) & (hi[:, 1] >= y0) & (lo[:, 1] <= y1)
    keep = np.zeros(len(tris), dtype=bool)
    jobs: list[tuple[int, np.ndarray, float, object]] = []  # triángulo, sus esquinas en el plano de corte, su área con signo y lo que queda

    which = np.flatnonzero(flat & reach)
    if len(which):
        polys = shapely.polygons(np.concatenate([p[which, :, :2], p[which, :1, :2]], axis=1))
        inside = shapely.covered_by(polys, area)
        keep[which[inside]] = True
        rest, polys = which[~inside], polys[~inside]
        touching = shapely.intersects(polys, area)
        for t, shape in zip(rest[touching], shapely.intersection(polys[touching], area)):
            jobs.append((int(t), p[t, :, :2], float(cross[t]), shape))

    which = np.flatnonzero(~flat & reach)
    if len(which):
        # La traza en planta de un triángulo vertical es un segmento: de su punto más lejano al opuesto.
        q = p[which]
        spans = [np.linalg.norm(q[:, i, :2] - q[:, j, :2], axis=1) for i, j in ((0, 1), (0, 2), (1, 2))]
        far = np.argmax(np.stack(spans, axis=1), axis=1)
        start = np.where(far[:, None] == 2, q[:, 1, :2], q[:, 0, :2])
        end = np.where(far[:, None] == 0, q[:, 1, :2], q[:, 2, :2])
        length = np.linalg.norm(end - start, axis=1)
        dot = length < 1e-6  # un poste: va entero según dónde está parado
        keep[which[dot]] = shapely.contains_xy(area, start[dot, 0], start[dot, 1])
        which, q, start, end, length = which[~dot], q[~dot], start[~dot], end[~dot], length[~dot]
        traces = shapely.linestrings(np.stack([start, end], axis=1))
        inside = shapely.covered_by(traces, area)
        keep[which[inside]] = True
        touching = ~inside & shapely.intersects(traces, area)
        for k in np.flatnonzero(touching):
            axis = (end[k] - start[k]) / length[k]
            along = (q[k, :, :2] - start[k]) @ axis
            corners = np.column_stack([along, q[k, :, 2]])
            det = float((corners[1, 0] - corners[0, 0]) * (corners[2, 1] - corners[0, 1]) - (corners[1, 1] - corners[0, 1]) * (corners[2, 0] - corners[0, 0]))
            if abs(det) < 1e-9:
                continue
            low, high = corners[:, 1].min() - 1.0, corners[:, 1].max() + 1.0
            bands = []
            cutting = traces[k].intersection(area)
            for part in getattr(cutting, "geoms", [cutting]):
                if part.geom_type == "LineString" and part.length > 1e-6:
                    t = (np.asarray(part.coords) - start[k]) @ axis
                    bands.append(shapely.box(t.min(), low, t.max(), high))
            if bands:
                jobs.append((int(which[k]), corners, det, Polygon(corners).buffer(0).intersection(unary_union(bands))))

    if keep.any():
        used, local = np.unique(tris[keep], return_inverse=True)
        out.add(pos[used], nrm[used], local.reshape(-1), uv[used], col[used],
                {key: values[used] for key, values in extra.items()})
    for t, corners, det, shape in jobs:
        if shape.is_empty:
            continue
        ids = tris[t]
        for poly in polygons_of(shape):
            if poly.area < 1e-6:
                continue
            verts, tri_idx = triangulate(poly)
            if not len(tri_idx):
                continue
            w = _weights(verts, corners, det)
            new_nrm = w @ nrm[ids].astype(np.float64)
            new_nrm /= np.maximum(np.linalg.norm(new_nrm, axis=1, keepdims=True), 1e-9)
            tri_idx = np.asarray(tri_idx).reshape(-1, 3).copy()
            v0, v1, v2 = verts[tri_idx[:, 0]], verts[tri_idx[:, 1]], verts[tri_idx[:, 2]]
            sign = (v1[:, 0] - v0[:, 0]) * (v2[:, 1] - v0[:, 1]) - (v1[:, 1] - v0[:, 1]) * (v2[:, 0] - v0[:, 0])
            flip = (sign * det) < 0
            tri_idx[flip] = tri_idx[flip][:, ::-1]
            attributes = {key: w @ values[ids] for key, values in extra.items()}
            if "TANGENT" in attributes:
                tangent = attributes["TANGENT"]
                direction = tangent[:, :3]
                direction -= new_nrm * np.sum(direction * new_nrm, axis=1, keepdims=True)
                direction /= np.maximum(np.linalg.norm(direction, axis=1, keepdims=True), 1e-9)
                # Handedness is a sign, not an interpolated scale.
                tangent[:, 3] = np.where(tangent[:, 3] < 0, -1., 1.)
            out.add(w @ pos[ids].astype(np.float64), new_nrm, tri_idx.reshape(-1),
                    w @ uv[ids].astype(np.float64), w @ col[ids].astype(np.float64), attributes)
    return out


# ------------------------------------------------------------------ un tramo dentro del generador


@dataclass
class Piece:
    """Lo que ``scene.generate`` necesita saber para generar un tramo. Los polígonos van en metros del tramo."""

    name: str
    origin: tuple[float, float]
    offset: tuple[float, float]  # centro del cuadrado del tramo respecto del origen común
    datum: float  # altura sobre el mar del origen común: el cero de todos los tramos
    clip: object
    cell: object
    strip: object
    margin: float = MARGIN
    lod: bool = True
    # Al agrandar un mapa: la zona nueva completa. Los edificios se cortan en su borde (como en el borde de
    # cualquier mapa) en vez de ir enteros, porque lo que queda fuera ya está, o estará, en la zona vecina.
    limit: object = None
    fade: float = 24.0  # metros en que el relieve se suelta del de los vecinos
    writer: object = None  # quién escribe el tramo: por omisión, un .glb suelto con texturas compartidas
    neighbours: list = field(default_factory=list)  # (x0, y0, paso, alturas, franja) de tramos ya generados, en metros globales
    heights: object = None  # el relieve con que quedó, para coserle los que vienen
    row: dict = field(default_factory=dict)  # lo que va al índice
    local_tree_climate: bool = False  # el clima arquitectónico se fija para toda la línea

    def __post_init__(self):
        shapely.prepare(self.clip)
        shapely.prepare(self.cell)
        shapely.prepare(self.strip)
        self.context = self.clip.buffer(self.margin)
        shapely.prepare(self.context)

    def projection(self) -> Shifted:
        return Shifted(self.origin[0], self.origin[1], self.offset[0], self.offset[1])

    def near(self, geom) -> bool:
        """¿Hace falta para calcular el tramo? Lo que queda lejos de su franja no se procesa."""
        return bool(shapely.intersects(self.context, geom))

    def owns_building(self, geom) -> bool:
        """Un edificio va entero en un solo tramo: toca la franja y su centro queda más cerca de este eje."""
        if self.limit is not None:
            geom = geom.intersection(self.limit)
            if geom.is_empty or geom.area <= 0:
                return False
        elif geom.is_empty or not shapely.intersects(self.strip, geom):
            return False
        centre = geom.centroid
        return bool(shapely.contains_xy(self.cell, centre.x, centre.y))

    def building_parts(self, geom, area) -> list[tuple[object, bool]]:
        """Qué se construye de un edificio: [(planta, solo de contexto)]. Lo de contexto no se dibuja aquí."""
        owned = self.owns_building(geom)
        if self.limit is None:
            return [(geom, False)] if owned else [(geom.intersection(area), True)]
        return [(geom.intersection(self.limit), not owned), (geom.intersection(area).difference(self.limit), True)]

    def write(self, out: str, nodes: list[Node], materials: list, extras: dict, **how) -> dict:
        from .tiles import write_part

        return self.writer(self, out, nodes, materials, extras, **how) if self.writer else write_part(out, nodes, materials, extras, **how)

    def inside(self, x, y) -> np.ndarray:
        return shapely.contains_xy(self.clip, np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64))

    def rows_inside(self, rows: list) -> list:
        if not rows:
            return rows
        mask = self.inside([row[0] for row in rows], [row[1] for row in rows])
        return [row for row, ok in zip(rows, mask) if ok]

    def stitch(self, hf) -> None:
        """Lleva el relieve al de los tramos vecinos ya generados cerca de su franja, y se va soltando de a poco."""
        gx = hf.x0 + self.offset[0] + np.arange(hf.nx) * hf.dx
        gy = hf.y0 + self.offset[1] + np.arange(hf.ny) * hf.dy
        hold, fade = 2.0 * max(hf.dx, hf.dy), float(self.fade)
        original = hf.heights.copy()
        known = np.zeros(hf.heights.shape, dtype=bool)  # celdas donde algún vecino tiene relieve
        held = np.zeros(hf.heights.shape, dtype=bool)  # celdas que quedaron iguales a las de un vecino
        strips = []
        for x0, y0, step, heights, strip in self.neighbours:
            if abs(step - hf.dx) > 1e-6 or abs(step - hf.dy) > 1e-6:
                continue
            i = np.rint((gx - x0) / step).astype(np.int64)
            j = np.rint((gy - y0) / step).astype(np.int64)
            ok_i = (i >= 0) & (i < heights.shape[1]) & (np.abs((gx - x0) / step - i) < 1e-3)
            ok_j = (j >= 0) & (j < heights.shape[0]) & (np.abs((gy - y0) / step - j) < 1e-3)
            if not ok_i.any() or not ok_j.any():
                continue
            ii, jj = np.flatnonzero(ok_i), np.flatnonzero(ok_j)
            mx, my = np.meshgrid(gx[ii], gy[jj])
            distance = shapely.distance(strip, shapely.points(mx.ravel(), my.ravel())).reshape(mx.shape)
            weight = np.clip(1.0 - (distance - hold) / fade, 0.0, 1.0)
            theirs = heights[np.ix_(j[jj], i[ii])]
            view = hf.heights[np.ix_(jj, ii)]
            hf.heights[np.ix_(jj, ii)] = weight * theirs + (1.0 - weight) * view
            known[np.ix_(jj, ii)] = True
            held[np.ix_(jj, ii)] |= weight >= 1.0
            strips.append(strip)
        if strips and held.any() and not known.all():
            # Más allá de donde el vecino tiene datos (un mapa termina justo en su borde) no hay con qué mezclar celda a
            # celda: ahí se arrastra la diferencia medida en la celda igualada más cercana y se la deja ir con la distancia.
            # Sin esto, dos descargas del relieve que no coinciden dejarían un escalón pegado a la unión.
            mx, my = np.meshgrid(gx, gy)
            away = shapely.distance(unary_union(strips), shapely.points(mx.ravel(), my.ravel())).reshape(mx.shape)
            weight = np.clip(1.0 - (away - hold) / fade, 0.0, 1.0)
            target = np.argwhere(~known & (weight > 0.0))
            source = np.argwhere(held)
            if len(target):
                shift = (hf.heights - original)[held]
                carried = np.zeros(hf.heights.shape)
                carried[held] = shift
                for start in range(0, len(target), 2048):
                    block = target[start : start + 2048]
                    gap = ((block[:, None, :] - source[None, :, :]) ** 2).sum(axis=2)
                    carried[block[:, 0], block[:, 1]] = shift[np.argmin(gap, axis=1)]
                free = np.zeros(hf.heights.shape, dtype=bool)
                free[target[:, 0], target[:, 1]] = True
                for _ in range(3):  # la diferencia arrastrada cambia de a saltos entre celdas de origen: se suaviza
                    padded = np.pad(carried, 1, mode="edge")
                    blurred = sum(padded[a : a + carried.shape[0], b : b + carried.shape[1]] for a in range(3) for b in range(3)) / 9.0
                    near = np.pad(free | held, 1, mode="edge")
                    count = sum(near[a : a + carried.shape[0], b : b + carried.shape[1]] for a in range(3) for b in range(3))
                    carried = np.where(free & (count == 9), blurred, carried)
                hf.heights[free] += (weight * carried)[free]
        self.heights = (hf.x0 + self.offset[0], hf.y0 + self.offset[1], float(hf.dx), hf.heights.copy())

    def cut(self, nodes: list[Node]) -> list[Node]:
        """Deja de cada capa solo lo que es de este tramo."""
        out: list[Node] = []
        for node in nodes:
            if node.name.startswith(WHOLE):
                out.append(node)
            elif node.lights:
                lights = [light for light in node.lights if self.inside(light["x"], light["y"])]
                if lights:
                    out.append(Node(node.name, lights=lights, extras=node.extras))
            elif node.placement is not None:
                if self.inside(node.placement[0], node.placement[1]):
                    out.append(node)
            elif node.instances is not None:
                inst = np.asarray(node.instances, dtype=np.float64)
                inst = inst[self.inside(inst[:, 0], inst[:, 1])] if len(inst) else inst
                if len(inst):
                    out.append(Node(node.name, node.primitives, inst, extras=node.extras))
            else:
                prims = []
                for mesh, material in node.primitives:
                    part = clip_mesh(mesh, self.clip, prepared=True)
                    if not part.empty:
                        part._uv = [_reanchor_uv(pos, uv, self.offset) for pos, uv in zip(part._pos, part._uv)]
                        prims.append((part, material))
                children = self.cut(node.children)
                if prims or children:
                    out.append(Node(node.name, prims, children=children, extras=node.extras))
        return out

    def clip_lines(self, rows: list[dict]) -> list[dict]:
        """Las calles del .json, cortadas en el límite del tramo (posiciones en ejes de Godot: x, altura, -y)."""
        out = []
        for row in rows:
            pts = np.asarray(row.get("points", []), dtype=np.float64)
            if len(pts) < 2:
                continue
            inside = self.inside(pts[:, 0], -pts[:, 2])
            if inside.all():
                out.append(row)
                continue
            run: list = []
            for point, ok in zip(pts, inside):
                if ok:
                    run.append([float(v) for v in point])
                else:
                    if len(run) >= 2:
                        out.append({**row, "points": run})
                    run = []
            if len(run) >= 2:
                out.append({**row, "points": run})
        return out


# ------------------------------------------------------------------ la corrida completa

Progress = Callable[[float, str], None]


def _signature(opts, plan_: Plan, extra: dict) -> str:
    hidden = ("cache_dir", "output", "mapillary_token", "piece", "lat", "lon", "radius", "chunk_size", "offline")
    data = {f.name: getattr(opts, f.name) for f in fields(opts) if f.name not in hidden}
    if opts.tree_inventory and opts.trees:
        digest = hashlib.sha256()
        with open(opts.tree_inventory, "rb") as inventory:
            for chunk in iter(lambda: inventory.read(1024 * 1024), b""):
                digest.update(chunk)
        data["tree_inventory"] = digest.hexdigest()
    data.update(extra)
    data["plan"] = PLAN_VERSION
    data["lines"] = [np.round(np.asarray(line.coords), 2).tolist() for line in plan_.lines]
    return hashlib.sha1(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def _godot_box(bounds, low: float, high: float) -> tuple[list[float], list[float]]:
    x0, y0, x1, y1 = bounds
    return [round(x0, 2), round(low, 2), round(-y1, 2)], [round(x1, 2), round(high, 2), round(-y0, 2)]


def _aerial(folder: Path, rows: list[dict]) -> dict | None:
    """La perspectiva aérea que calculó el primer tramo que la tenga (en su ``.json``), o None."""
    for row in rows:
        try:
            meta = json.loads((folder / row["metadata"]).read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        found = (meta.get("atmosphere") or {}).get("aerial")
        if found:
            return found
    return None


def _backdrop(opts, layout: Plan, proj, datum: float, folder: Path, state: Path, reach_km: float, city_km: float,
              notes: list, say, aerial: dict | None = None) -> dict | None:  # fmt: skip
    """La lejanía (``lejania.glb``): relieve real y edificios altos fuera de la franja. Se rehace solo si cambió.
    ``aerial``: la perspectiva aérea de los tramos (``mapgen.aerial``), con que la lejanía se aclara y se azula."""
    from . import backdrop
    from .fetch import Fetcher

    out = folder / backdrop.FILE
    key = json.dumps({"v": 3, "reach": reach_km, "city": city_km, "origin": layout.origin, "datum": round(datum, 2),
                      "strip": hashlib.sha1(layout.strip.wkb).hexdigest(), "aerial": aerial})  # fmt: skip
    saved = state / "lejania.json"
    if out.is_file() and saved.is_file():
        old = json.loads(saved.read_text(encoding="utf-8"))
        if old.get("key") == key:
            return old["row"]
    say(0.99, "Lejanía: relieve y edificios altos alrededor de la franja")
    fetcher = Fetcher(opts.cache_dir or None, offline=opts.offline)
    imagery = None
    if getattr(opts, "imagery_url", None):
        from .imagery import Imagery

        imagery = Imagery(fetcher, proj, opts.imagery_url, opts.imagery_max_zoom, opts.imagery_attribution)
    nodes, info = backdrop.build(fetcher, proj, layout.strip, datum, reach_km * 1000.0, city_km * 1000.0, imagery=imagery, aerial=aerial)
    notes += [f"lejanía: {n}" for n in info.pop("notes", []) if n not in notes]
    if not nodes:
        return None
    backdrop.write(str(out), nodes, info)
    row = {"file": backdrop.FILE, "offset": [0.0, 0.0, 0.0], "bytes": out.stat().st_size, **info}
    saved.write_text(json.dumps({"key": key, "row": row}), encoding="utf-8")
    return row


def generate_corridor(opts, lines_geo: list[np.ndarray], width: float = 200.0, chunk: float = 400.0,
                      origin: tuple[float, float] | None = None, skip: list[tuple[float, float]] | None = None,
                      skip_polygons: list | None = None, restart: bool = False, progress: Progress | None = None,
                      backdrop_km: float = 0.0, far_buildings_km: float = 0.0, widths: list[tuple[float, float, float]] | None = None,
                      viaduct_width: float = 0.0) -> dict:  # fmt: skip
    """Genera el corredor en la carpeta ``opts.output`` (sin la extensión): un ``.glb`` y un ``.json`` por tramo,
    texturas compartidas y el índice ``corredor.json``. Devuelve el índice.

    Si la carpeta ya tiene tramos de una corrida igual que se interrumpió, se conservan y se sigue desde
    ahí; ``restart`` los rehace todos.
    """
    from . import scene
    from .fetch import Fetcher
    from .terrain import fetch_heightfield
    from .tiles import TEXTURES

    say = progress or (lambda fraction, message: None)
    started = time.time()
    layout = plan(lines_geo, origin, width, chunk, opts.terrain_step, opts.chunk_size, skip, skip_polygons)
    proj = Projection(*layout.origin)
    widths = list(widths or [])
    up_high: list[tuple[float, float]] = []
    if viaduct_width > 0:
        # Desde un viaducto se ve más lejos: ahí la franja se ensancha (los tramos que dio el usuario mandan).
        up_high = elevated_ranges(layout.lines, fetch_elevated(Fetcher(opts.cache_dir or None, offline=opts.offline), lines_geo, proj))
        widths = [(a, b, viaduct_width) for a, b in up_high] + widths
    if widths:
        layout = plan(lines_geo, layout.origin, width, chunk, opts.terrain_step, opts.chunk_size, skip, skip_polygons, widths=widths)
    folder = Path(opts.output).with_suffix("")
    state = folder / STATE
    state.mkdir(parents=True, exist_ok=True)
    if restart:
        for old in [*state.glob("parte_*.npz"), *folder.glob("parte_*")]:
            old.unlink()  # nada de una corrida anterior: si esta se interrumpe, al continuarla no deben reaparecer
    signature = _signature(opts, layout, {"width": width, "chunk": chunk, "origin": layout.origin, "skip": skip or [], **({"widths": widths} if widths else {}),
                                          "skip_polygons": [[np.round(r, 6).tolist() for r in rings] for rings in skip_polygons or []]})  # fmt: skip
    notes: list[str] = []

    # El cero de las alturas: el terreno en el origen común.
    datum = 0.0
    if not opts.flat:
        try:
            step = opts.terrain_step
            probe = fetch_heightfield(Fetcher(opts.cache_dir or None, offline=opts.offline), proj, -step, -step, 3, 3, step, step, 0.0, None, None)
            datum = float(probe.sample(0.0, 0.0))
        except Exception as exc:
            notes.append(f"No se pudo leer la altura del origen ({exc}): las alturas quedan medidas desde el nivel del mar")

    shared = dict(opts.rules or {})
    climate = opts.climate
    rows: list[dict] = []
    done: list[tuple[Part, tuple]] = []  # tramos listos, con su relieve
    total = len(layout.parts)

    def write_index() -> dict:
        index = {
            "format": "mapgen-corridor",
            "version": 1,
            "origin": {"lat": layout.origin[0], "lon": layout.origin[1], "elevation_m": round(datum, 2)},
            "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro",
            "coordinates": "Cada .glb está en metros alrededor del centro de su propio cuadrado de trabajo. Para armar la línea, "
                           "pon cada parte en la posición «offset» (ejes de Godot) respecto del origen común: así todas calzan. "
                           "«min» y «max» son la caja de la parte ya en coordenadas del origen común; «origin» es la latitud y longitud de su centro.",  # fmt: skip
            "width_m": width,
            "widths": [{"from_m": round(a, 1), "to_m": round(b, 1), "width_m": w} for a, b, w in widths],
            "elevated_m": [[round(a, 1), round(b, 1)] for a, b in up_high],
            "chunk_along_m": chunk,
            "length_m": round(layout.length, 2),
            "lines": [{"length_m": round(line.length, 2)} for line in layout.lines],
            "skipped_m": [list(r) for r in skip or []],
            "textures": TEXTURES,
            "pieces_planned": total,
            "pieces": rows,
            "notes": notes,
            "seconds": round(sum(row["seconds"] for row in rows), 1),  # lo que tomó generar los tramos, aunque haya sido en varias corridas
        }
        index["bytes"] = sum(p.stat().st_size for p in folder.glob("parte_*")) + sum(p.stat().st_size for p in (folder / TEXTURES).glob("*") if p.is_file())
        (folder / INDEX).write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
        return index

    for number, part in enumerate(layout.parts):
        saved = state / f"{part.name}.npz"
        if not restart and saved.is_file() and (folder / f"{part.name}.glb").is_file():
            with np.load(saved, allow_pickle=False) as data:
                if str(data["signature"]) == signature:
                    rows.append(json.loads(str(data["row"])))
                    done.append((part, (float(data["x0"]), float(data["y0"]), float(data["step"]), data["heights"])))
                    for key, value in json.loads(str(data["shared"])).items():
                        if key == "climate":
                            climate = value
                        else:
                            shared.setdefault(key, value)
                    say((number + 1) / total, f"Tramo {number + 1}/{total}: ya estaba listo")
                    continue
        cx, cy = part.centre
        lat, lon = proj.to_geo(cx, cy)
        reach = shapely.box(cx - part.radius, cy - part.radius, cx + part.radius, cy + part.radius)
        move = lambda geom: shapely.affinity.translate(geom, -cx, -cy)  # noqa: E731
        piece = Piece(
            name=part.name, origin=layout.origin, offset=(cx, cy), datum=datum,
            clip=move(part.clip), cell=move(part.cell), strip=move(layout.strip.intersection(reach.buffer(2 * max(width, layout.widest)))),
            lod=opts.tiles_lod, local_tree_climate=opts.climate == "auto",
            neighbours=[(*heights, other.clip) for other, heights in done if other.clip.distance(part.clip) < 2 * MARGIN],
        )  # fmt: skip
        sub = replace(opts, lat=float(lat), lon=float(lon), radius=part.radius, chunk_size=part.chunk_size, tiles=0.0,
                      output=str(folder / f"{part.name}.glb"), piece=piece, rules=dict(shared), climate=climate)  # fmt: skip
        summary = scene.generate(sub, lambda f, m, k=number: say((k + f) / total, f"Tramo {k + 1}/{total}: {m}"))
        # Lo que se decide una vez para toda la línea: país, lado de conducción y clima.
        if "country" not in shared:
            shared.update(country=summary["country"] or "auto", driving_side=summary["driving_side"])
            climate = summary["vegetation"].get("climate", climate) if climate == "auto" else climate
        low, high = piece.row.pop("low"), piece.row.pop("high")
        gmin, gmax = _godot_box(part.clip.bounds, low, high)
        row = {
            "id": part.name,
            "file": f"{part.name}.glb",
            "lod": piece.row.get("lod"),
            "metadata": f"{part.name}.json",
            "graph": f"{part.name}_grafo.json" if opts.graph else None,
            "line": part.line,
            "from_m": part.start,
            "to_m": part.end,
            "origin": {"lat": round(float(lat), 8), "lon": round(float(lon), 8)},
            "offset": [round(cx, 3), 0.0, round(-cy, 3)],
            "min": gmin,
            "max": gmax,
            "triangles": piece.row["triangles"],
            "bytes": piece.row["bytes"],
            "lod_triangles": piece.row.get("lod_triangles"),
            "lod_bytes": piece.row.get("lod_bytes"),
            "seconds": summary["stats"]["seconds"],
            "stats": {k: summary["stats"].get(k, 0) for k in ("buildings", "roads", "trees", "furniture", "barriers")},
        }
        notes += [f"{part.name}: {note}" for note in summary["notes"] if note not in notes]
        rows.append(row)
        done.append((part, piece.heights))
        x0, y0, step, heights = piece.heights
        np.savez_compressed(saved, signature=signature, row=json.dumps(row), x0=x0, y0=y0, step=step, heights=heights,
                            shared=json.dumps({**{k: shared[k] for k in ("country", "driving_side") if k in shared}, "climate": climate}))  # fmt: skip
        write_index()
    backdrop_row = None
    if backdrop_km > 0 or far_buildings_km > 0:
        backdrop_row = _backdrop(opts, layout, proj, datum, folder, state, backdrop_km, far_buildings_km, notes, say, _aerial(folder, rows))
    index = write_index()
    if backdrop_row:
        index["backdrop"] = backdrop_row
        (folder / INDEX).write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    say(1.0, "Listo")
    return {**index, "folder": str(folder), "index": str(folder / INDEX)}
