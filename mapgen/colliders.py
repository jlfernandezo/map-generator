"""Colisiones simples para lo que se repite: un auto, un árbol o un farol son una caja, no su malla.

El terreno, los edificios y las calles ya chocan con su malla exacta (sufijo ``-col``). Los objetos copiados
(árboles, faroles, bancas, autos, botes…) no la llevaban: el jugador los atravesaba. Aquí cada copia aporta
una caja (para los árboles y los postes, solo el tronco o el poste) a un único nodo ``PropColliders-colonly``,
que Godot convierte al importar en un cuerpo estático sin malla visible.
"""

from __future__ import annotations

import numpy as np

from .gltf import MeshBuilder, Node

# prefijo del nodo -> forma: "box" (la caja del modelo), "trunk" (el tronco), "pole" (un poste) o "footing" (la base de
# una torre: lo que ocupan sus patas, hasta FOOTING_HEIGHT; las crucetas quedan arriba, fuera del alcance) o "car" (dos
# cajas: la carrocería hasta BELT del alto y la cabina, que se mide en la malla sobre esa altura)
SHAPES = {
    "Trees_broadleaf": "trunk",
    "Trees_conifer": "trunk",
    "Trees_palm": "trunk",
    "Trees_cypress": "trunk",
    "Trees_acacia": "trunk",
    "Lamps": "pole",
    "TrafficLights": "pole",
    "Benches": "box",
    "Hydrant": "box",
    "Planter": "box",
    "WasteBins": "box",
    "PostBoxes": "box",
    "DrinkingFountains": "box",
    "BikeParking": "box",
    "Bollards": "box",
    "BusShelters": "box",
    "ParkedCars": "car",
    "Boats": "box",
    "Ships": "box",
    "PowerTowers": "footing",
    "PowerPoles": "pole",
}
FOOTING_HEIGHT = 6.0
BELT = 0.55
TRUNK_HEIGHT = 3.0  # lo que choca de un árbol: el tronco hasta donde alcanza una persona o un auto
POLE = 0.22
NAME = "PropColliders-colonly"


def _shape_of(name: str) -> str | None:
    best = None
    for prefix, shape in SHAPES.items():
        if name.startswith(prefix) and (best is None or len(prefix) > len(best[0])):
            best = (prefix, shape)
    return best[1] if best else None


def _local_box(node: Node) -> np.ndarray | None:
    """(mín, máx) del modelo, en sus propios ejes."""
    lows, highs = [], []
    for mesh, _ in node.primitives:
        if mesh.empty:
            continue
        pos = mesh.arrays()[0]
        lows.append(pos.min(axis=0))
        highs.append(pos.max(axis=0))
    if not lows:
        return None
    return np.array([np.min(lows, axis=0), np.max(highs, axis=0)], dtype=np.float64)


def _walk(nodes: list[Node]):
    for node in nodes:
        yield node
        if node.children:
            yield from _walk(node.children)


def boxes(nodes: list[Node]) -> np.ndarray:
    """Cajas (N, 7): x, y, z (base), giro, medio largo, medio ancho y alto."""
    out = []
    for node in _walk(nodes):
        instances = node.instances
        if node.placement is not None and (node.extras or {}).get("mapgen_vessel") and node.name.endswith("_near"):
            instances = [[*node.placement, 1., 1.]]
        if instances is None or not len(instances):
            continue
        shape = _shape_of(node.name)
        if shape is None:
            continue
        local = _local_box(node)
        if local is None:
            continue
        (x0, y0, z0), (x1, y1, z1) = local
        rows = np.asarray(instances, dtype=np.float64)
        sxy, sz = rows[:, 4], rows[:, 5]
        if shape == "car":
            pos = np.vstack([m.arrays()[0] for m, _ in node.primitives if not m.empty])
            belt = z0 + (z1 - z0) * BELT
            top = pos[pos[:, 2] >= belt]
            (cx0, cy0), (cx1, cy1) = (top[:, :2].min(axis=0), top[:, :2].max(axis=0)) if len(top) else ((x0, y0), (x1, y1))
            yaw = rows[:, 3]
            c, s = np.cos(yaw), np.sin(yaw)
            for (bx0, by0, bx1, by1, bz0, bz1) in ((x0, y0, x1, y1, z0, belt), (cx0, cy0, cx1, cy1, belt, z1)):
                mx, my = (bx0 + bx1) / 2 * sxy, (by0 + by1) / 2 * sxy
                out.append(np.column_stack([rows[:, 0] + c * mx - s * my, rows[:, 1] + s * mx + c * my, rows[:, 2] + bz0 * sz, yaw,
                                            (bx1 - bx0) / 2 * sxy, (by1 - by0) / 2 * sxy, (bz1 - bz0) * sz]))  # fmt: skip
            continue
        if shape == "footing":
            low = np.vstack([m.arrays()[0] for m, _ in node.primitives if not m.empty])
            low = low[low[:, 2] <= z0 + 1.0]
            (fx0, fy0), (fx1, fy1) = low[:, :2].min(axis=0), low[:, :2].max(axis=0)
            half_l, half_w = (fx1 - fx0) / 2 * sxy, (fy1 - fy0) / 2 * sxy
            height = np.minimum((z1 - z0) * sz, FOOTING_HEIGHT)
            cx, cy = (fx0 + fx1) / 2 * sxy, (fy0 + fy1) / 2 * sxy
        elif shape == "box":
            half_l, half_w, height = (x1 - x0) / 2 * sxy, (y1 - y0) / 2 * sxy, (z1 - z0) * sz
            cx, cy = (x0 + x1) / 2 * sxy, (y0 + y1) / 2 * sxy
        else:
            tall = (z1 - z0) * sz
            if shape == "trunk":
                half = np.maximum(0.12, 0.025 * tall)  # como ``props.TRUNK_RATIO``, con algo de margen
                height = np.minimum(tall, TRUNK_HEIGHT)
            else:
                half = np.full(len(rows), POLE / 2)
                height = tall
            half_l = half_w = half
            cx = cy = np.zeros(len(rows))
        yaw = rows[:, 3]
        c, s = np.cos(yaw), np.sin(yaw)
        x = rows[:, 0] + c * cx - s * cy
        y = rows[:, 1] + s * cx + c * cy
        z = rows[:, 2] + (z0 * sz if shape in ("box", "footing") else 0.0)
        keep = (half_l > 0.02) & (half_w > 0.02) & (height > 0.05)
        out.append(np.column_stack([x, y, z, yaw, half_l, half_w, height])[keep])
    return np.vstack(out) if out else np.zeros((0, 7))


def mesh(rows: np.ndarray) -> MeshBuilder:
    """Una malla con una caja cerrada por fila (para la colisión: sin UV ni color que importe)."""
    out = MeshBuilder()
    if not len(rows):
        return out
    corners = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], dtype=np.float64)
    faces = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
                      [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]])  # fmt: skip
    n = len(rows)
    local = corners[None, :, :] * np.stack([rows[:, 4], rows[:, 5], rows[:, 6]], axis=1)[:, None, :]
    c, s = np.cos(rows[:, 3])[:, None], np.sin(rows[:, 3])[:, None]
    px = rows[:, 0:1] + c * local[:, :, 0] - s * local[:, :, 1]
    py = rows[:, 1:2] + s * local[:, :, 0] + c * local[:, :, 1]
    pz = rows[:, 2:3] + local[:, :, 2]
    pos = np.stack([px, py, pz], axis=-1).reshape(-1, 3)
    idx = (faces[None, :, :] + (np.arange(n) * 8)[:, None, None]).reshape(-1)
    out.add(pos, np.array([0.0, 0.0, 1.0]), idx)
    return out


def node(nodes: list[Node], material: int) -> Node | None:
    rows = boxes(nodes)
    if not len(rows):
        return None
    return Node(NAME, [(mesh(rows), material)])
