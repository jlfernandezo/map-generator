"""Biblioteca local, estática y verificable. Los nombres son tipos, no identificaciones."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image

from .gltf import MeshBuilder, Node, load_glb, spatial_groups

ROOT = Path(__file__).with_name("assets")
# Claves de model_prims. Las luminarias ya fueron clasificadas por entorno en luminaires.
TYPES = {"bench": "bench", "waste_bin": "waste_bin", "lamp_heritage": "lamp_heritage",
         "lamp_park": "lamp_heritage", "shrub": "shrub", "shrub_2": "shrub_2", "shrub_3": "shrub_3",
         "bench_simple": "bench_simple", "hydrant": "hydrant", "hydrant_aged": "hydrant_aged",
         "planter": "planter", "planter_long": "planter_long"}
MAX_BYTES = 512 * 1024
MAX_TRIANGLES = 2000
BUDGET = 120_000
FAR_BUDGET = 14_000
# Tres mapas RGBA8 de 512 y albedo de 64, incluidas las mipmaps.
TEXTURE_BYTES = (3 * 512**2 + 64**2) * 4 * 4 // 3
TEXTURE_BUDGET = 32 * 1024**2
# Diámetro máximo por eje del sector, distancia de cambio y de descarte.
PROFILES = {"lamp": (26, 42, 260), "bench": (18, 28, 165), "shrub": (16, 24, 115)}
SMALL = (16, 24, 120)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(root: Path, key: str, far=False):
    """Perfil GLB v2. El LOD lejano comparte pivote y límites y usa solo albedo."""
    require(key in TYPES.values(), "tipo desconocido")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    require(manifest["version"] == 2 and manifest["license_url"] == "https://polyhaven.com/license", "versión o licencia")
    row = manifest["models"][key]
    require(row["license"] == "CC0-1.0" and row["source"].startswith("https://polyhaven.com/a/")
            and row["author"].strip(), "procedencia")
    require(row["unit"] == "m" and row["pivot"] == "base_center" and row["scale"] == 1
            and row["lod"]["texture"] == 64 and row["uv"] == "TEXCOORD_0", "convención de importación")
    spec = row["lod"] if far else row
    path = root / (key + ("_far.glb" if far else ".glb"))
    require(path.stat().st_size <= MAX_BYTES, "peso")
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == spec["sha256"], "SHA-256")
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
    maps = [pbr["baseColorTexture"]]
    if not far:
        maps.extend([mat["normalTexture"], pbr["metallicRoughnessTexture"]])
        require(mat["occlusionTexture"]["index"] == maps[2]["index"], "ORM")
    views = [doc["images"][doc["textures"][tex["index"]]["source"]]["bufferView"] for tex in maps]
    require(len(set(views)) == len(maps) == len(doc["images"]), "mapas PBR")
    for index in views:
        view = doc["bufferViews"][index]
        start = 28 + length + view.get("byteOffset", 0)
        with Image.open(io.BytesIO(data[start:start + view["byteLength"]])) as image:
            require(image.format == ("PNG" if far and key.startswith("shrub") else "JPEG") and image.size == ((64, 64) if far else (512, 512)), "textura")
            image.load()
            if not far and index == views[2]:
                require(image.mode == "RGB" and np.mean(np.asarray(image)[:, :, 0]) > 10, "oclusión vacía")

    parts = load_glb(str(path))
    (mesh, material), = parts
    pos, normal, uv, _, indices = mesh.arrays()
    require(material.image and mesh.triangle_count == spec["triangles"]
            and 0 < mesh.triangle_count <= (160 if far else MAX_TRIANGLES)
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
    heights = {"bench": (.4, 1.2), "lamp": (3, 5), "shrub": (.2, 2), "waste": (.5, 1.2),
               "hydrant": (.4, 1.2), "planter": (.25, .8)}
    low, high = heights[key.split("_")[0]]
    require(low <= hi[1] <= high, "escala")
    return parts, row


class Library:
    """Presupuesto por generación, incluso si el exportador fusiona las copias."""

    def __init__(self, notes: list, root=ROOT):
        self.root = root
        self.notes = notes
        self.remaining = BUDGET
        self.used = {}
        self.far_remaining = FAR_BUDGET
        self.texture_remaining = TEXTURE_BUDGET
        self.textures = set()
        self.far = {}
        self.pairs = {}

    def budget(self):
        return {"near_triangles": BUDGET - self.remaining, "far_triangles": FAR_BUDGET - self.far_remaining,
                "texture_bytes_estimate": TEXTURE_BUDGET - self.texture_remaining,
                "max_near": BUDGET, "max_far": FAR_BUDGET, "max_texture_bytes": TEXTURE_BUDGET}

    def select(self, model: str, copies: int):
        key = TYPES.get(model)
        if not key or copies <= 0:
            return None
        try:
            parts, row = validate(self.root, key)
            far, _ = validate(self.root, key, far=True)
        except (OSError, ValueError, TypeError, AttributeError, LookupError, struct.error, OverflowError,
                Image.DecompressionBombError) as exc:
            self.notes.append(f"Modelo {key} inválido ({exc}), se usa el procedural")
            return None
        cost = row["triangles"] * copies
        low_cost = row["lod"]["triangles"] * copies
        texture_cost = 0 if key in self.textures else TEXTURE_BYTES
        if cost > self.remaining or low_cost > self.far_remaining or texture_cost > self.texture_remaining:
            self.notes.append(f"Modelo {key} fuera de presupuesto ({cost} triángulos), se usa el procedural")
            return None
        self.remaining -= cost
        self.far_remaining -= low_cost
        self.texture_remaining -= texture_cost
        self.textures.add(key)
        self.far[model] = far[0]
        self.used[model] = {k: row[k] for k in ("source", "license", "author", "sha256", "triangles")}
        material = parts[0][1]
        self.used[model].update(copies=copies, generic=True, normal_loaded=material.normal_image is not None,
                                orm_loaded=material.orm_image is not None or (
                                    getattr(material, "ao_image", None) is not None and getattr(material, "mr_image", None) is not None),
                                far_triangles=row["lod"]["triangles"], far_sha256=row["lod"]["sha256"])
        return parts

    def bind(self, model, near_index, materials, scale):
        mesh, mat = self.far.pop(model)
        if scale != 1.0:
            pos, normal, uv, colour, indices = mesh.arrays()
            mesh = MeshBuilder()
            mesh.add(pos * scale, normal, indices, uv, colour)
        mat.name = model + "_far"
        self.pairs[near_index] = (model, [(mesh, len(materials))])
        materials.append(mat)

    def levels(self, nodes, instancing):
        """Parejas tras las colisiones. Mismas poses, centro y distancia de cambio."""
        for node in nodes:
            if node.instances is None or not len(node.instances) or len(node.primitives) != 1 or node.primitives[0][1] not in self.pairs:
                yield node
                continue
            model, far = self.pairs[node.primitives[0][1]]
            span, switch, end = PROFILES.get(model.split("_")[0], SMALL)
            limit = len(node.instances) if instancing else 65535 // len(node.primitives[0][0].arrays()[0])
            groups = spatial_groups(node.instances, limit, span)
            self.used[model].update(sectors=len(groups), switch_m=switch, end_m=end, span_m=span)
            for number, copies in enumerate(groups):
                name = f"{node.name}_{number:03d}"
                common = {"mapgen_margin": 0, "mapgen_prop": model}
                yield Node(name + "_near", node.primitives, copies, extras={**common, "mapgen_range": switch})
                yield Node(name + "_far", far, copies, extras={**common, "mapgen_range_begin": switch,
                           "mapgen_range": end, "mapgen_shadow": False})


if __name__ == "__main__":
    for key in sorted(set(TYPES.values())):
        _, row = validate(ROOT, key)
        validate(ROOT, key, far=True)
        print(key, row["triangles"], row["author"], row["license"], row["source"])
