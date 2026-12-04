"""Pipeline completo: coordenadas -> archivo .glb + metadatos .json."""

from __future__ import annotations

import io
import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import numpy as np
import shapely
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from . import layers, textures
from .fetch import Fetcher
from .geo import Projection, meters_per_pixel
from .gltf import Material, MeshBuilder, Node, write_glb
from .imagery import PROVIDERS, Imagery
from .osm import fetch_osm, parse_osm, sea_polygons
from .terrain import fetch_heightfield, flat_heightfield

MAX_RADIUS = 5000.0


@dataclass
class Options:
    lat: float
    lon: float
    radius: float = 300.0  # mitad del lado del cuadrado, en metros
    output: str = "output/map.glb"
    terrain_step: float = 4.0  # tamaño de celda del terreno, en metros
    terrain_smooth: float = 12.0  # suavizado del relieve, en metros
    flat: bool = False  # terreno plano (sin descargar elevación)
    resolution: float = 0.3  # metros por píxel de la imagen satelital
    chunk_size: float = 512.0  # lado de cada baldosa de terreno, en metros
    max_texture: int = 4096
    imagery_url: str = PROVIDERS["esri"]["url"]
    imagery_max_zoom: int = PROVIDERS["esri"]["max_zoom"]
    imagery_attribution: str = PROVIDERS["esri"]["attribution"]
    buildings: bool = True
    roads: bool = True
    water: bool = True
    trees: bool = True
    max_trees: int = 6000
    roof_satellite_max_height: float = 30.0  # sobre esta altura el techo usa textura genérica
    collision: bool = True  # sufijo -col: Godot genera la colisión al importar
    cache_dir: str = ".mapgen-cache"
    seed: int = 1


Progress = Callable[[float, str], None]


def _jpeg(img, quality: int = 90) -> bytes:
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def _godot(x: float, y: float, z: float) -> list[float]:
    return [round(float(x), 2), round(float(z), 2), round(float(-y), 2)]


def generate(opts: Options, progress: Progress | None = None) -> dict:
    """Genera el modelo y devuelve un resumen. Escribe ``output`` y un ``.json`` al lado."""
    if not -85.0 <= opts.lat <= 85.0 or not -180.0 <= opts.lon <= 180.0:
        raise ValueError("Coordenadas fuera de rango")
    if not 20.0 <= opts.radius <= MAX_RADIUS:
        raise ValueError(f"El radio debe estar entre 20 y {MAX_RADIUS:.0f} metros")
    started = time.time()
    say = progress or (lambda fraction, message: None)
    fetcher = Fetcher(opts.cache_dir or None)
    proj = Projection(opts.lat, opts.lon)
    r = opts.radius
    side = 2 * r
    bounds = (-r, -r, r, r)
    area = box(*bounds)

    # ---- grilla: baldosas cuadradas, cada una con un número entero de celdas
    n_chunks = max(1, math.ceil(side / opts.chunk_size - 1e-6))
    cells = max(2, round(side / n_chunks / opts.terrain_step))
    n_cells = n_chunks * cells
    step = side / n_cells

    say(0.02, "Descargando OpenStreetMap")
    lat_s, lon_w = proj.to_geo(-r, -r)
    lat_n, lon_e = proj.to_geo(r, r)
    osm = fetch_osm(fetcher, float(lat_s), float(lon_w), float(lat_n), float(lon_e))
    features = parse_osm(osm, proj)
    sea = unary_union(sea_polygons(features, area))

    say(0.08, "Descargando elevación")
    if opts.flat:
        hf = flat_heightfield(-r, -r, n_cells + 1, n_cells + 1, step, step)
        elevation = 0.0
    else:
        hf = fetch_heightfield(fetcher, proj, -r, -r, n_cells + 1, n_cells + 1, step, step, opts.terrain_smooth)
        if not sea.is_empty:
            # La elevación abierta trae ruido sobre el agua (barcos, grúas): el mar va a nivel 0.
            gx, gy = np.meshgrid(-r + np.arange(n_cells + 1) * step, -r + np.arange(n_cells + 1) * step)
            hf.heights[shapely.contains_xy(sea, gx, gy)] = 0.0
        elevation = float(hf.sample(0.0, 0.0))
        hf.heights -= elevation  # el punto elegido queda en altura 0

    # ---- imagen satelital y terreno, por baldosa
    imagery = Imagery(fetcher, proj, opts.imagery_url, opts.imagery_max_zoom, opts.imagery_attribution)
    resolution = max(opts.resolution, side / 32768.0)
    zoom = imagery.pick_zoom(resolution)
    materials: list[Material] = []
    nodes: list[Node] = []
    chunks: list[layers.Chunk] = []
    col = "-col" if opts.collision else ""
    chunk_len = side / n_chunks
    for cy in range(n_chunks):
        for cx in range(n_chunks):
            done = len(chunks) / n_chunks**2
            say(0.12 + 0.5 * done, f"Imagen satelital {len(chunks) + 1}/{n_chunks**2} (zoom {zoom})")
            x0, y0 = -r + cx * chunk_len, -r + cy * chunk_len
            img = imagery.crop(x0, y0, x0 + chunk_len, y0 + chunk_len, zoom, opts.max_texture)
            materials.append(Material(f"Satellite_{cx}_{cy}", image=_jpeg(img), roughness=0.95))
            chunk = layers.Chunk(cx, cy, x0, y0, x0 + chunk_len, y0 + chunk_len, len(materials) - 1)
            chunks.append(chunk)
            mesh = layers.build_terrain(hf, chunk, cx * cells, (cx + 1) * cells, cy * cells, (cy + 1) * cells)
            nodes.append(Node(f"Terrain_{chunk.name}{col}", [(mesh, chunk.material)]))

    def material(name: str, **kwargs) -> int:
        materials.append(Material(name, **kwargs))
        return len(materials) - 1

    stats = {"buildings": 0, "roads": 0, "trees": 0}
    footprints = []

    # ---- edificios
    if opts.buildings:
        say(0.64, "Construyendo edificios")
        mats = {
            "residential": material("Facade_Residential", image=textures.facade_residential(), repeat=True, roughness=0.85),
            "office": material("Facade_Office", image=textures.facade_office(), repeat=True, roughness=0.3, metallic=0.1),
            "industrial": material("Facade_Industrial", image=textures.facade_industrial(), repeat=True, roughness=0.6, metallic=0.2),
            "roof": material("Roof_Generic", image=textures.roof_generic(), repeat=True, roughness=0.95),
        }
        builders: dict[tuple[int, int], MeshBuilder] = {}

        def builder(chunk_index: int, mat: int) -> MeshBuilder:
            return builders.setdefault((chunk_index, mat), MeshBuilder())

        def chunk_at(x: float, y: float) -> int:
            cx = min(n_chunks - 1, max(0, int((x + r) / chunk_len)))
            cy = min(n_chunks - 1, max(0, int((y + r) / chunk_len)))
            return cy * n_chunks + cx

        for feat in layers.filter_building_parts(features):
            for poly in layers.polygons_of(feat.geom.intersection(area)):
                poly = poly.simplify(0.15)
                if poly.is_empty or poly.area < 4.0:
                    continue
                ring = np.asarray(poly.exterior.coords)
                ground = hf.sample(ring[:, 0], ring[:, 1])
                ref = float((ground.min() + ground.max()) / 2)
                height, min_height = layers.building_heights(feat.tags, feat.osm_id, poly.area)
                top = max(ref + height, float(ground.max()) + 2.0)
                base = ref + min_height if min_height > 0 else float(ground.min()) - 0.5
                style = layers.facade_style(feat.tags, height)
                colour = layers.building_colour(feat.tags, feat.osm_id, style)
                home = chunk_at(poly.centroid.x, poly.centroid.y)
                layers.add_walls(builder(home, mats[style]), poly, base, top, ref, colour, feat.osm_id, style)
                satellite_roof = height <= opts.roof_satellite_max_height
                for index, chunk in enumerate(chunks):
                    if satellite_roof:
                        part = shapely.clip_by_rect(poly, chunk.x0, chunk.y0, chunk.x1, chunk.y1)
                    else:
                        part = poly if index == home else None
                    for piece in layers.polygons_of(part):
                        verts, idx = layers.triangulate(piece)
                        if not len(idx):
                            continue
                        pos = np.column_stack([verts, np.full(len(verts), top)])
                        if satellite_roof:
                            builder(index, chunk.material).add(pos, layers.UP, idx, chunk.uv(verts[:, 0], verts[:, 1]))
                        else:
                            builder(index, mats["roof"]).add(pos, layers.UP, idx, verts / 6.0, colour * 0.9)
                footprints.append(poly)
                stats["buildings"] += 1
        for index, chunk in enumerate(chunks):
            prims = [(mesh, mat) for (ci, mat), mesh in sorted(builders.items(), key=lambda kv: kv[0]) if ci == index]
            if prims:
                nodes.append(Node(f"Buildings_{chunk.name}{col}", prims))

    drape_cell = max(step * 2, 6.0)
    road_lines = []
    roads_geom = shapely.Polygon()

    # ---- agua
    water_geom = shapely.Polygon()
    if opts.water:
        shapes = [f.geom for f in features if f.kind == "water"]
        if not sea.is_empty:
            shapes.append(sea)
        streams = []
        for f in features:
            if f.kind == "waterway" and f.tags.get("tunnel") not in ("yes", "culvert"):
                default = 14.0 if f.tags.get("waterway") == "river" else 6.0 if f.tags.get("waterway") == "canal" else 2.5
                streams.append((f.geom, layers.parse_length(f.tags.get("width")) or default))
        if streams:
            shapes.append(layers.buffer_lines(streams, area))
        if shapes:
            water_geom = unary_union(shapes).intersection(area)
            mesh = MeshBuilder()
            layers.drape(mesh, water_geom, hf, bounds, drape_cell, 0.06, 8.0)
            if not mesh.empty:
                nodes.append(Node("Water", [(mesh, material("Water", color=(0.10, 0.22, 0.30, 1.0), roughness=0.08))]))

    # ---- calles, senderos y vías de tren
    if opts.roads:
        say(0.76, "Trazando calles")
        road_items, path_items, rail_items = [], [], []
        for f in features:
            if f.kind == "rail":
                rail_items.append((f.geom, 3.0))
                continue
            if f.kind != "road":
                continue
            spec = layers.road_width(f.tags)
            if spec is None:
                continue
            (road_items if spec[0] == "road" else path_items).append((f.geom, spec[1]))
            clipped = f.geom.intersection(area)
            for line in getattr(clipped, "geoms", [clipped]):
                if isinstance(line, LineString) and line.length > 1.0:
                    line = line.segmentize(max(step * 2, 5.0))
                    xy = np.asarray(line.coords)
                    z = hf.sample(xy[:, 0], xy[:, 1])
                    road_lines.append(
                        {
                            "id": f.osm_id,
                            "name": f.tags.get("name", ""),
                            "highway": f.tags.get("highway", ""),
                            "kind": spec[0],
                            "width": round(spec[1], 2),
                            "oneway": f.tags.get("oneway") == "yes",
                            "points": [_godot(px, py, pz) for (px, py), pz in zip(xy, z)],
                        }
                    )
        roads_geom = layers.buffer_lines(road_items, area)
        paths_geom = layers.buffer_lines(path_items, area).difference(roads_geom)
        rails_geom = layers.buffer_lines(rail_items, area).difference(roads_geom)
        stats["roads"] = len(road_items) + len(path_items)
        for name, geom, offset, mat_args in (
            ("Roads", roads_geom, 0.12, dict(image=textures.asphalt(), repeat=True, roughness=0.9)),
            ("Paths", paths_geom, 0.09, dict(image=textures.pavement(), repeat=True, roughness=0.9)),
            ("Rails", rails_geom, 0.15, dict(color=(0.16, 0.14, 0.13, 1.0), roughness=0.95)),
        ):
            mesh = MeshBuilder()
            layers.drape(mesh, geom, hf, bounds, drape_cell, offset, 4.0)
            if not mesh.empty:
                nodes.append(Node(name, [(mesh, material(name, **mat_args))]))

    # ---- árboles
    tree_points = []
    if opts.trees:
        say(0.86, "Plantando árboles")
        rng = np.random.default_rng(opts.seed)
        pts = [np.array([[f.geom.x, f.geom.y]]) for f in features if f.kind == "tree" and area.contains(f.geom)]
        for f in features:
            if f.kind == "tree_row":
                line = f.geom.intersection(area)
                if isinstance(line, LineString) and line.length > 4:
                    dists = np.arange(2.0, line.length, 8.0)
                    pts.append(np.array([[p.x, p.y] for p in (line.interpolate(d) for d in dists)]).reshape(-1, 2))
        blocked = unary_union([*footprints, roads_geom, water_geom]) if (footprints or not roads_geom.is_empty) else shapely.Polygon()
        budget = max(0, opts.max_trees - sum(len(p) for p in pts))
        for kind, spacing in (("wood", 8.0), ("park", 22.0)):
            zones = [f.geom for f in features if f.kind == kind]
            if zones and budget > 0:
                zone = unary_union(zones).intersection(area).difference(blocked.buffer(1.5))
                found = layers.scatter_points(zone, spacing, rng, budget)
                budget -= len(found)
                pts.append(found)
        if pts:
            xy = np.concatenate(pts)[: opts.max_trees]
            z = hf.sample(xy[:, 0], xy[:, 1])
            mesh = MeshBuilder()
            for (px, py), pz in zip(xy, z):
                height = float(rng.uniform(5.0, 11.0))
                layers.add_tree(mesh, px, py, pz, height, rng)
                tree_points.append(_godot(px, py, pz) + [round(height, 1)])
            if not mesh.empty:
                nodes.append(Node("Trees", [(mesh, material("Vegetation", roughness=0.95))]))
            stats["trees"] = len(xy)

    # ---- exportación
    say(0.93, "Escribiendo el modelo")
    sources = [
        "Geometría © colaboradores de OpenStreetMap (ODbL)",
        opts.imagery_attribution,
        "Elevación: Mapzen Terrain Tiles (AWS Open Data)",
    ]
    out = Path(opts.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    extras = {"origin_lat": opts.lat, "origin_lon": opts.lon, "origin_elevation": round(elevation, 2), "attribution": sources}
    write_glb(str(out), nodes, materials, extras)
    triangles = sum(mesh.triangle_count for node in nodes for mesh, _ in node.primitives)
    summary = {
        "glb": str(out),
        "origin": {"lat": opts.lat, "lon": opts.lon, "elevation_m": round(elevation, 2)},
        "size_m": side,
        "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro; origen en el punto elegido",
        "terrain": {"cell_m": round(step, 3), "chunks": n_chunks**2, "min_y": round(float(hf.heights.min()), 2), "max_y": round(float(hf.heights.max()), 2)},
        "imagery": {"zoom": zoom, "m_per_px": round(meters_per_pixel(opts.lat, zoom), 3)},
        "stats": {**stats, "triangles": triangles, "nodes": len(nodes), "file_mb": round(out.stat().st_size / 1e6, 2), "seconds": round(time.time() - started, 1)},
        "attribution": sources,
        "options": {k: v for k, v in asdict(opts).items() if k not in ("cache_dir", "output")},
    }
    meta = {**summary, "roads": road_lines, "trees": tree_points}
    meta_path = out.with_suffix(".json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    summary["metadata"] = str(meta_path)
    say(1.0, "Listo")
    return summary
