"""Mapa en partes: una carpeta con un .glb por baldosa, texturas compartidas y un índice ``tiles.json``.

Sirve para mapas grandes: el motor carga solo las baldosas cercanas (ver ``mapgen_streamer.gd`` en el
complemento de Godot) y, más lejos, una versión liviana de cada una.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable

import numpy as np

from .regional_trees import distant_grove
from .gltf import Material, MeshBuilder, Node, write_glb

MANIFEST = "tiles.json"
TEXTURES = "textures"
# Lo que se ve de lejos: el suelo, el agua, las calles y los volúmenes construidos. Se agregan árboles simplificados. Mobiliario,
# cierres, demarcación y luces solo existen en la versión completa.
DISTANT_ONLY = ("PowerDistant", "PortDistant")
FAR_LAYERS = (*DISTANT_ONLY, "AirfieldSurface", "Terrain", "Ground", "Buildings", "Water", "Roads", "Sidewalks", "Bridges", "Piers")

Key = tuple[int, int]


class Grid:
    """Grilla fija de baldosas de lado ``size``, anclada en el origen del mapa.

    La baldosa (x, y) cubre de (x·lado, y·lado) a ((x+1)·lado, (y+1)·lado), con x hacia el este e y hacia
    el norte; los índices pueden ser negativos. Como no depende del tamaño del mapa, una zona vecina
    generada con el mismo origen y el mismo lado cae en índices nuevos de la misma grilla. Si el radio
    es múltiplo del lado, todas las baldosas quedan completas.
    """

    def __init__(self, bounds: tuple[float, float, float, float], size: float):
        self.size = float(size)
        x0, y0, x1, y1 = bounds
        eps = 1e-6 * self.size
        # Baldosas que toca el mapa: lo poco que sobresale del borde (un alero, un árbol) va a la del borde.
        self.low = np.array([np.floor((x0 + eps) / self.size), np.floor((y0 + eps) / self.size)])
        self.high = np.maximum(self.low, np.array([np.ceil((x1 - eps) / self.size), np.ceil((y1 - eps) / self.size)]) - 1)

    def keys(self, xy) -> np.ndarray:
        xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
        return np.clip(np.floor(xy / self.size), self.low, self.high).astype(np.int64)

    def key(self, x: float, y: float) -> Key:
        k = self.keys([[x, y]])[0]
        return int(k[0]), int(k[1])

    def box(self, key: Key) -> tuple[float, float, float, float]:
        return key[0] * self.size, key[1] * self.size, (key[0] + 1) * self.size, (key[1] + 1) * self.size


def tile_name(key: Key) -> str:
    """``3_m2`` para la baldosa (3, -2): sin guiones, que Godot lee como sufijos en los nombres."""
    return "_".join(f"m{-k}" if k < 0 else str(k) for k in key)


def _split_mesh(mesh: MeshBuilder, grid: Grid) -> dict[Key, MeshBuilder]:
    """Reparte los triángulos según la baldosa donde cae su centro."""
    pos, nrm, uv, col, idx = mesh.arrays()
    extra = mesh.attributes()
    tris = idx.reshape(-1, 3)
    keys = grid.keys(pos[tris].mean(axis=1)[:, :2])
    uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    out: dict[Key, MeshBuilder] = {}
    for k, key in enumerate(uniq):
        used, local = np.unique(tris[inverse == k], return_inverse=True)
        piece = MeshBuilder()
        piece.add(pos[used], nrm[used], local.reshape(-1), uv[used], col[used], {k: v[used] for k, v in extra.items()})
        out[(int(key[0]), int(key[1]))] = piece
    return out


def split_node_by_tiles(node: Node, grid: Grid) -> dict[Key, Node]:
    """Las partes de un nodo que caen en cada baldosa; cada una conserva el nombre del nodo."""
    out: dict[Key, Node] = {}

    def part(key: Key) -> Node:
        if key not in out:
            out[key] = Node(node.name, extras=node.extras)
        return out[key]

    if node.lights:
        for light in node.lights:
            piece = part(grid.key(light["x"], light["y"]))
            piece.lights = (piece.lights or []) + [light]
        return out
    if node.placement is not None:
        # Un objeto con lugar propio (un semáforo) va entero a la baldosa donde está parado.
        return {grid.key(node.placement[0], node.placement[1]): node}
    if node.instances is not None:
        inst = np.asarray(node.instances, dtype=np.float64)
        if len(inst):
            keys = grid.keys(inst[:, :2])
            for key in np.unique(keys, axis=0):
                piece = part((int(key[0]), int(key[1])))
                piece.primitives = node.primitives
                piece.instances = inst[(keys == key).all(axis=1)]
        return out
    for mesh, material in node.primitives:
        if mesh.empty:
            continue
        for key, piece in _split_mesh(mesh, grid).items():
            part(key).primitives.append((piece, material))
    for child in node.children:
        for key, piece in split_node_by_tiles(child, grid).items():
            part(key).children.append(piece)
    return out


def partition(nodes: list[Node], grid: Grid) -> dict[Key, list[Node]]:
    tiles: dict[Key, list[Node]] = {}
    for node in nodes:
        for key, piece in split_node_by_tiles(node, grid).items():
            tiles.setdefault(key, []).append(piece)
    return dict(sorted(tiles.items()))


def far_version(nodes: list[Node]) -> list[Node]:
    """Versión para ver de lejos: solo las capas grandes, sin el sufijo ``-col`` (no genera colisiones)."""
    out = []
    for node in nodes:
        if node.name.startswith(FAR_LAYERS) and node.primitives and node.instances is None:
            primitives = node.primitives
            if node.name.startswith("Water"):
                from .waterscape import distant_mesh

                primitives = [(distant_mesh(mesh), material) for mesh, material in primitives]
            out.append(Node(node.name[:-4] if node.name.endswith("-col") else node.name, primitives))
    return out


def _height_range(nodes: list[Node]) -> tuple[float, float]:
    low, high = np.inf, -np.inf
    for node in nodes:
        top = 0.0
        for mesh, _ in node.primitives:
            if mesh.empty:
                continue
            z = mesh.arrays()[0][:, 2]
            if node.instances is None and node.placement is None:
                low, high = min(low, float(z.min())), max(high, float(z.max()))
            else:
                top = max(top, float(z.max()))
        if node.instances is not None and len(node.instances):
            inst = np.asarray(node.instances, dtype=np.float64)
            low, high = min(low, float(inst[:, 2].min())), max(high, float((inst[:, 2] + top * inst[:, 5]).max()))
        if node.placement is not None:
            low, high = min(low, node.placement[2]), max(high, node.placement[2] + top)
        for light in node.lights or []:
            low, high = min(low, light["z"]), max(high, light["z"])
        if node.children:
            a, b = _height_range(node.children)
            low, high = min(low, a), max(high, b)
    return low, high


def _triangles(nodes: list[Node]) -> int:
    total = 0
    for node in nodes:
        copies = len(node.instances) if node.instances is not None else 1
        total += copies * sum(mesh.triangle_count for mesh, _ in node.primitives) + _triangles(node.children)
    return total


def _write_tile(root: Path, name: str, tile_id: str, key: Key, box, tile_nodes: list[Node], materials: list[Material], extras: dict | None,
                instancing: bool, compact: bool, far: bool, prepare) -> dict:  # fmt: skip
    """Escribe una baldosa (y su versión liviana) y devuelve su fila del índice."""
    texture_dir = str(root / TEXTURES)
    kx, ky = key
    west, south, east, north = box
    distant = far_version(tile_nodes) + distant_grove(tile_nodes, materials) if far else []
    tile_nodes = [n for n in tile_nodes if not n.name.startswith(DISTANT_ONLY)]
    low, high = _height_range(tile_nodes)
    if not np.isfinite(low):
        low = high = 0.0
    tile_extras = {**(extras or {}), "tile": [kx, ky]}
    full = prepare(tile_nodes) if prepare else tile_nodes
    write_glb(str(root / f"{name}.glb"), full, materials, tile_extras, instancing=instancing, compact=compact,
              texture_dir=texture_dir, texture_uri=TEXTURES + "/")  # fmt: skip
    row = {
        "id": tile_id,
        "x": kx,
        "y": ky,
        "file": f"{name}.glb",
        "lod": None,
        # Caja en ejes de Godot (X este, Y arriba, -Z norte).
        "min": [round(west, 2), round(low, 2), round(-north, 2)],
        "max": [round(east, 2), round(high, 2), round(-south, 2)],
        "triangles": _triangles(tile_nodes),
        "bytes": os.path.getsize(root / f"{name}.glb"),
    }
    if distant:
        write_glb(str(root / f"{name}_lod.glb"), distant, materials, {**tile_extras, "lod": True}, instancing=False,
                  compact=compact, texture_dir=texture_dir, texture_uri=TEXTURES + "/")  # fmt: skip
        row["lod"] = f"{name}_lod.glb"
        row["lod_triangles"] = _triangles(distant)
        row["lod_bytes"] = os.path.getsize(root / f"{name}_lod.glb")
    return row


def append_tiles(folder: str, nodes: list[Node], materials: list[Material], bounds: tuple[float, float, float, float], extras: dict | None = None,
                 instancing: bool = False, compact: bool = True, far: bool = True, prepare=None) -> list[dict]:  # fmt: skip
    """Suma a un mapa por partes las baldosas de una zona nueva (``nodes``, ya en coordenadas del mapa).

    Usa la grilla del índice. Si la zona nueva cae en una baldosa que ya existe (el borde del mapa no
    coincidía con la grilla), su parte va en un archivo aparte de la misma baldosa (``tile_X_Y_b.glb``, id
    ``X_Y_b``): nada de lo ya escrito se toca. Devuelve las filas agregadas al índice.
    """
    root = Path(folder)
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    grid = Grid(bounds, float(manifest["tile_size"]))
    taken = {row["id"] for row in manifest["tiles"]}
    added = []
    for key, tile_nodes in partition(nodes, grid).items():
        tile_id = tile_name(key)
        for letter in "bcdefghijklmnopqrstuvwxyz":
            if tile_id not in taken:
                break
            tile_id = f"{tile_name(key)}_{letter}"
        taken.add(tile_id)
        added.append(_write_tile(root, "tile_" + tile_id, tile_id, key, grid.box(key), tile_nodes, materials, extras, instancing, compact, far, prepare))
    manifest["tiles"] += added
    (root / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return added


def write_tiles(
    folder: str,
    nodes: list[Node],
    materials: list[Material],
    size: float,
    bounds: tuple[float, float, float, float],
    extras: dict | None = None,
    instancing: bool = False,
    compact: bool = True,
    far: bool = True,
    prepare: Callable[[list[Node]], list[Node]] | None = None,
) -> dict:
    """Escribe ``folder/tile_X_Y.glb`` (y ``tile_X_Y_lod.glb``), ``folder/textures/`` y ``folder/tiles.json``.

    ``bounds`` es el rectángulo del mapa (oeste, sur, este, norte) y ``size`` el lado pedido de cada baldosa.
    Las coordenadas no cambian: cada baldosa ya viene en su lugar y basta cargarla sin moverla. ``prepare``
    recibe los nodos de cada baldosa antes de escribirla (para partirlos cuando hay luces). Devuelve el índice.
    """
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    for old in root.glob("tile_*.glb"):
        old.unlink()  # restos de una corrida anterior con otra grilla
    texture_dir = str(root / TEXTURES)
    rows = []
    grid = Grid(bounds, size)
    for key, tile_nodes in partition(nodes, grid).items():
        rows.append(_write_tile(root, "tile_" + tile_name(key), tile_name(key), key, grid.box(key), tile_nodes, materials, extras,
                                instancing, compact, far, prepare))  # fmt: skip
    # El índice no guarda totales ni límites del conjunto: cada baldosa se describe sola, así que se le
    # pueden sumar baldosas de una zona vecina sin rehacer nada.
    manifest = {
        "format": "mapgen-tiles",
        "version": 1,
        "tile_size": size,
        "grid": "la baldosa (x, y) cubre X de x·lado a (x+1)·lado y Z de -(y+1)·lado a -y·lado; x crece al este, y al norte",
        "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro; las baldosas ya vienen en su lugar",
        **(extras or {}),
        "textures": TEXTURES,
        "tiles": rows,
    }
    (root / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


def write_part(path: str, nodes: list[Node], materials: list[Material], extras: dict | None = None, instancing: bool = False,
               compact: bool = True, far: bool = True, prepare: Callable[[list[Node]], list[Node]] | None = None) -> dict:  # fmt: skip
    """Escribe una parte suelta (``path`` y, con ``far``, su versión liviana ``…_lod.glb``) con las texturas en la
    carpeta ``textures/`` de al lado, compartidas con las demás partes. Devuelve sus datos para un índice."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    texture_dir = str(out.parent / TEXTURES)
    distant = far_version(nodes) + distant_grove(nodes, materials) if far else []
    nodes = [n for n in nodes if not n.name.startswith(DISTANT_ONLY)]
    low, high = _height_range(nodes)
    if not np.isfinite(low):
        low = high = 0.0
    full = prepare(nodes) if prepare else nodes
    write_glb(str(out), full, materials, extras, instancing=instancing, compact=compact, texture_dir=texture_dir, texture_uri=TEXTURES + "/")
    row = {"file": out.name, "lod": None, "low": low, "high": high, "triangles": _triangles(nodes), "bytes": os.path.getsize(out)}
    lod_path = out.with_name(out.stem + "_lod.glb")
    if distant:
        write_glb(str(lod_path), distant, materials, {**(extras or {}), "lod": True}, instancing=False, compact=compact,
                  texture_dir=texture_dir, texture_uri=TEXTURES + "/")  # fmt: skip
        row.update(lod=lod_path.name, lod_triangles=_triangles(distant), lod_bytes=os.path.getsize(lod_path))
    elif lod_path.is_file():
        lod_path.unlink()
    return row


def folder_bytes(folder: str) -> tuple[int, int]:
    """Peso total de la carpeta del mapa y, dentro de él, el de las texturas compartidas."""
    root = Path(folder)
    textures = sum(p.stat().st_size for p in (root / TEXTURES).glob("*") if p.is_file())
    return textures + sum(p.stat().st_size for p in root.glob("tile_*.glb")), textures
