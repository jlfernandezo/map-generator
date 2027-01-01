"""Escritor mínimo de glTF binario (.glb), sin dependencias externas.

Las mallas se construyen en el sistema local (x este, y norte, z arriba) y se
convierten al de glTF/Godot al exportar: X este, Y arriba, -Z norte. 1 unidad = 1 m.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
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
    alpha_cutoff: float | None = None  # recorte por transparencia (hojas con textura calada)
    normal_image: bytes | None = None  # mapa de normales (convención OpenGL, +Y arriba), JPEG o PNG
    orm_image: bytes | None = None  # oclusión (R), rugosidad (G) y metal (B) en una sola imagen
    emissive: tuple[float, float, float] | None = None  # luz propia (faroles, ventanas encendidas)
    emissive_image: bytes | None = None  # JPEG: dónde y de qué color brilla
    emissive_strength: float = 1.0
    blend: bool = False  # mezcla con lo de abajo según la opacidad por vértice (cuarta columna del color)
    # Mapas glTF originales: se multiplican por los factores, incluso si comparten imagen.
    mr_image: bytes | None = None
    ao_image: bytes | None = None
    texture_info: dict[str, dict] = field(default_factory=dict)
    samplers: dict[str, dict] = field(default_factory=dict)
    opaque: bool = False


class MeshBuilder:
    """Acumula triángulos con posición, normal, UV y color por vértice."""

    def __init__(self):
        self._pos, self._nrm, self._uv, self._col, self._idx = [], [], [], [], []
        self._count = 0
        self._extra: dict[str, list[np.ndarray]] = {}

    def attributes(self):
        return {k: np.concatenate(parts) for k, parts in self._extra.items()}

    def add(self, positions, normals, indices, uvs=None, colors=None, attributes=None) -> None:
        positions = np.asarray(positions, dtype=np.float32).reshape(-1, 3)
        n = len(positions)
        if n == 0:
            return
        normals = np.asarray(normals, dtype=np.float32)
        if normals.ndim == 1:
            normals = np.tile(normals, (n, 1))
        uvs = np.zeros((n, 2), np.float32) if uvs is None else np.asarray(uvs, dtype=np.float32).reshape(n, -1)
        if colors is None:
            colors = np.ones((n, 3), np.float32)
        else:
            colors = np.asarray(colors, dtype=np.float32)
            if colors.ndim == 1:
                colors = np.tile(colors, (n, 1))
        for key, values in (attributes or {}).items():
            self._extra.setdefault(key, []).append(np.asarray(values, dtype=np.float32))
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
    # Copias del mismo modelo: filas (x, y, z, giro en radianes, escala horizontal, escala vertical) y, si la
    # copia sigue la pendiente del suelo, dos columnas más: la pendiente dz/dx y dz/dy bajo ella.
    instances: np.ndarray | None = None
    # Luces (KHR_lights_punctual): dicts con x, y, z, color, intensity, range y, para focos, cone (grados); apuntan hacia abajo.
    lights: list[dict] | None = None
    children: list["Node"] = field(default_factory=list)
    placement: tuple[float, float, float, float] | None = None  # x, y, z y giro (radianes): un nodo propio en vez de copias
    extras: dict | None = None


def instance_rotations(instances: np.ndarray) -> np.ndarray:
    """Matrices de giro (N, 3, 3), con Z arriba, de cada copia: primero el giro, después la inclinación.

    La inclinación lleva el eje vertical del modelo a la normal del suelo, con pendiente (dz/dx, dz/dy)."""
    inst = np.asarray(instances, dtype=np.float64).reshape(-1, max(6, np.shape(instances)[-1] if len(instances) else 6))
    c, s = np.cos(inst[:, 3]), np.sin(inst[:, 3])
    zero, one = np.zeros(len(inst)), np.ones(len(inst))
    yaw = np.stack([np.stack([c, -s, zero], -1), np.stack([s, c, zero], -1), np.stack([zero, zero, one], -1)], 1)
    if inst.shape[1] < 8:
        return yaw
    n = np.stack([-inst[:, 6], -inst[:, 7], one], -1)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    # Rodrigues: giro que lleva (0, 0, 1) a n, en torno a (0, 0, 1) × n.
    k = np.stack([-n[:, 1], n[:, 0], zero], -1)
    sin_a, cos_a = np.linalg.norm(k, axis=1), n[:, 2]
    k = np.divide(k, sin_a[:, None], out=np.zeros_like(k), where=sin_a[:, None] > 1e-12)
    cross = np.zeros((len(inst), 3, 3))
    cross[:, 0, 1], cross[:, 0, 2], cross[:, 1, 0], cross[:, 1, 2], cross[:, 2, 0], cross[:, 2, 1] = -k[:, 2], k[:, 1], k[:, 2], -k[:, 0], -k[:, 1], k[:, 0]
    tilt = np.eye(3)[None] + sin_a[:, None, None] * cross + (1 - cos_a)[:, None, None] * (cross @ cross)
    return tilt @ yaw


def _quaternions(rot: np.ndarray) -> np.ndarray:
    """Cuaterniones (x, y, z, w) de matrices de giro (N, 3, 3)."""
    out = np.zeros((len(rot), 4))
    for i, m in enumerate(rot):
        t = np.trace(m)
        if t > 0:
            r = np.sqrt(1 + t) * 2
            out[i] = [(m[2, 1] - m[1, 2]) / r, (m[0, 2] - m[2, 0]) / r, (m[1, 0] - m[0, 1]) / r, r / 4]
        else:
            a = int(np.argmax(np.diag(m)))
            b, c = (a + 1) % 3, (a + 2) % 3
            r = np.sqrt(1 + m[a, a] - m[b, b] - m[c, c]) * 2
            q = np.zeros(4)
            q[a], q[b], q[c], q[3] = r / 4, (m[b, a] + m[a, b]) / r, (m[c, a] + m[a, c]) / r, (m[c, b] - m[b, c]) / r
            out[i] = q
    return out


GLTF_AXES = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])  # (x, y, z) con Z arriba -> (x, z, -y)


def _transform_frame(normals, attributes, matrix, indices):
    """Normales por la inversa transpuesta, tangentes como vectores y orientación de las caras."""
    nrm = normals @ np.linalg.inv(matrix)
    nrm /= np.maximum(1e-9, np.linalg.norm(nrm, axis=1, keepdims=True))
    mirrored = np.linalg.det(matrix) < 0
    if mirrored:
        indices = indices.reshape(-1, 3)[:, [0, 2, 1]].ravel()
    if "TANGENT" in attributes:
        tangent = attributes["TANGENT"]
        xyz = tangent[:, :3] @ matrix.T
        xyz /= np.maximum(1e-9, np.linalg.norm(xyz, axis=1, keepdims=True))
        attributes = dict(attributes, TANGENT=np.column_stack((xyz, tangent[:, 3] * (-1 if mirrored else 1))))
    return nrm, attributes, indices


def bake_instances(mesh: MeshBuilder, instances: np.ndarray) -> MeshBuilder:
    """Una sola malla con todas las copias, para motores sin instanciado."""
    pos, nrm, uv, col, idx = mesh.arrays()
    out = MeshBuilder()
    inst = np.asarray(instances, dtype=np.float64)
    attrs = mesh.attributes()
    for row, rot in zip(inst, instance_rotations(inst)):
        x, y, z, _, sxy, sz = row[:6]
        matrix = rot * [sxy, sxy, sz]
        normals, extra, indices = _transform_frame(nrm, attrs, matrix, idx)
        out.add(pos @ matrix.T + [x, y, z], normals, indices, uv, col, extra)
    return out


GROUP_SPAN = 150.0  # lado máximo de un grupo de copias, en metros

# Solo familias estáticas. Se compara el primer componente del nombre completo
# para no incluir señales animadas, tráfico, peatones ni sus sombras de contacto.
STATIC_INSTANCE_FAMILIES = frozenset({
    "Trees", "Grass", "Weeds", "TrackWeeds", "TreePits", "TreePitGrates", "TreeStakes",
    "Lamps", "LampBrackets", "SignPoles", "Benches", "BusShelters", "Bollards",
    "WasteBins", "PostBoxes", "DrinkingFountains", "BikeParking", "RoofGear",
})


# Hasta qué distancia vale la pena dibujar cada cosa chica, y si proyecta sombra. Va en los ``extras`` de cada
# nodo (``mapgen_range`` en metros, ``mapgen_shadow``); el complemento de Godot lo pasa a ``visibility_range_end``
# y ``cast_shadow`` al importar. Lo que no está aquí se ve a toda distancia.
VIEW_RANGES = {
    "Grass": (80.0, False),
    "TreePits": (120.0, False),
    "TreePitGrates": (120.0, False),
    "WasteBins": (180.0, True),
    "PostBoxes": (180.0, True),
    "DrinkingFountains": (180.0, True),
    "BikeParking": (180.0, True),
    "Bollards": (150.0, False),
    "Benches": (220.0, True),
    "Details": (350.0, True),
    "Grime": (260.0, False),
    "Trees_shrub": (300.0, True),
    "ParkedCars": (450.0, True),
    "Traffic": (600.0, True),  # vehículos en las pistas (mapgen.vehicles)
    "Pedestrians": (160.0, True),
    "Boats": (700.0, True),
    "RoofGear": (450.0, False),  # lo chico sobre las azoteas (ver mapgen.rooftops)
    "RoofGear_tank": (450.0, True),
    "RoofGear_antenna": (450.0, True),
    "TrackWeeds": (120.0, False),
    "SignalCabinets": (300.0, True),
    "ContactShadows": (600.0, False),  # manchas de oclusión en el suelo (mapgen.occlusion)
    "ContactShadows_Objects": (220.0, False),  # bajo mobiliario y postes; las demás, hasta donde se ve su objeto
    "ContactShadows_Objects_ParkedCars": (450.0, False),
    "ContactShadows_Objects_Traffic": (450.0, False),
    "ContactShadows_Objects_TrafficLights": (220.0, False),
    "ContactShadows_Objects_Pedestrians": (160.0, False),
    "ContactShadows_Objects_Power": (450.0, False),
}


def view_range(name: str) -> dict | None:
    """``extras`` de distancia de dibujo y sombra para un nodo, según el comienzo de su nombre."""
    for prefix in sorted(VIEW_RANGES, key=len, reverse=True):
        if name.startswith(prefix):
            far, shadow = VIEW_RANGES[prefix]
            return {"mapgen_range": far, "mapgen_shadow": shadow}
    return None


def spatial_groups(instances: np.ndarray, size: int, span: float = GROUP_SPAN) -> list[np.ndarray]:
    """Reparte las copias en grupos compactos en el espacio, de a lo más ``size`` cada uno y de no más de
    ``span`` metros de lado.

    Corta por la mitad a lo largo del lado más largo, una y otra vez. Cada grupo queda como una malla (o un
    conjunto de copias) aparte: el motor deja de dibujar los que no se ven o quedan lejos, y sus índices
    caben en 16 bits.
    """
    instances = np.asarray(instances, dtype=np.float64)
    spans = instances[:, :2].max(axis=0) - instances[:, :2].min(axis=0) if len(instances) else np.zeros(2)
    if len(instances) <= 1 or (len(instances) <= max(1, size) and spans.max() <= span):
        return [instances]
    order = np.argsort(instances[:, int(np.argmax(spans))], kind="stable")
    half = len(order) // 2
    return spatial_groups(instances[order[:half]], size, span) + spatial_groups(instances[order[half:]], size, span)


def split_by_tiles(mesh: MeshBuilder, tile: float) -> dict[tuple[int, int], MeshBuilder]:
    """Reparte los triángulos de una malla en baldosas de ``tile`` metros, según dónde cae su centro.

    Los motores limitan cuántas luces alcanzan a una misma malla (8 en los renderizadores livianos de
    Godot): una calle entera en una sola pieza quedaría a oscuras bajo casi todos sus faroles.
    """
    pos, nrm, uv, col, idx = mesh.arrays()
    extra = mesh.attributes()
    tris = idx.reshape(-1, 3)
    centre = pos[tris].mean(axis=1)
    keys = np.floor(centre[:, :2] / tile).astype(np.int64)
    uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    out: dict[tuple[int, int], MeshBuilder] = {}
    for k, key in enumerate(uniq):
        part = tris[inverse == k]
        used, local = np.unique(part, return_inverse=True)
        piece = MeshBuilder()
        piece.add(pos[used], nrm[used], local.reshape(-1), uv[used], col[used], {k: v[used] for k, v in extra.items()})
        out[(int(key[0]), int(key[1]))] = piece
    return out


def split_node(node: Node, tile: float) -> list[Node]:
    """Un nodo por baldosa (``Nombre_x_y``); el sufijo ``-col``, ``-colonly`` u ``-occonly`` se conserva al final."""
    suffix = next((tail for tail in ("-colonly", "-occonly", "-col") if node.name.endswith(tail)), "")
    base = node.name[: len(node.name) - len(suffix)]
    tiles: dict[tuple[int, int], list] = {}
    for mesh, material in node.primitives:
        if mesh.empty:
            continue
        for key, piece in split_by_tiles(mesh, tile).items():
            tiles.setdefault(key, []).append((piece, material))
    if len(tiles) <= 1:
        return [node]
    def tag(k: int) -> str:
        return f"m{-k}" if k < 0 else str(k)  # sin guiones: Godot lee sufijos como -col en los nombres

    return [Node(f"{base}_t{tag(kx)}_{tag(ky)}{suffix}", prims, extras=node.extras) for (kx, ky), prims in sorted(tiles.items())]


def _to_gltf_axes(v: np.ndarray) -> np.ndarray:
    return np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=1).astype(np.float32)


def weld(pos, nrm, uv, col, idx):
    """Une los vértices idénticos (misma posición, normal, UV y color) y descarta los que nadie usa."""
    return weld_attributes(pos, nrm, uv, col, idx, {})[:5]


def weld_attributes(pos, nrm, uv, col, idx, extra):
    """Las costuras de UV secundarias y la orientación tangente también separan vértices."""
    table = np.ascontiguousarray(np.hstack([pos, nrm, uv, col, *extra.values()]).astype(np.float32))
    table[table == 0] = 0.0  # -0.0 y 0.0 son el mismo vértice
    rows = table.view(np.dtype((np.void, table.dtype.itemsize * table.shape[1]))).ravel()
    idx = np.asarray(idx, dtype=np.int64)
    used = np.zeros(len(rows), dtype=bool)
    used[idx] = True
    _, first, inverse = np.unique(rows[used], return_index=True, return_inverse=True)
    # Se conserva el orden original de los vértices: los índices cercanos comprimen y rinden mejor.
    order = np.argsort(first, kind="stable")
    rank = np.empty(len(order), dtype=np.int64)
    rank[order] = np.arange(len(order))
    keep = np.flatnonzero(used)[first[order]]
    remap = np.zeros(len(rows), dtype=np.int64)
    remap[used] = rank[inverse.ravel()]
    return pos[keep], nrm[keep], uv[keep], col[keep], remap[idx].astype(np.uint32), {k: v[keep] for k, v in extra.items()}


def _safe_name(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name)


def write_glb(
    path: str,
    nodes: list[Node],
    materials: list[Material],
    extras: dict | None = None,
    instancing: bool = True,
    compact: bool = True,
    texture_dir: str | None = None,
    texture_uri: str = "",
) -> None:
    """Escribe el .glb. Con ``instancing`` los nodos con copias usan EXT_mesh_gpu_instancing
    (Godot los importa como MultiMesh); sin él, las copias se funden en una sola malla.

    ``compact`` guarda cada dato en el formato más chico que no cambia lo que se ve: vértices repetidos
    unidos, color en un byte por canal, UV en 16 bits si caben en 0–1 e
    índices de 16 bits en las mallas chicas. Solo usa formatos del núcleo de glTF 2.0: Godot 4.5 rechaza
    los archivos que piden KHR_mesh_quantization, así que posiciones y normales siguen en 32 bits.

    Con ``texture_dir`` las imágenes van como archivos sueltos en esa carpeta (``texture_uri`` es la ruta
    relativa desde el .glb): varios .glb pueden compartirlas. Solo se guardan las que el archivo usa.
    """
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

    # Los colores de la flota cambian sin cambiar posiciones, normales ni índices.
    shared_arrays = {}

    def add_accessor(arr: np.ndarray, ctype: int, kind: str, target: int | None, minmax: bool = False, normalized: bool = False) -> int:
        data = arr.tobytes()
        if instancing and len(data) <= 131072:
            key = (ctype, kind, target, minmax, normalized, hashlib.sha256(data).digest())
            if key in shared_arrays:
                return shared_arrays[key]
            shared_arrays[key] = len(accessors)
        acc = {
            "bufferView": add_view(data, target),
            "componentType": ctype,
            "count": int(len(arr)),
            "type": kind,
        }
        if normalized:
            acc["normalized"] = True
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
    used_extensions: set[str] = set()
    image_index: dict[bytes, int] = {}

    texture_index = {}

    def add_texture(mat: Material, data: bytes, name: str, slot: str) -> dict:
        mime = "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"
        key = hashlib.sha1(data).digest()
        if key not in image_index:
            if texture_dir is None:
                images.append({"bufferView": add_view(data), "mimeType": mime, "name": name})
            else:
                # Dos modelos pueden usar el mismo nombre de material para imágenes distintas.
                if mat.texture_info:
                    name += "_" + key.hex()[:12]
                filename = _safe_name(name) + (".png" if mime == "image/png" else ".jpg")
                target = os.path.join(texture_dir, filename)
                if not os.path.isfile(target) or os.path.getsize(target) != len(data):
                    os.makedirs(texture_dir, exist_ok=True)
                    with open(target, "wb") as fh:
                        fh.write(data)
                images.append({"uri": texture_uri + filename, "mimeType": mime, "name": name})
            image_index[key] = len(images) - 1
        sampler = mat.samplers.get(slot, samplers[int(mat.repeat)])
        if sampler not in samplers:
            samplers.append(sampler)
        pair = image_index[key], samplers.index(sampler)
        if pair not in texture_index:
            texture_index[pair] = len(textures)
            textures.append({"source": pair[0], "sampler": pair[1]})
        info = dict(mat.texture_info.get(slot, {}), index=texture_index[pair])
        used_extensions.update(info.get("extensions", {}))
        return info

    material_map: dict[int, int] = {}
    if texture_dir is not None:
        # Archivo de un mapa en partes: solo los materiales que usa, para no arrastrar texturas ajenas.
        wanted: set[int] = set()

        def collect(node: Node) -> None:
            wanted.update(mat for mesh, mat in node.primitives if not mesh.empty)
            for child in node.children:
                collect(child)

        for node in nodes:
            collect(node)
    else:
        wanted = set(range(len(materials)))
    for number, mat in enumerate(materials):
        if number not in wanted:
            continue
        material_map[number] = len(material_map)
        pbr = {
            "baseColorFactor": [float(c) for c in mat.color],
            "roughnessFactor": float(mat.roughness),
            "metallicFactor": float(mat.metallic),
        }
        entry = {"name": mat.name, "pbrMetallicRoughness": pbr, "doubleSided": bool(mat.double_sided)}
        if mat.orm_image is not None and mat.mr_image is None:
            # ORM generado: los valores ya están en la imagen.
            pbr["roughnessFactor"], pbr["metallicFactor"] = 1.0, 1.0
        for target, slot, data, suffix in (
            (pbr, "baseColorTexture", mat.image, ""),
            (pbr, "metallicRoughnessTexture", mat.mr_image or mat.orm_image, "_orm"),
            (entry, "occlusionTexture", mat.ao_image or mat.orm_image, "_ao"),
            (entry, "normalTexture", mat.normal_image, "_normal"),
            (entry, "emissiveTexture", mat.emissive_image, "_emissive"),
        ):
            if data is not None:
                target[slot] = add_texture(mat, data, mat.name + suffix, slot)
        if mat.emissive is not None:
            entry["emissiveFactor"] = [float(c) for c in mat.emissive]
            if mat.emissive_strength != 1.0:
                entry["extensions"] = {"KHR_materials_emissive_strength": {"emissiveStrength": float(mat.emissive_strength)}}
                used_extensions.add("KHR_materials_emissive_strength")
        if mat.alpha_cutoff is not None:
            entry["alphaMode"], entry["alphaCutoff"] = "MASK", float(mat.alpha_cutoff)
        elif mat.blend or (not mat.opaque and mat.color[3] < 1.0):
            entry["alphaMode"] = "BLEND"
        gl_materials.append(entry)

    gl_meshes, gl_nodes = [], []
    roots: list[int] = []
    light_defs: list[dict] = []
    used_instancing = False
    mesh_cache: dict[tuple, int] = {}
    # Los grupos espaciales conservan nombres, límites y transformaciones propios,
    # pero pueden compartir los mismos accesores de geometría en el binario.
    instance_prims: dict[tuple[MeshBuilder, int], dict] = {}

    # Una malla glTF por modelo estático. Godot crea un ArrayMesh
    # por índice, aunque los accesores sean idénticos. Cada sector sigue teniendo
    # su propio MultiMesh, transformaciones, límites y distancia de dibujo.
    static_meshes: dict[tuple, int] = {}

    def emit(node: Node) -> int | None:
        nonlocal used_instancing
        if node.lights:
            # Un nodo padre con una luz hija por farol. En glTF la luz apunta a -Z local: se gira para que mire al suelo.
            children = []
            for number, light in enumerate(node.lights):
                spec = {"type": "spot" if light.get("cone") else "point", "color": [float(c) for c in light["color"]],
                        "intensity": float(light["intensity"]), "range": float(light["range"])}  # fmt: skip
                if light.get("cone"):
                    outer = float(np.radians(light["cone"]))
                    spec["spot"] = {"innerConeAngle": outer * 0.6, "outerConeAngle": outer}
                if spec not in light_defs:
                    light_defs.append(spec)
                position = _to_gltf_axes(np.array([[light["x"], light["y"], light["z"]]], dtype=np.float64))[0]
                child = {"name": f"{node.name}_{number:04d}", "translation": [float(v) for v in position],
                         "extensions": {"KHR_lights_punctual": {"light": light_defs.index(spec)}}}  # fmt: skip
                if light.get("cone"):
                    child["rotation"] = [-0.70710678, 0.0, 0.0, 0.70710678]
                gl_nodes.append(child)
                children.append(len(gl_nodes) - 1)
            gl_nodes.append({"name": node.name, "children": children})
            return len(gl_nodes) - 1
        kids = [index for index in (emit(child) for child in node.children) if index is not None]
        prims = []
        instances = node.instances
        # Varias copias con nodo propio (semáforos) comparten una sola malla.
        shared = tuple((id(mesh), mat) for mesh, mat in node.primitives) if instances is None and node.primitives else None
        if shared in mesh_cache:
            return finish(node, mesh_cache[shared], kids)
        if instances is not None and len(instances) == 0:
            return None
        if instances is not None and (instancing or compact):
            widest = max((len(mesh.arrays()[0]) for mesh, _ in node.primitives if not mesh.empty), default=0)
            groups = spatial_groups(instances, len(instances) if instancing else 65535 // widest) if widest else []
            if len(groups) > 1:
                # Un bosque fundido en una sola malla se dibujaría entero siempre: va en grupos bajo un nodo con el nombre de siempre.
                for number, group in enumerate(groups):
                    kids.append(emit(Node(f"{node.name}_{number:02d}", node.primitives, group, extras=node.extras)))
                return finish(Node(node.name, extras=node.extras), None, kids)
        for mesh, mat_index in node.primitives:
            if mesh.empty:
                continue
            reusable = instances is not None and instancing
            if reusable and (mesh, mat_index) in instance_prims:
                prims.append(instance_prims[mesh, mat_index])
                continue
            if instances is not None and not instancing:
                mesh = bake_instances(mesh, instances)
            pos, nrm, uv, col, idx = mesh.arrays()
            col = np.clip(col, 0.0, 1.0)
            extra = mesh.attributes()
            if compact:
                pos, nrm, uv, col, idx, extra = weld_attributes(pos, nrm, uv, col, idx, extra)
            attributes = {
                "POSITION": add_accessor(_to_gltf_axes(pos), 5126, "VEC3", 34962, minmax=True),
                "NORMAL": add_accessor(_to_gltf_axes(nrm), 5126, "VEC3", 34962),
            }
            # Keep both UV sets together through welding and tile partitioning.
            if uv.shape[1] == 4:
                attributes["TEXCOORD_1"] = add_accessor(uv[:, 2:].astype(np.float32), 5126, "VEC2", 34962)
                uv = uv[:, :2]
            for key, values in extra.items():
                if key == "TANGENT":
                    values = np.column_stack((_to_gltf_axes(values), values[:, 3]))
                attributes[key] = add_accessor(values, 5126, f"VEC{values.shape[1]}", 34962)
            if compact and len(uv) and uv.min() >= 0.0 and uv.max() <= 1.0:
                attributes["TEXCOORD_0"] = add_accessor(np.round(uv * 65535.0).astype(np.uint16), 5123, "VEC2", 34962, normalized=True)
            else:
                attributes["TEXCOORD_0"] = add_accessor(uv.astype(np.float32), 5126, "VEC2", 34962)
            if compact:
                # Cuatro bytes por vértice (el cuarto es la opacidad, entera si la malla no trae la suya): sin relleno y alineado.
                # Va también donde todo es blanco: en Godot una superficie sin color usa otra variante del
                # sombreador y, donde dos capas coinciden en altura, eso basta para que parpadeen entre sí.
                rgba = np.full((len(col), 4), 255, dtype=np.uint8)
                rgba[:, : col.shape[1]] = np.round(col * 255.0)
                attributes["COLOR_0"] = add_accessor(rgba, 5121, "VEC4", 34962, normalized=True)
            else:
                attributes["COLOR_0"] = add_accessor(col.astype(np.float32), 5126, f"VEC{col.shape[1]}", 34962)
            if compact and len(pos) <= 65535:
                indices = add_accessor(idx.astype(np.uint16), 5123, "SCALAR", 34963)
            else:
                indices = add_accessor(idx.astype(np.uint32), 5125, "SCALAR", 34963)
            prims.append({"attributes": attributes, "indices": indices, "material": material_map[mat_index], "mode": 4})
            if reusable:
                instance_prims[mesh, mat_index] = prims[-1]
        if not prims:
            data_only = node.extras and not node.primitives and node.instances is None  # nodo vacío que solo lleva datos
            return finish(node, None, kids) if kids or data_only else None
        key = None
        if instances is not None and instancing:
            family = node.name.partition("_")[0]
            if family in STATIC_INSTANCE_FAMILIES:
                key = (family, tuple(node.primitives))
        if key in static_meshes:
            mesh_index = static_meshes[key]
        else:
            mesh_index = len(gl_meshes)
            gl_meshes.append({"name": node.name, "primitives": prims})
            if key is not None:
                static_meshes[key] = mesh_index
            if shared is not None:
                mesh_cache[shared] = mesh_index
        entry = {"name": node.name, "mesh": mesh_index}
        if instances is not None and instancing:
            inst = np.asarray(instances, dtype=np.float64)
            if inst.shape[1] >= 8:
                rotation = _quaternions(GLTF_AXES[None] @ instance_rotations(inst) @ GLTF_AXES.T[None])
            else:
                half, zeros = inst[:, 3] / 2, np.zeros(len(inst))
                rotation = np.stack([zeros, np.sin(half), zeros, np.cos(half)], axis=1)
            entry["extensions"] = {
                "EXT_mesh_gpu_instancing": {
                    "attributes": {
                        "TRANSLATION": add_accessor(_to_gltf_axes(inst[:, :3]), 5126, "VEC3", None),
                        "ROTATION": add_accessor(rotation.astype(np.float32), 5126, "VEC4", None),
                        "SCALE": add_accessor(np.stack([inst[:, 4], inst[:, 5], inst[:, 4]], axis=1).astype(np.float32), 5126, "VEC3", None),
                    }
                }
            }
            used_instancing = True
        return finish(node, None, kids, entry)

    def finish(node: Node, mesh_index: int | None, kids: list[int], entry: dict | None = None) -> int:
        entry = entry or {"name": node.name}
        if mesh_index is not None or "mesh" in entry:
            seen = view_range(node.name)
            if seen is not None:
                entry.setdefault("extras", {}).update(seen)
        if mesh_index is not None:
            entry["mesh"] = mesh_index
        if kids:
            entry["children"] = kids
        if node.placement is not None:
            x, y, z, yaw = node.placement
            entry["translation"] = [float(v) for v in _to_gltf_axes(np.array([[x, y, z]], dtype=np.float64))[0]]
            entry["rotation"] = [0.0, float(np.sin(yaw / 2)), 0.0, float(np.cos(yaw / 2))]
        if node.extras:
            entry["extras"] = {**entry.get("extras", {}), **node.extras}
        gl_nodes.append(entry)
        return len(gl_nodes) - 1

    for node in nodes:
        index = emit(node)
        if index is not None:
            roots.append(index)


    doc = {
        "asset": {"version": "2.0", "generator": "mapgen"},
        "scene": 0,
        "scenes": [{"name": "Map", "nodes": roots}],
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
    else:
        del doc["samplers"]
    for key in ("meshes", "materials"):
        if not doc[key]:
            del doc[key]  # glTF no admite listas vacías
    if extras:
        doc["scenes"][0]["extras"] = extras
    if used_instancing:
        used_extensions.add("EXT_mesh_gpu_instancing")
    if light_defs:
        doc["extensions"] = {"KHR_lights_punctual": {"lights": light_defs}}
        used_extensions.add("KHR_lights_punctual")
    if used_extensions:
        doc["extensionsUsed"] = sorted(used_extensions)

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
    write_godot_import(path, [m["name"] for m in gl_meshes])


# Follaje hecho de láminas caladas: el LOD automático de Godot (que crea al importar cualquier .glb) las junta
# hasta borrarlas, y de lejos las palmeras quedan en palos. Los suelos que se funden (``Ground_x_y``) son planos: el
# LOD no ve la opacidad por vértice y se come los bordes a pocos metros. Para estas mallas se apaga; el resto lo conserva.
NO_LOD_PREFIXES = ("Trees_", "Grass_", "Shrubs_", "Scrub_", "Ground_")


def godot_import_text(mesh_names: list[str], scene_name: str = "Map") -> str | None:
    """Bloque ``_subresources`` del ``.glb.import`` de Godot que apaga el LOD del follaje y de los suelos que se funden."""
    names = sorted({n for n in mesh_names if n.startswith(NO_LOD_PREFIXES)})
    if not names:
        return None
    rows = ",\n".join(f'"{scene_name}_{n}": {{\n"generate/lods": 2\n}}' for n in names)
    return '_subresources={\n"meshes": {\n' + rows + "\n}\n}"


def write_godot_import(path: str, mesh_names: list[str]) -> None:
    """Deja junto al .glb su ``.import`` de Godot con el LOD del follaje apagado.

    Godot respeta un ``.import`` que ya existe. Si el archivo ya está (con su uid), solo se cambia un
    ``_subresources={}`` vacío; uno con ajustes propios no se toca."""
    block = godot_import_text(mesh_names)
    if block is None:
        return
    target = str(path) + ".import"
    try:
        with open(target, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        text = None
    if text is None:
        text = '[remap]\n\nimporter="scene"\n\n[params]\n\n' + block + "\n"
    elif "_subresources={}" in text:
        text = text.replace("_subresources={}", block, 1)
    else:
        return
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(text)


# ------------------------------------------------------------------- lectura

_COMPONENTS = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _node_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float64).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    m[:3, :3] = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    m[:3, :3] *= np.array(node.get("scale", [1, 1, 1]), dtype=np.float64)
    m[:3, 3] = node.get("translation", [0, 0, 0])
    return m


def load_glb(path: str) -> list[tuple[MeshBuilder, Material]]:
    """Lee un modelo .glb propio (Y arriba, metros) como lista de (malla, material).

    Solo geometría estática con mapas PBR PNG/JPEG incrustados; sin animación ni huesos.
    """
    data = open(path, "rb").read()
    if data[:4] != b"glTF":
        raise ValueError(f"{path} no es un archivo .glb")
    json_len = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20 : 20 + json_len])
    binary = data[20 + json_len + 8 :]

    def view_bytes(index: int) -> bytes:
        view = doc["bufferViews"][index]
        start = view.get("byteOffset", 0)
        return binary[start : start + view["byteLength"]]

    def accessor(index: int) -> np.ndarray:
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        dtype, width = np.dtype(_COMPONENTS[acc["componentType"]]), _WIDTHS[acc["type"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = view.get("byteStride") or dtype.itemsize * width
        rows = np.lib.stride_tricks.as_strided(
            np.frombuffer(binary, dtype=np.uint8, count=stride * (acc["count"] - 1) + dtype.itemsize * width, offset=start),
            shape=(acc["count"], dtype.itemsize * width),
            strides=(stride, 1),
        )
        arr = np.ascontiguousarray(rows).view(dtype).reshape(acc["count"], width).astype(np.float64)
        if acc.get("normalized") and dtype.kind in "ui":
            arr = np.maximum(-1, arr / np.iinfo(dtype).max)
        return arr

    image_cache = {}

    def image_data(index):
        if index not in image_cache:
            image = doc["images"][index]
            if "bufferView" in image:
                data = view_bytes(image["bufferView"])
            elif image.get("uri", "").startswith("data:image/"):
                data = base64.b64decode(image["uri"].split(",", 1)[1])
            else:
                raise ValueError(f"{path}: se requieren imágenes incrustadas en el GLB")
            if not data.startswith((b"\x89PNG", b"\xff\xd8")):
                raise ValueError(f"{path}: se requiere PNG o JPEG")
            image_cache[index] = data
        return image_cache[index]

    def material(index: int | None) -> Material:
        if index is None:
            return Material("Model", metallic=1, roughness=1)
        src = doc["materials"][index]
        pbr = src.get("pbrMetallicRoughness", {})
        mat = Material(
            src.get("name", f"Model_{index}"),
            color=tuple(pbr.get("baseColorFactor", [1, 1, 1, 1])),
            roughness=pbr.get("roughnessFactor", 1.0),
            metallic=pbr.get("metallicFactor", 1.0),
            repeat=True,
            double_sided=src.get("doubleSided", False),
        )
        if src.get("alphaMode") == "MASK":
            mat.alpha_cutoff = src.get("alphaCutoff", 0.5)
        mat.blend = src.get("alphaMode") == "BLEND"
        mat.opaque = src.get("alphaMode", "OPAQUE") == "OPAQUE"
        mat.emissive = tuple(src["emissiveFactor"]) if "emissiveFactor" in src else None
        mat.emissive_strength = src.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1)
        for owner, slot, attr in (
            (pbr, "baseColorTexture", "image"),
            (pbr, "metallicRoughnessTexture", "mr_image"),
            (src, "occlusionTexture", "ao_image"),
            (src, "normalTexture", "normal_image"),
            (src, "emissiveTexture", "emissive_image"),
        ):
            if slot in owner:
                info = dict(owner[slot])
                tex = doc["textures"][info.pop("index")]
                mat.texture_info[slot] = info
                mat.samplers[slot] = doc["samplers"][tex["sampler"]] if "sampler" in tex else {}
                setattr(mat, attr, image_data(tex["source"]))
        # Exponer también el ORM empaquetado sin duplicar bytes. Los campos glTF
        # originales mantienen sus factores y sus propios parámetros de muestreo.
        if mat.mr_image is not None and mat.mr_image is mat.ao_image:
            mat.orm_image = mat.mr_image
        if mat.image and mat.image.startswith(b"\x89PNG"):
            mat.image_mime = "image/png"
        return mat

    out = {}

    def visit(node_index: int, parent: np.ndarray) -> None:
        node = doc["nodes"][node_index]
        world = parent @ _node_matrix(node)
        if "mesh" in node:
            for prim in doc["meshes"][node["mesh"]]["primitives"]:
                if prim.get("mode", 4) != 4 or "POSITION" not in prim["attributes"]:
                    continue
                pos = accessor(prim["attributes"]["POSITION"])
                count = len(pos)
                attrs = prim["attributes"]
                uv = accessor(attrs["TEXCOORD_0"]) if "TEXCOORD_0" in attrs else None
                col = accessor(attrs["COLOR_0"]) if "COLOR_0" in attrs else None
                if col is not None and col.shape[1] == 4 and np.all(col[:, 3] == 1):
                    col = col[:, :3]
                idx = accessor(prim["indices"]).astype(np.uint32).ravel() if "indices" in prim else np.arange(count, dtype=np.uint32)
                extra = {k: accessor(v) for k, v in attrs.items() if k == "TANGENT" or (k.startswith("TEXCOORD_") and k != "TEXCOORD_0")}
                if "NORMAL" in attrs:
                    nrm = accessor(attrs["NORMAL"])
                else:
                    # glTF sin normales usa caras planas. Duplicar las esquinas también en las UV y el color.
                    pos = pos[idx]
                    uv = uv[idx] if uv is not None else None
                    col = col[idx] if col is not None else None
                    extra = {k: v[idx] for k, v in extra.items() if k != "TANGENT"}
                    idx = np.arange(len(pos), dtype=np.uint32)
                    a, b, c = pos[::3], pos[1::3], pos[2::3]
                    nrm = np.repeat(np.cross(b - a, c - a), 3, axis=0)
                pos = pos @ world[:3, :3].T + world[:3, 3]
                local = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
                nrm, extra, idx = _transform_frame(nrm, extra, local @ world[:3, :3], idx)
                key = prim.get("material"), tuple(sorted(extra)), col.shape[1] if col is not None else 3
                out.setdefault(key, MeshBuilder()).add(pos @ local.T, nrm, idx, uv, col, extra)
        for child in node.get("children", []):
            visit(child, world)

    scene = doc["scenes"][doc.get("scene", 0)]
    for root in scene.get("nodes", []):
        visit(root, np.eye(4))
    return [(mesh, material(index)) for (index, _, _), mesh in out.items() if not mesh.empty]
