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
                centre=(0.0, 0.0), uv_rect=None, inside=None, covered=None, sink: float = 0.0, fade=None) -> MeshBuilder:  # fmt: skip
    """Malla del relieve lejano a partir de una grilla ``heights[j, i]`` en ``(x0 + i*step, y0 + j*step)``.

    Los triángulos cuyo centro cae en ``hole`` (la franja con su margen) no van: ahí está el terreno fino. Con
    ``inside``, solo los que tienen el centro dentro; con ``covered``, no van los que tienen los tres vértices
    dentro (los del borde quedan, ``sink`` metros más abajo, para que no quede rendija con la malla más fina).
    Con ``uv_rect`` (x0, y0, x1, y1) lleva coordenadas de textura para una imagen de ese rectángulo (arriba el
    norte) y color blanco; sin él, color por altura, que con ``fade(colores, x, y, z)`` se aclara, se azula y se
    destiñe con la distancia (perspectiva aérea, ``mapgen.aerial``)."""
    m = MeshBuilder()
    ny, nx = heights.shape
    if nx < 2 or ny < 2:
        return m
    gx, gy = np.meshgrid(x0 + np.arange(nx) * step, y0 + np.arange(ny) * step)
    dist = np.hypot(gx - centre[0], gy - centre[1])
    z = heights - datum - curvature_drop(dist) - sink
    gzy, gzx = np.gradient(heights, step)
    slope = np.hypot(gzx, gzy).ravel()
    pos = np.column_stack([gx.ravel(), gy.ravel(), z.ravel()])
    normal = np.column_stack([-gzx.ravel(), -gzy.ravel(), np.ones(nx * ny)])
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    k = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, d = k[:-1, :-1].ravel(), k[:-1, 1:].ravel(), k[1:, 1:].ravel(), k[1:, :-1].ravel()
    tri = np.concatenate([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    mid = pos[tri, :2].mean(axis=1)
    if hole is not None and not hole.is_empty:
        keep = ~shapely.contains_xy(hole, mid[:, 0], mid[:, 1])
        tri, mid = tri[keep], mid[keep]
    if inside is not None:
        keep = shapely.contains_xy(inside, mid[:, 0], mid[:, 1])
        tri, mid = tri[keep], mid[keep]
    if covered is not None and len(tri):
        flags = shapely.contains_xy(covered, pos[:, 0], pos[:, 1])
        tri = tri[~flags[tri].all(axis=1)]
    if not len(tri):
        return m
    if uv_rect is not None:
        ux0, uy0, ux1, uy1 = uv_rect
        uv = np.column_stack([(pos[:, 0] - ux0) / (ux1 - ux0), (uy1 - pos[:, 1]) / (uy1 - uy0)])
        m.add(pos, normal, tri.ravel(), uv, np.ones(3, dtype=np.float32))
        return m
    base = float(np.nanpercentile(heights, 10))
    colours = terrain_colours(heights.ravel(), base, lat, slope)
    if fade is not None:
        colours = fade(colours, pos[:, 0], pos[:, 1], pos[:, 2])
    m.add(pos, normal, tri.ravel(), None, colours)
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


def far_buildings(elements: list[dict], to_local, ground, hole=None, min_height: float = MIN_TALL, within=None,
                  roof=None, fade=None) -> tuple[MeshBuilder, int]:  # fmt: skip
    """Prismas de los edificios altos de ``elements`` (respuesta de Overpass con ``geom``) fuera de ``hole``.

    ``to_local(lat, lon)`` da (x, y); ``ground(x, y)`` la altura del suelo ahí ya medida desde el origen. El tono
    es neutro y apagado, como el de ``mapgen.skyline``: cada pared más clara o más oscura según hacia dónde mira y
    todo perdiéndose en la bruma con la distancia a ``hole``. ``roof(x, y)``, si está, da el color lineal del techo
    (el de la imagen satelital) o None. ``fade(colores, distancia, altura)``, si está, hace la bruma del lugar
    (``mapgen.aerial.fade``) en vez del tono fijo."""
    from .skyline import BASE, HAZE, HAZE_M

    base_tone, glass_tone = BASE * 0.95, np.array([0.20, 0.25, 0.30], dtype=np.float32)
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
        seed = int(el.get("id", 0)) if str(el.get("id", "")).isdigit() else int(abs(c.x) * 7 + abs(c.y) * 13)
        tone = (glass_tone if glassy else base_tone) * (0.9 + 0.2 * ((seed * 2654435761) % 1000) / 1000.0)
        far = hole.distance(c) if hole is not None else 0.0
        haze = 1.0 - math.exp(-far / HAZE_M)

        def tint(colour, far=far, haze=haze, mid=z0 + h / 2.0):
            if fade is not None:
                return fade(np.asarray(colour, dtype=np.float32)[None, :], np.array([far]), np.array([mid]))[0]
            return (np.asarray(colour, dtype=np.float32) * (1 - haze) + HAZE * haze).astype(np.float32)

        top, bottom = z0 + h, z0 + low - 1.0
        for p, q in zip(ring, np.roll(ring, -1, axis=0)):
            d = q - p
            n = float(np.hypot(*d))
            if n < 0.3:
                continue
            normal = np.array([d[1] / n, -d[0] / n, 0.0])
            # Tono por orientación, como en el relieve urbano: el norte más claro, el oeste más oscuro.
            shade = 0.85 + 0.11 * normal[1] + 0.08 * normal[0]
            quad = [[*p, bottom], [*q, bottom], [*q, top], [*p, top]]
            m.add(quad, normal, [0, 1, 2, 0, 2, 3], None, tint(tone * shade))
        from .layers import triangulate

        verts, idx = triangulate(poly.simplify(1.0))
        if len(idx):
            roof_tone = tone * 0.85
            if roof is not None:
                rc = roof(c.x, c.y)
                if rc is not None and np.all(np.isfinite(rc)):
                    roof_tone = np.asarray(rc, dtype=np.float32) * 0.9
            m.add(np.column_stack([verts, np.full(len(verts), top)]), np.array([0.0, 0.0, 1.0]), idx, None, tint(roof_tone))
        count += 1
    return m, count


def _photo(imagery, rect, max_px: int = 4096) -> bytes | None:
    """JPEG de la imagen satelital del rectángulo, al zoom que da ``max_px`` de lado (o None si no se pudo)."""
    from io import BytesIO

    from .geo import zoom_for_resolution

    if imagery is None:
        return None
    side = max(rect[2] - rect[0], rect[3] - rect[1])
    zoom = zoom_for_resolution(imagery.proj.lat0, side / max_px, imagery.max_zoom, min_zoom=8)
    try:
        img = imagery.crop(*rect, zoom, max_px)
    except (FetchError, OSError, ValueError):
        return None
    out = BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def build(fetcher: Fetcher, proj, strip, datum: float, reach_m: float = 60_000.0, city_m: float = 3_000.0,
          step: float | None = None, hole_margin: float = 150.0, imagery=None, near_step: float = 60.0,
          skyline_m: float = 4_000.0, aerial: dict | None = None) -> tuple[list[Node], dict]:  # fmt: skip
    """Nodos de la lejanía alrededor de ``strip`` (la franja del corredor, en coordenadas locales).

    Con ``imagery`` (ver ``mapgen.imagery``) el relieve lleva la imagen satelital encima: de lejos la ciudad se
    ve como ciudad (techos, calles, parques) y no como un llano de un color. Hasta ``city_m`` de la franja va una
    malla más fina (``near_step``) con una imagen más detallada; más allá, la malla gruesa hasta ``reach_m``.
    Hasta ``skyline_m`` más allá de ``city_m`` va el relieve urbano (``mapgen.skyline``): bloques por celda con la
    altura de los edificios de esa celda, o la que sugieren el uso de suelo o la imagen.

    Todo se aclara, se azula y pierde color con la distancia a la franja (perspectiva aérea, ``mapgen.aerial``):
    con ``aerial`` (los parámetros del lugar, ``atmosphere["aerial"]``) o, sin ellos, los de un aire común."""
    from . import aerial as air
    from .terrain import fetch_heightfield

    info: dict = {"reach_m": reach_m, "city_m": city_m, "notes": []}
    nodes: list[Node] = []
    materials: list[Material] = []
    hole = strip.buffer(hole_margin)
    near_area = strip.buffer(city_m) if city_m > 0 else None
    minx, miny, maxx, maxy = strip.bounds
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    field = None
    air_p = aerial or air.default(latitude=proj.lat0)
    info["aerial"] = {k: air_p[k] for k in ("density_per_m", "colour", "layer_top_m", "desaturation")}

    def far_of(x, y):
        return shapely.distance(strip, shapely.points(np.asarray(x, float), np.asarray(y, float)))

    def fade_at(colours, dist, z):
        return air.fade(colours, dist, z, air_p)
    far_image = None

    def add_node(name: str, mesh: MeshBuilder, image: bytes | None) -> None:
        materials.append(Material(name, image=image, roughness=1.0) if image else Material(name, roughness=1.0))
        nodes.append(Node(name, [(mesh, len(materials) - 1)]))

    if reach_m > 0:
        half = max(maxx - minx, maxy - miny) / 2 + reach_m
        step = step or float(np.clip(half / 110.0, 120.0, 900.0))
        n = int(math.ceil(2 * half / step)) + 1
        try:
            field = fetch_heightfield(fetcher, proj, cx - half, cy - half, n, n, step, step, 0.0, None, None)
        except (FetchError, ValueError) as exc:
            info["notes"].append(f"Sin relieve lejano: {exc}")
        if field is not None:
            rect = (cx - half, cy - half, cx - half + (n - 1) * step, cy - half + (n - 1) * step)
            image = _photo(imagery, rect)
            far_image = (image, rect) if image else None  # la foto sin bruma: de ella salen los colores de los techos
            if image:
                image = air.fade_image(image, field.heights, rect, datum, far_of, air_p)
            terrain = far_terrain(field.heights, rect[0], rect[1], step, datum, proj.lat0, hole, (cx, cy),
                                  uv_rect=rect if image else None, covered=near_area, sink=3.0 if near_area is not None else 0.0,
                                  fade=lambda c, x, y, z: fade_at(c, far_of(x, y), z))  # fmt: skip
            if not terrain.empty:
                add_node("FarTerrain", terrain, image)
                info["terrain_triangles"] = terrain.triangle_count
                info["terrain_photo"] = image is not None
            info["terrain_step_m"] = round(step, 1)

    if near_area is not None and imagery is not None:
        # La ciudad alrededor de la franja: malla más fina con la imagen de cerca.
        bx0, by0, bx1, by1 = near_area.bounds
        nx, ny = int(math.ceil((bx1 - bx0) / near_step)) + 1, int(math.ceil((by1 - by0) / near_step)) + 1
        try:
            near = fetch_heightfield(fetcher, proj, bx0, by0, nx, ny, near_step, near_step, 0.0, None, None)
        except (FetchError, ValueError) as exc:
            near = None
            info["notes"].append(f"Sin relieve cercano: {exc}")
        if near is not None:
            rect = (bx0, by0, bx0 + (nx - 1) * near_step, by0 + (ny - 1) * near_step)
            image = _photo(imagery, rect)
            if image is not None:
                image = air.fade_image(image, near.heights, rect, datum, far_of, air_p)
                mesh = far_terrain(near.heights, bx0, by0, near_step, datum, proj.lat0, hole, (cx, cy), uv_rect=rect, inside=near_area)
                if not mesh.empty:
                    add_node("NearTerrain", mesh, image)
                    info["near_triangles"] = mesh.triangle_count

    sat = _sat_sampler(far_image)

    def ground(x: float, y: float) -> float:
        if field is None:
            return 0.0
        return float(field.sample(x, y)) - datum - float(curvature_drop(np.hypot(x - cx, y - cy)))

    if city_m > 0:
        area = near_area.bounds
        lat_s, lon_w = proj.to_geo(area[0], area[1])
        lat_n, lon_e = proj.to_geo(area[2], area[3])
        try:
            from .osm import OVERPASS_URLS, _complete

            query = tall_query(float(lat_s), float(lon_w), float(lat_n), float(lon_e))
            data = json.loads(fetcher.post_form(OVERPASS_URLS, {"data": query}, cache_key="overpass:" + query, rounds=3, check=_complete))
            elements = [e for e in data.get("elements", []) if e.get("type") == "way"]
            towers, count = far_buildings(elements, proj.to_local, ground, hole, within=near_area,
                                          roof=(lambda x, y: sat.colour([x], [y], 80.0)[0]) if sat is not None else None, fade=fade_at)  # fmt: skip
            if not towers.empty:
                materials.append(Material("FarBuildings", roughness=0.7))
                nodes.append(Node("FarBuildings", [(towers, len(materials) - 1)]))
            info["buildings"] = count
        except (FetchError, ValueError) as exc:
            info["notes"].append(f"Sin edificios lejanos: {exc}")
    if skyline_m > 0:
        _skyline(fetcher, proj, strip, hole, near_area, city_m, skyline_m, field, datum, (cx, cy), sat, nodes, materials, info, fade_at)
    if imagery is not None and any(m.image for m in materials):
        info["attribution"] = [imagery.attribution or "Imagen satelital"]
    info["materials"] = materials
    return nodes, info


def _sat_sampler(far_image):
    """Muestreo por celdas de la imagen satelital lejana (``mapgen.skyline.satellite_sampler``), o None."""
    if far_image is None:
        return None
    from io import BytesIO

    from PIL import Image

    from .skyline import satellite_sampler

    return satellite_sampler(Image.open(BytesIO(far_image[0])), far_image[1])


def _skyline(fetcher, proj, strip, hole, near_area, city_m, skyline_m, field, datum, centre, satellite, nodes, materials, info,
             fade=None) -> None:  # fmt: skip
    """Relieve urbano: un nodo por anillo (``SkylineNear`` hasta ``city_m``, ``SkylineFar`` más allá)."""
    from . import skyline

    outer = strip.buffer(city_m + skyline_m)
    known, landuse, notes = skyline.fetch_osm(fetcher, proj, outer.bounds)
    info["notes"] += notes

    def ground(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        if field is None:
            return np.zeros_like(x)
        return field.sample(x, y) - datum - curvature_drop(np.hypot(x - centre[0], y - centre[1]))

    rings = []
    if near_area is not None:  # hasta city_m: sin las torres de 40 m o más, que van como prismas aparte
        rings.append(("SkylineNear", near_area.difference(hole), 100.0, MIN_TALL, skyline.PERCENTILE, 3, skyline.MIN_KNOWN))
        rings.append(("SkylineFar", outer.difference(near_area), 200.0, None, 80.0, 2, 9.0))
    else:
        rings.append(("SkylineFar", outer.difference(hole), 200.0, None, 80.0, 2, 9.0))
    stats = {}
    for name, area, cell, cap, pct, per_cell, min_h in rings:
        if area.is_empty:
            continue
        mesh, st = skyline.ring_mesh(area, hole, cell, ground, strip, known, landuse, satellite, cap, pct, per_cell, min_h, fade=fade)
        stats[name] = st
        if not mesh.empty:
            materials.append(Material(name, roughness=0.95))
            nodes.append(Node(name, [(mesh, len(materials) - 1)]))
            st["triangles"] = mesh.triangle_count
    info["skyline"] = stats


def write(path: str, nodes: list[Node], info: dict) -> None:
    materials = info.pop("materials", None) or [Material("FarTerrain", roughness=1.0)]
    write_glb(path, nodes, materials, {"mapgen": {"backdrop": info}})
