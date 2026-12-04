"""Escritor mínimo de glTF binario (.glb), sin dependencias externas.

Las mallas se construyen en el sistema local (x este, y norte, z arriba) y se
convierten al de glTF/Godot al exportar: X este, Y arriba, -Z norte. 1 unidad = 1 m.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Material:
    name: str
    color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    image: bytes | None = None  # JPEG o PNG
    image_mime: str = "image/jpeg"
    roughness: float = 0.9
    metallic: float = 0.0
    repeat: bool = False
    double_sided: bool = False


class MeshBuilder:
    """Acumula triángulos con posición, normal, UV y color por vértice."""

    def __init__(self):
        self._pos, self._nrm, self._uv, self._col, self._idx = [], [], [], [], []
        self._count = 0

    def add(self, positions, normals, indices, uvs=None, colors=None) -> None:
        positions = np.asarray(positions, dtype=np.float32).reshape(-1, 3)
        n = len(positions)
        if n == 0:
            return
        normals = np.asarray(normals, dtype=np.float32)
        if normals.ndim == 1:
            normals = np.tile(normals, (n, 1))
        uvs = np.zeros((n, 2), np.float32) if uvs is None else np.asarray(uvs, dtype=np.float32).reshape(-1, 2)
        if colors is None:
            colors = np.ones((n, 3), np.float32)
        else:
            colors = np.asarray(colors, dtype=np.float32)
            if colors.ndim == 1:
                colors = np.tile(colors, (n, 1))
        self._pos.append(positions)
        self._nrm.append(normals)
        self._uv.append(uvs)
        self._col.append(colors)
        self._idx.append(np.asarray(indices, dtype=np.uint32).reshape(-1) + self._count)
        self._count += n

    @property
    def empty(self) -> bool:
        return self._count == 0

    @property
    def triangle_count(self) -> int:
        return sum(len(i) for i in self._idx) // 3

    def arrays(self):
        return (
            np.concatenate(self._pos),
            np.concatenate(self._nrm),
            np.concatenate(self._uv),
            np.concatenate(self._col),
            np.concatenate(self._idx),
        )


@dataclass
class Node:
    name: str
    primitives: list[tuple[MeshBuilder, int]] = field(default_factory=list)  # (malla, índice de material)


def _to_gltf_axes(v: np.ndarray) -> np.ndarray:
    return np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=1).astype(np.float32)


def write_glb(path: str, nodes: list[Node], materials: list[Material], extras: dict | None = None) -> None:
    buffer = bytearray()
    views, accessors = [], []

    def add_view(data: bytes, target: int | None = None) -> int:
        while len(buffer) % 4:
            buffer.append(0)
        view = {"buffer": 0, "byteOffset": len(buffer), "byteLength": len(data)}
        if target:
            view["target"] = target
        buffer.extend(data)
        views.append(view)
        return len(views) - 1

    def add_accessor(arr: np.ndarray, ctype: int, kind: str, target: int, minmax: bool = False) -> int:
        acc = {
            "bufferView": add_view(arr.tobytes(), target),
            "componentType": ctype,
            "count": int(len(arr)),
            "type": kind,
        }
        if minmax:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        accessors.append(acc)
        return len(accessors) - 1

    gl_materials, images, textures = [], [], []
    samplers = [
        {"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071},  # borde fijo
        {"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497},  # repetido
    ]
    for mat in materials:
        pbr = {
            "baseColorFactor": [float(c) for c in mat.color],
            "roughnessFactor": float(mat.roughness),
            "metallicFactor": float(mat.metallic),
        }
        if mat.image is not None:
            images.append({"bufferView": add_view(mat.image), "mimeType": mat.image_mime, "name": mat.name})
            textures.append({"source": len(images) - 1, "sampler": 1 if mat.repeat else 0})
            pbr["baseColorTexture"] = {"index": len(textures) - 1}
        entry = {"name": mat.name, "pbrMetallicRoughness": pbr, "doubleSided": bool(mat.double_sided)}
        if mat.color[3] < 1.0:
            entry["alphaMode"] = "BLEND"
        gl_materials.append(entry)

    gl_meshes, gl_nodes = [], []
    for node in nodes:
        prims = []
        for mesh, mat_index in node.primitives:
            if mesh.empty:
                continue
            pos, nrm, uv, col, idx = mesh.arrays()
            prims.append(
                {
                    "attributes": {
                        "POSITION": add_accessor(_to_gltf_axes(pos), 5126, "VEC3", 34962, minmax=True),
                        "NORMAL": add_accessor(_to_gltf_axes(nrm), 5126, "VEC3", 34962),
                        "TEXCOORD_0": add_accessor(uv.astype(np.float32), 5126, "VEC2", 34962),
                        "COLOR_0": add_accessor(col.astype(np.float32), 5126, "VEC3", 34962),
                    },
                    "indices": add_accessor(idx.astype(np.uint32), 5125, "SCALAR", 34963),
                    "material": mat_index,
                    "mode": 4,
                }
            )
        if not prims:
            continue
        gl_meshes.append({"name": node.name, "primitives": prims})
        gl_nodes.append({"name": node.name, "mesh": len(gl_meshes) - 1})

    doc = {
        "asset": {"version": "2.0", "generator": "mapgen"},
        "scene": 0,
        "scenes": [{"name": "Map", "nodes": list(range(len(gl_nodes)))}],
        "nodes": gl_nodes,
        "meshes": gl_meshes,
        "materials": gl_materials,
        "samplers": samplers,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": 0}],
    }
    if textures:
        doc["textures"], doc["images"] = textures, images
    if extras:
        doc["scenes"][0]["extras"] = extras

    while len(buffer) % 4:
        buffer.append(0)
    doc["buffers"][0]["byteLength"] = len(buffer)
    json_bytes = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    json_bytes += b" " * (-len(json_bytes) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(buffer)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, total))
        fh.write(struct.pack("<I4s", len(json_bytes), b"JSON"))
        fh.write(json_bytes)
        fh.write(struct.pack("<I4s", len(buffer), b"BIN\x00"))
        fh.write(buffer)
