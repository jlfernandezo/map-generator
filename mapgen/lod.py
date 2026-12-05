"""Modelos más livianos: simplificación de mallas para las copias fundidas y para la vista lejana."""

from __future__ import annotations

import heapq

import numpy as np

from .gltf import MeshBuilder, Node, weld

MIN_RATIO = 0.25  # nunca se quita más que esto: bajo ese punto un árbol deja de parecer árbol
MAX_TRIANGLES = 40000  # los modelos más pesados no se simplifican (el método es exacto pero lento)


def simplify(mesh: MeshBuilder, ratio: float) -> MeshBuilder:
    """Devuelve la malla con cerca de ``ratio`` de sus triángulos, colapsando las aristas que menos cambian la forma.

    Cada vértice que queda conserva su posición, normal, UV y color: no se inventan datos. Los bordes
    abiertos y las costuras (donde cambian UV, normal o color) no se tocan, así que no se abren grietas;
    por eso un modelo de caras sueltas casi no baja.
    """
    if mesh.empty or ratio >= 0.999 or mesh.triangle_count > MAX_TRIANGLES:
        return mesh
    pos, nrm, uv, col, idx = weld(*mesh.arrays())
    points = pos.astype(np.float64)
    tris = [tuple(int(v) for v in t) for t in idx.reshape(-1, 3)]
    target = max(4, int(round(len(tris) * ratio)))
    alive = [True] * len(tris)
    around: list[set[int]] = [set() for _ in range(len(points))]  # triángulos que tocan cada vértice
    for t, tri in enumerate(tris):
        for v in tri:
            around[v].add(t)

    # Una arista usada por un solo triángulo es borde: sus dos vértices quedan fijos.
    edge_use: dict[tuple[int, int], int] = {}
    for a, b, c in tris:
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            edge_use[key] = edge_use.get(key, 0) + 1
    locked = np.zeros(len(points), dtype=bool)
    for (u, v), count in edge_use.items():
        if count != 2:
            locked[u] = locked[v] = True

    def normal_of(a, b, c):
        return np.cross(points[b] - points[a], points[c] - points[a])

    # Cuádrica de cada vértice: suma de los planos de sus triángulos, pesados por área.
    quadrics = np.zeros((len(points), 4, 4))
    for a, b, c in tris:
        n = normal_of(a, b, c)
        area = float(np.linalg.norm(n))
        if area < 1e-12:
            continue
        n = n / area
        plane = np.append(n, -float(n @ points[a]))
        q = np.outer(plane, plane) * area
        quadrics[a] += q
        quadrics[b] += q
        quadrics[c] += q

    stamp = [0] * len(points)
    heap: list[tuple[float, int, int, int, int]] = []

    def push(u: int, v: int) -> None:
        if locked[u]:
            return
        p = np.append(points[v], 1.0)
        heapq.heappush(heap, (float(p @ (quadrics[u] + quadrics[v]) @ p), u, v, stamp[u], stamp[v]))

    def neighbours(u: int) -> set[int]:
        return {v for t in around[u] for v in tris[t] if v != u}

    for u in range(len(points)):
        for v in neighbours(u):
            push(u, v)

    count = len(tris)
    while heap and count > target:
        _, u, v, su, sv = heapq.heappop(heap)
        if su != stamp[u] or sv != stamp[v] or not around[u]:
            continue
        shared = around[u] & around[v]
        moved = around[u] - shared
        # Un colapso válido en una superficie cerrada quita dos triángulos y no da vuelta a ninguno.
        if len(shared) != 2 or len(neighbours(u) & neighbours(v)) != 2:
            continue
        flips = False
        for t in moved:
            before = normal_of(*tris[t])
            after = normal_of(*(v if w == u else w for w in tris[t]))
            if before @ after <= 0.2 * np.linalg.norm(before) * np.linalg.norm(after):
                flips = True
                break
        if flips:
            continue
        for t in shared:
            alive[t] = False
            for w in tris[t]:
                around[w].discard(t)
        for t in moved:
            tris[t] = tuple(v if w == u else w for w in tris[t])
            around[v].add(t)
        around[u] = set()
        count -= len(shared)
        quadrics[v] += quadrics[u]
        stamp[v] += 1
        ring = neighbours(v)
        for w in ring:
            stamp[w] += 1
        for w in ring:
            push(v, w)
            push(w, v)
            for x in neighbours(w):
                if x != v:
                    push(w, x)

    out = MeshBuilder()
    kept = np.array([tri for tri, ok in zip(tris, alive) if ok], dtype=np.int64)
    used, local = np.unique(kept, return_inverse=True)
    out.add(pos[used], nrm[used], local.reshape(-1), uv[used], col[used])
    return out


def lighten_copies(nodes: list[Node], budget: int) -> dict:
    """Aliviana los modelos que se repiten muchas veces hasta que todas las copias sumen cerca de ``budget`` triángulos.

    Fundidas en una malla, 6.000 copias de un árbol de 600 triángulos pesan decenas de MB. Solo se tocan
    los grupos grandes (un bosque): unos pocos faroles o bancas quedan como están. Devuelve el total
    de triángulos antes y después.
    """
    groups = [node for node in nodes if node.instances is not None and len(node.instances) and node.primitives]
    weight = {id(node): len(node.instances) * sum(mesh.triangle_count for mesh, _ in node.primitives) for node in groups}
    total = sum(weight.values())
    result = {"before": total, "after": total, "ratio": 1.0}
    if budget <= 0 or total <= budget:
        return result
    heavy = [node for node in groups if weight[id(node)] > budget / 20]
    rest = total - sum(weight[id(node)] for node in heavy)
    ratio = max(MIN_RATIO, (budget - rest) / max(1, total - rest))
    for node in heavy:
        node.primitives = [(simplify(mesh, ratio), mat) for mesh, mat in node.primitives]
    after = sum(len(node.instances) * sum(mesh.triangle_count for mesh, _ in node.primitives) for node in groups)
    return {"before": total, "after": after, "ratio": round(ratio, 3)}
