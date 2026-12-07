"""Lejanía: lo que se ve desde el corredor más allá de su franja.

* **Relieve lejano.** Una malla gruesa del terreno real hasta decenas de kilómetros (los cerros y la cordillera
  que cierran el horizonte), con el hueco de la franja ya dibujada, la caída por la curvatura de la Tierra y
  el color por altura: valle, ladera, roca y nieve sobre la línea de nieve de esa latitud.
* **Edificios altos lejanos.** Los de 40 m o más (``height`` o ``building:levels``) en unos kilómetros alrededor
  de la franja, como prismas sin detalle: bastan para reconocer el perfil de la ciudad.

Todo va en un solo ``lejania.glb`` en las coordenadas del origen común del corredor.
"""

from __future__ import annotations

import json
import math

import numpy as np
import shapely
from shapely.geometry import Polygon

from .fetch import FetchError, Fetcher
from .gltf import Material, MeshBuilder, Node, write_glb

FILE = "lejania.glb"
EARTH_R = 6_371_000.0
MIN_TALL = 40.0  # metros: desde aquí un edificio se ve por sobre los demás a varios kilómetros
LEVEL = 3.2

VALLEY = np.array([0.36, 0.38, 0.27])
SLOPE = np.array([0.42, 0.36, 0.28])
ROCK = np.array([0.45, 0.42, 0.40])
SNOW = np.array([0.92, 0.93, 0.96])


def snow_line(lat: float) -> float:
    """Altura aproximada de la nieve que dura buena parte del año: alta en el trópico, baja hacia los polos."""
    return float(max(300.0, 4800.0 - 70.0 * abs(lat)))


def curvature_drop(dist: np.ndarray) -> np.ndarray:
    """Cuánto baja el horizonte a ``dist`` metros por la curvatura (con la refracción de siempre, k = 0,13)."""
    return np.asarray(dist, dtype=np.float64) ** 2 / (2.0 * EARTH_R) * (1.0 - 0.13)


def terrain_colours(z: np.ndarray, base: float, lat: float, slope: np.ndarray) -> np.ndarray:
    """Color por altura sobre el valle y pendiente; nieve sobre la línea de nieve."""
    rel = np.clip((z - base) / 900.0, 0.0, 1.0)[:, None]
    tone = VALLEY * (1 - rel) + SLOPE * rel
    steep = np.clip((slope - 0.35) / 0.5, 0.0, 1.0)[:, None]
    tone = tone * (1 - steep) + ROCK * steep
    snowy = np.clip((z - snow_line(lat)) / 250.0, 0.0, 1.0)[:, None] * (1 - 0.6 * steep)
    return (tone * (1 - snowy) + SNOW * snowy).astype(np.float32)


def far_terrain(heights: np.ndarray, x0: float, y0: float, step: float, datum: float, lat: float, hole=None,
                centre=(0.0, 0.0)) -> MeshBuilder:  # fmt: skip
    """Malla del relieve lejano a partir de una grilla ``heights[j, i]`` en ``(x0 + i*step, y0 + j*step)``.

    Los triángulos cuyo centro cae en ``hole`` (la franja con su margen) no van: ahí está el terreno fino."""
    m = MeshBuilder()
    ny, nx = heights.shape
    if nx < 2 or ny < 2:
        return m
    gx, gy = np.meshgrid(x0 + np.arange(nx) * step, y0 + np.arange(ny) * step)
    dist = np.hypot(gx - centre[0], gy - centre[1])
    z = heights - datum - curvature_drop(dist)
    gzy, gzx = np.gradient(heights, step)
    slope = np.hypot(gzx, gzy).ravel()
    pos = np.column_stack([gx.ravel(), gy.ravel(), z.ravel()])
    normal = np.column_stack([-gzx.ravel(), -gzy.ravel(), np.ones(nx * ny)])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    k = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, d = k[:-1, :-1].ravel(), k[:-1, 1:].ravel(), k[1:, 1:].ravel(), k[1:, :-1].ravel()
    tri = np.concatenate([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    if hole is not None and not hole.is_empty:
        mid = pos[tri, :2].mean(axis=1)
        tri = tri[~shapely.contains_xy(hole, mid[:, 0], mid[:, 1])]
    if not len(tri):
        return m
    base = float(np.nanpercentile(heights, 10))
    m.add(pos, normal, tri.ravel(), None, terrain_colours(heights.ravel(), base, lat, slope))
    return m


def tall_height(tags: dict) -> float | None:
    """Alto de un edificio según OSM, o None si no lo dice."""
    for key in ("height", "building:height"):
        raw = str(tags.get(key, "")).replace(",", ".").replace("m", "").strip()
        try:
            return float(raw.split()[0])
        except (ValueError, IndexError):
            pass
    try:
        return float(str(tags.get("building:levels", "")).replace(",", ".").split()[0]) * LEVEL + 2.0
    except (ValueError, IndexError):
        return None


def tall_query(south: float, west: float, north: float, east: float) -> str:
    box = f"{south:.5f},{west:.5f},{north:.5f},{east:.5f}"
    return ("[out:json][timeout:120];("
            f"way[\"building\"][\"height\"]({box});way[\"building\"][\"building:levels\"~\"^[1-9][0-9]\"]({box});"
            f"way[\"building:part\"][\"height\"]({box});"
            ");out tags geom;")  # fmt: skip


def far_buildings(elements: list[dict], to_local, ground, hole=None, min_height: float = MIN_TALL, within=None) -> tuple[MeshBuilder, int]:
    """Prismas de los edificios altos de ``elements`` (respuesta de Overpass con ``geom``) fuera de ``hole``.

    ``to_local(lat, lon)`` da (x, y); ``ground(x, y)`` la altura del suelo ahí ya medida desde el origen."""
    m = MeshBuilder()
    count = 0
    for el in elements:
        tags = el.get("tags") or {}
        h = tall_height(tags)
        geom = el.get("geometry") or []
        if h is None or h < min_height or len(geom) < 4:
            continue
        x, y = to_local(np.array([g["lat"] for g in geom]), np.array([g["lon"] for g in geom]))
        poly = Polygon(np.column_stack([x, y]))
        if not poly.is_valid or poly.area < 30.0:
            continue
        c = poly.centroid
        if hole is not None and hole.contains(c):
            continue  # ya está en la franja, con todo su detalle
        if within is not None and not within.contains(c):
            continue  # la consulta es un rectángulo: solo los que caen en el anillo pedido
        try:
            low = float(str(tags.get("min_height", "0")).split()[0])
        except ValueError:
            low = 0.0
        z0 = float(ground(c.x, c.y))
        ring = np.asarray(shapely.geometry.polygon.orient(poly.simplify(1.0), 1.0).exterior.coords)[:-1]
        if len(ring) < 3:
            continue
        glassy = h >= 90.0 or "glass" in str(tags.get("building:material", ""))
        tone = np.array([0.42, 0.5, 0.58] if glassy else [0.7, 0.68, 0.64], dtype=np.float32)
        top, bottom = z0 + h, z0 + low - 1.0
        for p, q in zip(ring, np.roll(ring, -1, axis=0)):
            d = q - p
            n = float(np.hypot(*d))
            if n < 0.3:
                continue
            normal = np.array([d[1] / n, -d[0] / n, 0.0])
            quad = [[*p, bottom], [*q, bottom], [*q, top], [*p, top]]
            m.add(quad, normal, [0, 1, 2, 0, 2, 3], None, tone)
        from .layers import triangulate

        verts, idx = triangulate(poly.simplify(1.0))
        if len(idx):
            m.add(np.column_stack([verts, np.full(len(verts), top)]), np.array([0.0, 0.0, 1.0]), idx, None, tone * 0.85)
        count += 1
    return m, count


def build(fetcher: Fetcher, proj, strip, datum: float, reach_m: float = 60_000.0, city_m: float = 3_000.0,
          step: float | None = None, hole_margin: float = 150.0) -> tuple[list[Node], dict]:  # fmt: skip
    """Nodos de la lejanía alrededor de ``strip`` (la franja del corredor, en coordenadas locales)."""
    from .terrain import fetch_heightfield

    info: dict = {"reach_m": reach_m, "city_m": city_m, "notes": []}
    nodes: list[Node] = []
    hole = strip.buffer(hole_margin)
    minx, miny, maxx, maxy = strip.bounds
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    half = max(maxx - minx, maxy - miny) / 2 + reach_m
    step = step or float(np.clip(half / 110.0, 120.0, 900.0))
    n = int(math.ceil(2 * half / step)) + 1
    field = None
    if reach_m > 0:
        try:
            field = fetch_heightfield(fetcher, proj, cx - half, cy - half, n, n, step, step, 0.0, None, None)
        except (FetchError, ValueError) as exc:
            info["notes"].append(f"Sin relieve lejano: {exc}")
    if field is not None:
        terrain = far_terrain(field.heights, cx - half, cy - half, step, datum, proj.lat0, hole, (cx, cy))
        if not terrain.empty:
            nodes.append(Node("FarTerrain", [(terrain, 0)]))
            info["terrain_triangles"] = terrain.triangle_count
        info["terrain_step_m"] = round(step, 1)

    def ground(x: float, y: float) -> float:
        if field is None:
            return 0.0
        return float(field.sample(x, y)) - datum - float(curvature_drop(np.hypot(x - cx, y - cy)))

    if city_m > 0:
        area = strip.buffer(city_m).bounds
        lat_s, lon_w = proj.to_geo(area[0], area[1])
        lat_n, lon_e = proj.to_geo(area[2], area[3])
        try:
            from .osm import OVERPASS_URLS, _complete

            query = tall_query(float(lat_s), float(lon_w), float(lat_n), float(lon_e))
            data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query, rounds=3, check=_complete))
            elements = [e for e in data.get("elements", []) if e.get("type") == "way"]
            towers, count = far_buildings(elements, proj.to_local, ground, hole, within=strip.buffer(city_m))
            if not towers.empty:
                nodes.append(Node("FarBuildings", [(towers, 1)]))
            info["buildings"] = count
        except (FetchError, ValueError) as exc:
            info["notes"].append(f"Sin edificios lejanos: {exc}")
    return nodes, info


MATERIALS = [Material("FarTerrain", roughness=1.0), Material("FarBuildings", roughness=0.7)]


def write(path: str, nodes: list[Node], info: dict) -> None:
    write_glb(path, nodes, MATERIALS, {"mapgen": {"backdrop": info}})
