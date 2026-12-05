"""Agrandar un mapa por partes hacia el norte, el sur, el este o el oeste, sin que se note la unión.

``mapgen generate --tiles`` deja en la carpeta del mapa lo necesario para continuarlo: el relieve con que
quedó, sus opciones y lo que se decidió una sola vez (país, lado de conducción, clima). ``mapgen extend``
genera la zona vecina con el mismo origen, la misma grilla de baldosas y la misma grilla de terreno, cose
su relieve al del mapa y corta suelo, calles y edificios justo en el borde que ya existe. Las baldosas
nuevas se suman al mismo ``tiles.json``; nada de lo ya escrito se toca.

Usa el mismo mecanismo que el modo corredor (``mapgen.corridor.Piece``): la zona nueva se genera en
trozos, cada uno en un cuadrado con margen de contexto, y de cada trozo se guarda solo su parte.
"""

from __future__ import annotations

import json
import math
from dataclasses import fields, replace
from pathlib import Path
from typing import Callable

import numpy as np
import shapely
import shapely.affinity
import shapely.wkt
from shapely.geometry import box
from shapely.ops import unary_union

from . import corridor
from .geo import Projection
from .gltf import MeshBuilder, Node

STATE = corridor.STATE
MAP_FILE = "mapa.json"
QUEUE_FILE = "pendiente.json"
PIECE = 640.0  # largo aproximado de cada trozo en que se genera la zona nueva
DIRECTIONS = ("norte", "sur", "este", "oeste")
HIDDEN = ("cache_dir", "output", "mapillary_token", "piece", "offline", "rules")


def _areas(state: Path) -> list[Path]:
    return sorted(state.glob("area_*.npz"))


def _save_area(state: Path, x0: float, y0: float, step: float, heights: np.ndarray, clip) -> None:
    number = len(_areas(state))
    np.savez_compressed(state / f"area_{number:03d}.npz", x0=x0, y0=y0, step=step, heights=heights, clip=clip.wkt)


FADE = 96.0  # metros en que el relieve nuevo se despega del que ya estaba


def save_map_state(folder, opts, bounds, hf, elevation: float, country: str, driving_side: str, climate: str) -> None:
    """Guarda junto a un mapa por partes recién generado lo que hace falta para agrandarlo después."""
    state = Path(folder) / STATE
    state.mkdir(parents=True, exist_ok=True)
    for old in [*_areas(state), state / QUEUE_FILE]:
        if old.is_file():
            old.unlink()
    data = {
        "version": 1,
        "origin": {"lat": opts.lat, "lon": opts.lon, "elevation_m": float(elevation)},
        "country": country,
        "driving_side": driving_side,
        "climate": climate,
        "step": float(hf.dx),
        "anchor": [float(hf.x0), float(hf.y0)],
        "rules": opts.rules or {},
        "options": {f.name: getattr(opts, f.name) for f in fields(opts) if f.name not in HIDDEN},
    }
    (state / MAP_FILE).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _save_area(state, float(hf.x0), float(hf.y0), float(hf.dx), hf.heights, box(*bounds))


def translate_nodes(nodes: list[Node], dx: float, dy: float) -> list[Node]:
    """Los mismos nodos, movidos (dx, dy) en planta: de las coordenadas de un trozo a las del mapa."""
    out = []
    for node in nodes:
        prims = []
        for mesh, material in node.primitives:
            if node.instances is not None or node.placement is not None:
                prims.append((mesh, material))  # el modelo que se copia no se mueve: se mueven sus copias
                continue
            moved = MeshBuilder()
            moved._pos = [p + np.array([dx, dy, 0.0], dtype=np.float32) for p in mesh._pos]
            moved._nrm, moved._uv, moved._col, moved._idx, moved._count = mesh._nrm, mesh._uv, mesh._col, mesh._idx, mesh._count
            prims.append((moved, material))
        instances = None
        if node.instances is not None:
            instances = np.array(node.instances, dtype=np.float64)
            if len(instances):
                instances[:, 0] += dx
                instances[:, 1] += dy
        lights = [{**light, "x": light["x"] + dx, "y": light["y"] + dy} for light in node.lights] if node.lights else node.lights
        placement = (node.placement[0] + dx, node.placement[1] + dy, *node.placement[2:]) if node.placement is not None else None
        out.append(Node(node.name, prims, instances, lights, translate_nodes(node.children, dx, dy), placement, node.extras))
    return out


def new_rectangles(covered_bounds: tuple[float, float, float, float], grow: dict[str, float]) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Rectángulos que se suman por cada dirección pedida, en orden; cada uno abarca todo el ancho que el mapa tiene en ese momento."""
    x0, y0, x1, y1 = covered_bounds
    out = []
    for name in DIRECTIONS:
        metres = float(grow.get(name) or 0.0)
        if metres <= 0:
            continue
        if name == "norte":
            rect = (x0, y1, x1, y1 + metres)
            y1 += metres
        elif name == "sur":
            rect = (x0, y0 - metres, x1, y0)
            y0 -= metres
        elif name == "este":
            rect = (x1, y0, x1 + metres, y1)
            x1 += metres
        else:
            rect = (x0 - metres, y0, x0, y1)
            x0 -= metres
        out.append((name, rect))
    return out


def split_rectangle(rect, tile: float) -> list[tuple[object, object]]:
    """Parte el rectángulo en trozos a lo largo de su lado mayor: [(trozo, celda)]. La celda es el trozo
    estirado sin fin hacia afuera: decide a qué trozo va un edificio que cruza de uno a otro."""
    x0, y0, x1, y1 = rect
    along_x = (x1 - x0) >= (y1 - y0)
    length = (x1 - x0) if along_x else (y1 - y0)
    size = max(tile, round(PIECE / tile) * tile) if tile > 0 else PIECE
    count = max(1, math.ceil(length / size - 1e-9))
    far = 1e7
    out = []
    for k in range(count):
        a = (x0 if along_x else y0) + k * size
        b = min(a + size, x1 if along_x else y1)
        lo, hi = (-far if k == 0 else a), (far if k == count - 1 else b)
        if along_x:
            out.append((box(a, y0, b, y1), box(lo, -far, hi, far)))
        else:
            out.append((box(x0, a, x1, b), box(-far, lo, far, hi)))
    return out


Progress = Callable[[float, str], None]


def extend_map(folder: str, grow: dict[str, float], cache_dir: str = ".mapgen-cache", offline: bool = False,
               mapillary_token: str | None = None, progress: Progress | None = None) -> dict:  # fmt: skip
    """Agranda el mapa de ``folder`` los metros pedidos en cada dirección (``{"norte": 500, "este": 250}``).

    Si una ampliación anterior quedó a medias, primero la termina (y deja de lado lo pedido ahora, que se
    puede repetir después). Devuelve un resumen con las baldosas agregadas.
    """
    from . import scene
    from .tiles import MANIFEST, append_tiles, folder_bytes

    say = progress or (lambda fraction, message: None)
    root = Path(folder)
    state = root / STATE
    if not (root / MANIFEST).is_file():
        raise ValueError(f"{root} no es un mapa por partes: no tiene {MANIFEST}. Se genera con «mapgen generate --tiles METROS»")
    if not (state / MAP_FILE).is_file() or not _areas(state):
        raise ValueError("Este mapa se generó con una versión anterior y no trae lo necesario para agrandarlo: vuelve a generarlo con --tiles y después amplíalo")
    info = json.loads((state / MAP_FILE).read_text(encoding="utf-8"))
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    tile = float(manifest["tile_size"])
    notes: list[str] = []

    def load_areas() -> list[tuple]:
        out = []
        for path in _areas(state):
            with np.load(path, allow_pickle=False) as data:
                out.append((float(data["x0"]), float(data["y0"]), float(data["step"]), data["heights"], shapely.wkt.loads(str(data["clip"]))))
        return out

    areas = load_areas()
    queue_path = state / QUEUE_FILE
    if queue_path.is_file():
        queue = json.loads(queue_path.read_text(encoding="utf-8"))
        notes.append("Había una ampliación a medias: se terminó esa. Si además querías agrandar más, repite el comando.")
    else:
        if any(float(v or 0) < 0 for v in grow.values()) or not any(float(grow.get(name) or 0) > 0 for name in DIRECTIONS):
            raise ValueError("Indica cuántos metros agrandar hacia al menos un lado: --norte, --sur, --este u --oeste")
        whole = {name: math.ceil(float(grow.get(name) or 0) / tile - 1e-9) * tile for name in DIRECTIONS}
        if any(abs(whole[name] - float(grow.get(name) or 0)) > 1e-6 for name in DIRECTIONS):
            notes.append(f"Las medidas se llevaron al múltiplo siguiente del lado de las partes ({tile:g} m), para que todas queden completas.")
        grow = whole
        covered = unary_union([clip for *_, clip in areas])
        queue = [{"direction": name, "rect": list(rect)} for name, rect in new_rectangles(covered.bounds, grow)]
        queue_path.write_text(json.dumps(queue), encoding="utf-8")

    origin = (info["origin"]["lat"], info["origin"]["lon"])
    proj = Projection(*origin)
    step, anchor = float(info["step"]), tuple(info["anchor"])
    base = scene.Options(lat=origin[0], lon=origin[1])
    known = {f.name for f in fields(base)}
    for key, value in info["options"].items():
        if key in known:
            setattr(base, key, value)
    base.cache_dir, base.offline, base.mapillary_token = cache_dir, offline, mapillary_token
    base.terrain_step, base.climate = step, info["climate"]
    base.rules = {**info.get("rules", {}), "country": info["country"] or "auto", "driving_side": info["driving_side"]}

    jobs = []
    for entry in queue:
        for part, cell in split_rectangle(entry["rect"], tile):
            jobs.append((entry, part, cell))
    added: list[dict] = []
    stats = {key: 0 for key in ("buildings", "roads", "trees", "furniture", "barriers")}
    seconds = 0.0
    number = sum(1 for _ in root.glob("ampliacion_*.json") if "_grafo" not in _.name)
    for index, (entry, part, cell) in enumerate(jobs):
        covered = unary_union([clip for *_, clip in areas])
        limit = box(*entry["rect"]).difference(covered)
        clip = part.difference(covered).buffer(0)
        if clip.is_empty or clip.area < 1.0:
            continue  # ya estaba hecho (una ampliación retomada)
        (cx, cy), radius, chunk_size = corridor._square(clip.bounds, step, base.chunk_size, corridor.MARGIN, anchor)
        lat, lon = proj.to_geo(cx, cy)
        move = lambda geom: shapely.affinity.translate(geom, -cx, -cy)  # noqa: E731

        def writer(piece, out, nodes, materials, extras, **how):
            rows = append_tiles(str(root), translate_nodes(nodes, cx, cy), materials, clip.bounds,
                                {k: v for k, v in extras.items() if not k.startswith("corridor_")} | {"origin_lat": origin[0], "origin_lon": origin[1]}, **how)  # fmt: skip
            added.extend(rows)
            return {"bytes": sum(row["bytes"] for row in rows), "triangles": sum(row["triangles"] for row in rows)}

        number += 1
        name = f"ampliacion_{number:03d}"
        piece = corridor.Piece(
            name=name, origin=origin, offset=(cx, cy), datum=float(info["origin"]["elevation_m"]),
            clip=move(clip), cell=move(cell), strip=move(clip), lod=bool(info["options"].get("tiles_lod", True)), limit=move(limit), writer=writer, fade=FADE,
            neighbours=[area for area in areas if area[4].distance(clip) < 2 * corridor.MARGIN],
        )  # fmt: skip
        sub = replace(base, lat=float(lat), lon=float(lon), radius=radius, chunk_size=chunk_size, tiles=0.0, output=str(root / f"{name}.glb"), piece=piece)
        summary = scene.generate(sub, lambda f, m, k=index: say((k + f) / len(jobs), f"Zona {entry['direction']}, trozo {k + 1}/{len(jobs)}: {m}"))
        x0, y0, piece_step, heights = piece.heights
        _save_area(state, x0, y0, piece_step, heights, clip)
        areas = load_areas()
        for key in stats:
            stats[key] += summary["stats"].get(key, 0)
        seconds += summary["stats"]["seconds"]
        notes += [note for note in summary["notes"] if note not in notes]
    queue_path.unlink()
    total_bytes, texture_bytes = folder_bytes(str(root))
    covered = unary_union([clip for *_, clip in areas])
    say(1.0, "Listo")
    return {
        "folder": str(root),
        "manifest": str(root / MANIFEST),
        "added": [{"direction": entry["direction"], "rect_m": [round(v, 2) for v in entry["rect"]]} for entry in queue],
        "tiles_added": len(added),
        "tiles_total": len(json.loads((root / MANIFEST).read_text(encoding="utf-8"))["tiles"]),
        "bounds_m": [round(v, 2) for v in covered.bounds],
        "bytes_added": sum(row["bytes"] + (row.get("lod_bytes") or 0) for row in added),
        "folder_mb": round(total_bytes / 1e6, 2),
        "stats": stats,
        "seconds": round(seconds, 1),
        "notes": notes,
    }
