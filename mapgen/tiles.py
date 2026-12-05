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

from .gltf import Material, MeshBuilder, Node, write_glb

MANIFEST = "tiles.json"
TEXTURES = "textures"
# Lo que se ve de lejos: el suelo, el agua, las calles y los volúmenes construidos. Árboles, mobiliario,
# cierres, demarcación y luces solo existen en la versión completa.
FAR_LAYERS = ("Terrain", "Ground", "Buildings", "Water", "Roads", "Sidewalks", "Bridges", "Piers")

Key = tuple[int, int]


class Grid:
    """Grilla de baldosas iguales que cubre justo el mapa: la baldosa (0, 0) es la esquina suroeste."""

    def __init__(self, bounds: tuple[float, float, float, float], size: float):
        self.x0, self.y0, x1, y1 = bounds
        self.nx = max(1, round((x1 - self.x0) / size))
        self.ny = max(1, round((y1 - self.y0) / size))
        # El lado pedido se ajusta para que entre un número entero de baldosas, sin franjas angostas en el borde.
        self.sx, self.sy = (x1 - self.x0) / self.nx, (y1 - self.y0) / self.ny

    def keys(self, xy) -> np.ndarray:
        xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
        kx = np.clip(np.floor((xy[:, 0] - self.x0) / self.sx), 0, self.nx - 1)
        ky = np.clip(np.floor((xy[:, 1] - self.y0) / self.sy), 0, self.ny - 1)  # lo que sobresale del mapa va a la del borde
        return np.stack([kx, ky], axis=1).astype(np.int64)

    def key(self, x: float, y: float) -> Key:
        k = self.keys([[x, y]])[0]
        return int(k[0]), int(k[1])

    def box(self, key: Key) -> tuple[float, float, float, float]:
        return self.x0 + key[0] * self.sx, self.y0 + key[1] * self.sy, self.x0 + (key[0] + 1) * self.sx, self.y0 + (key[1] + 1) * self.sy


def _split_mesh(mesh: MeshBuilder, grid: Grid) -> dict[Key, MeshBuilder]:
    """Reparte los triángulos según la baldosa donde cae su centro."""
    pos, nrm, uv, col, idx = mesh.arrays()
    tris = idx.reshape(-1, 3)
    keys = grid.keys(pos[tris].mean(axis=1)[:, :2])
    uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    out: dict[Key, MeshBuilder] = {}
    for k, key in enumerate(uniq):
        used, local = np.unique(tris[inverse == k], return_inverse=True)
        piece = MeshBuilder()
        piece.add(pos[used], nrm[used], local.reshape(-1), uv[used], col[used])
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
            out.append(Node(node.name[:-4] if node.name.endswith("-col") else node.name, node.primitives))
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
    total_bytes = 0
    grid = Grid(bounds, size)
    for (kx, ky), tile_nodes in partition(nodes, grid).items():
        name = f"tile_{kx}_{ky}"
        west, south, east, north = grid.box((kx, ky))
        low, high = _height_range(tile_nodes)
        if not np.isfinite(low):
            low = high = 0.0
        tile_extras = {**(extras or {}), "tile": [kx, ky]}
        full = prepare(tile_nodes) if prepare else tile_nodes
        write_glb(str(root / f"{name}.glb"), full, materials, tile_extras, instancing=instancing, compact=compact,
                  texture_dir=texture_dir, texture_uri=TEXTURES + "/")  # fmt: skip
        row = {
            "id": f"{kx}_{ky}",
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
        distant = far_version(tile_nodes) if far else []
        if distant:
            write_glb(str(root / f"{name}_lod.glb"), distant, materials, {**tile_extras, "lod": True}, instancing=False,
                      compact=compact, texture_dir=texture_dir, texture_uri=TEXTURES + "/")  # fmt: skip
            row["lod"] = f"{name}_lod.glb"
            row["lod_triangles"] = _triangles(distant)
            row["lod_bytes"] = os.path.getsize(root / f"{name}_lod.glb")
        total_bytes += row["bytes"] + row.get("lod_bytes", 0)
        rows.append(row)
    texture_files = sorted(p.name for p in Path(texture_dir).glob("*")) if os.path.isdir(texture_dir) else []
    texture_bytes = sum(os.path.getsize(os.path.join(texture_dir, f)) for f in texture_files)
    manifest = {
        "format": "mapgen-tiles",
        "version": 1,
        "tile_size": [round(grid.sx, 3), round(grid.sy, 3)],
        "grid": [grid.nx, grid.ny],
        "axes": "X = este, Y = arriba, -Z = norte; 1 unidad = 1 metro; las baldosas ya vienen en su lugar",
        **(extras or {}),
        "min": [min(r["min"][i] for r in rows) for i in range(3)] if rows else [0, 0, 0],
        "max": [max(r["max"][i] for r in rows) for i in range(3)] if rows else [0, 0, 0],
        "textures": {"folder": TEXTURES, "files": texture_files, "bytes": texture_bytes},
        "bytes": total_bytes + texture_bytes,
        "tiles": rows,
    }
    (root / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest
