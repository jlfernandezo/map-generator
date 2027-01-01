"""Biblioteca local, estática y verificable. Los nombres son tipos, no identificaciones."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image

from .gltf import load_glb

ROOT = Path(__file__).with_name("assets")
# Claves de model_prims. Las luminarias ya fueron clasificadas por entorno en luminaires.
TYPES = {"bench": "bench", "waste_bin": "waste_bin", "lamp_heritage": "lamp_heritage",
         "lamp_park": "lamp_heritage", "shrub": "shrub"}
MAX_BYTES = 512 * 1024
MAX_TRIANGLES = 2000
BUDGET = 120_000


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(root: Path, key: str):
    """Perfil GLB v1: una malla estática, un material PBR y tres JPEG internos."""
    require(key in TYPES.values(), "tipo desconocido")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    require(manifest["version"] == 1 and manifest["license_url"] == "https://polyhaven.com/license", "versión o licencia")
    row = manifest["models"][key]
    require(row["license"] == "CC0-1.0" and row["source"].startswith("https://polyhaven.com/a/")
            and row["author"].strip(), "procedencia")
    require(row["unit"] == "m" and row["pivot"] == "base_center" and row["scale"] == 1
            and row["lod"] == "godot_auto" and row["uv"] == "TEXCOORD_0", "convención de importación")
    path = root / (key + ".glb")
    require(path.stat().st_size <= MAX_BYTES, "peso")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == row["sha256"], "SHA-256")
    magic, version, size, length, chunk = struct.unpack_from("<4sIII4s", data)
    require((magic, version, size, chunk) == (b"glTF", 2, len(data), b"JSON"), "cabecera GLB")
    doc = json.loads(data[20:20 + length])
    require(not doc.get("animations") and not doc.get("skins") and row["animations"] == [], "animación")
    prim, = doc["meshes"][0]["primitives"]
    require(len(doc["meshes"]) == len(doc["nodes"]) == 1 and not prim.get("targets")
            and prim.get("mode", 4) == 4 and {"POSITION", "NORMAL", "TEXCOORD_0"} <= prim["attributes"].keys(), "geometría")
    require(len(doc["materials"]) == row["materials"] == 1 and prim["material"] == 0, "material")
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    maps = [pbr["baseColorTexture"], mat["normalTexture"], pbr["metallicRoughnessTexture"]]
    require(mat["occlusionTexture"]["index"] == maps[2]["index"], "ORM")
    views = {doc["images"][doc["textures"][tex["index"]]["source"]]["bufferView"] for tex in maps}
    require(len(views) == 3, "mapas PBR")
    for index in views:
        view = doc["bufferViews"][index]
        start = 28 + length + view.get("byteOffset", 0)
        with Image.open(io.BytesIO(data[start:start + view["byteLength"]])) as image:
            require(image.format == "JPEG" and image.size == (512, 512), "textura")
            image.load()

    parts = load_glb(str(path))
    (mesh, material), = parts
    pos, normal, uv, _, indices = mesh.arrays()
    require(material.image and mesh.triangle_count == row["triangles"] and 0 < mesh.triangle_count <= MAX_TRIANGLES
            and len(indices) % 3 == 0 and indices.max() < len(pos), "triángulos")
    require(np.isfinite(uv).all() and np.all(np.ptp(uv, axis=0) > .01)
            and np.allclose(np.linalg.norm(normal, axis=1), 1, atol=.01), "UV o normales")
    faces = indices.reshape(-1, 3)
    a, b, c = uv[faces].transpose(1, 0, 2)
    u, v = b - a, c - a
    require(np.all(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) > 1e-10), "triángulo UV degenerado")
    a, b, c = pos[faces].transpose(1, 0, 2)
    require(np.all(np.linalg.norm(np.cross(b - a, c - a), axis=1) > 1e-10), "triángulo degenerado")
    gltf = pos[:, [0, 2, 1]] * (1, 1, -1)
    lo, hi = gltf.min(axis=0), gltf.max(axis=0)
    require(np.allclose([lo, hi], row["bounds"], atol=.001) and np.all(hi > lo)
            and np.allclose([lo[0] + hi[0], lo[1], lo[2] + hi[2]], 0, atol=.001), "límites o pivote")
    heights = {"bench": (.65, 1.2), "lamp_heritage": (3, 5), "shrub": (.2, 2), "waste_bin": (.5, 1.2)}
    low, high = heights[key]
    require(low <= hi[1] <= high, "escala")
    return parts, row


class Library:
    """Presupuesto por generación, incluso si el exportador fusiona las copias."""

    def __init__(self, notes: list, root=ROOT):
        self.root = root
        self.notes = notes
        self.remaining = BUDGET
        self.used = {}

    def select(self, model: str, copies: int):
        key = TYPES.get(model)
        if not key or copies <= 0:
            return None
        try:
            parts, row = validate(self.root, key)
        except (OSError, ValueError, TypeError, AttributeError, LookupError, struct.error, OverflowError,
                Image.DecompressionBombError) as exc:
            self.notes.append(f"Modelo {key} inválido ({exc}), se usa el procedural")
            return None
        cost = row["triangles"] * copies
        if cost > self.remaining:
            self.notes.append(f"Modelo {key} fuera de presupuesto ({cost} triángulos), se usa el procedural")
            return None
        self.remaining -= cost
        self.used[model] = {k: row[k] for k in ("source", "license", "author", "sha256", "triangles")}
        material = parts[0][1]
        self.used[model].update(copies=copies, generic=True, normal_loaded=material.normal_image is not None,
                                orm_loaded=material.orm_image is not None)
        return parts


if __name__ == "__main__":
    for key in sorted(set(TYPES.values())):
        _, row = validate(ROOT, key)
        print(key, row["triangles"], row["author"], row["license"], row["source"])
