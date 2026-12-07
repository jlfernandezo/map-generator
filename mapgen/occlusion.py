"""Oclusión ambiental horneada: lo que quita el aspecto de maqueta sin pedirle nada al motor.

Todo sale de la geometría en planta (contornos y alturas de los edificios, puntos de los árboles, ejes de
los puentes); no hay trazado de rayos 3D y el resultado es el mismo en cada corrida.

* **Muros** (color por vértice, que se *multiplica* por el color de fachada que ya trae el vértice):
  - la base se oscurece junto al suelo, de lleno a 0 m y nada a ``wall_height`` (1,5 m);
  - un muro con otro volumen enfrente o al lado (rincón interior, pasaje angosto, torre sobre un zócalo)
    pierde cielo: se mira el horizonte en cinco direcciones sobre una grilla de alturas de los edificios;
  - bajo el alero de un techo inclinado queda una franja más oscura.
  Los muros vienen como un rectángulo de base a cornisa: se parten en franjas (piso, 0,5 m, 1,5 m y bajo el
  alero) y, solo donde la oclusión cambia a lo largo del muro, en columnas.
* **Suelo**: una franja negra semitransparente pegada al suelo alrededor de cada edificio (halo de contacto),
  una mancha difusa bajo cada árbol y una sombra a lo largo de los puentes y viaductos altos. Van en una
  malla aparte (``ContactShadows``) con una textura de caída radial, así no dependen de lo fina que sea la
  malla del terreno o de las calles; no proyectan sombra y se dejan de dibujar de lejos.

La intensidad de cada parte se ajusta en ``rules["ambient_occlusion"]`` y ``enabled: false`` lo apaga entero.
"""

from __future__ import annotations

import io

import numpy as np
import shapely
from PIL import Image
from shapely.geometry.polygon import orient

from .gltf import MeshBuilder, Node

DEFAULTS = {
    "enabled": True,
    "walls": 0.4,  # cuánto se oscurece la base del muro a ras de suelo (0 = nada, 1 = negro)
    "wall_height": 1.5,  # metros de muro que alcanza el oscurecimiento de la base
    "corners": 0.45,  # rincones y muros con otro volumen enfrente
    "eaves": 0.18,  # franja bajo el alero de los techos inclinados
    "ground": 0.5,  # halo de contacto en el suelo junto a los edificios
    "halo_width": [0.8, 2.4],  # ancho del halo (m): crece con la altura del edificio entre estos límites
    "trees": 0.35,  # mancha bajo los árboles
    "bridges": 0.45,  # sombra bajo puentes y viaductos
}

FLOOR = 0.6  # el factor de un vértice nunca baja de esto (los efectos se multiplican)
LIFT = 0.04  # altura de las manchas sobre el suelo
COLUMN_STEP = 2.0  # metros entre columnas candidatas al partir un muro
COLUMN_TOL = 0.035  # una columna queda si sin ella el factor se equivoca más que esto
EAVE_BAND = 0.8  # metros bajo el alero que quedan en penumbra
HALO_MID = 0.4  # fila intermedia del halo, en fracción de su ancho
PROBES = 4  # puntos del suelo que mira cada vértice de una mancha
DIRS = np.radians([-60.0, -30.0, 0.0, 30.0, 60.0])
DISTS = np.array([1.0, 2.0, 3.5, 6.0, 10.0])


def settings(rules: dict) -> dict:
    return {**DEFAULTS, **(rules.get("ambient_occlusion") or {})}


def falloff_texture(size: int = 64) -> bytes:
    """PNG negro cuyo alfa cae del centro (opaco) al borde del círculo inscrito (transparente), en curva suave."""
    r = np.hypot(*np.meshgrid(np.linspace(-1, 1, size), np.linspace(-1, 1, size)))
    fall = np.clip(1.0 - r, 0.0, 1.0) ** 2
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    rgba[..., 3] = np.round(fall * 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgba).save(buf, format="PNG")
    return buf.getvalue()


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


class BuildingGrid:
    """Grilla de alturas absolutas de los techos y de qué edificio ocupa cada celda (el más alto)."""

    def __init__(self, footprints: list, tops: list, pitched: list, bounds, cell: float | None = None):
        x0, y0, x1, y1 = bounds
        side = max(x1 - x0, y1 - y0)
        self.cell = float(cell or max(0.5, side / 3000.0))
        self.x0, self.y0 = x0, y0
        self.nx = int(np.ceil((x1 - x0) / self.cell)) + 1
        self.ny = int(np.ceil((y1 - y0) / self.cell)) + 1
        self.top = np.full((self.ny, self.nx), -1e4, dtype=np.float32)
        self.idx = np.full((self.ny, self.nx), -1, dtype=np.int32)
        self.pitched = np.asarray(list(pitched) + [False], dtype=bool)  # el último: «ningún edificio» (-1)
        c = self.cell
        for number, (poly, top) in enumerate(zip(footprints, tops)):
            bx0, by0, bx1, by1 = poly.bounds
            i0, i1 = max(0, int((bx0 - x0) / c)), min(self.nx - 1, int((bx1 - x0) / c) + 1)
            j0, j1 = max(0, int((by0 - y0) / c)), min(self.ny - 1, int((by1 - y0) / c) + 1)
            if i1 < i0 or j1 < j0:
                continue
            gx, gy = np.meshgrid(x0 + np.arange(i0, i1 + 1) * c, y0 + np.arange(j0, j1 + 1) * c)
            inside = shapely.contains_xy(poly, gx, gy)
            view_top, view_idx = self.top[j0 : j1 + 1, i0 : i1 + 1], self.idx[j0 : j1 + 1, i0 : i1 + 1]
            take = inside & (top >= view_top)
            view_top[take] = top
            view_idx[take] = number

    def _cells(self, x, y):
        i = np.clip(np.round((np.asarray(x) - self.x0) / self.cell).astype(np.int64), 0, self.nx - 1)
        j = np.clip(np.round((np.asarray(y) - self.y0) / self.cell).astype(np.int64), 0, self.ny - 1)
        return j, i

    def sample(self, x, y):
        j, i = self._cells(x, y)
        return self.top[j, i], self.idx[j, i]


def wall_factor(grid: BuildingGrid, ground, xy, z, normal, cfg: dict, top_gap=None) -> np.ndarray:
    """Factor (0..1) que multiplica el color de vértices de muro en ``xy``/``z`` con normal horizontal ``normal``.

    ``ground(x, y)`` da la altura del terreno; ``top_gap`` los metros hasta el alero del muro (NaN: no se sabe)."""
    xy, z, n = np.asarray(xy, np.float64), np.asarray(z, np.float64), np.asarray(normal, np.float64)
    if not len(xy):
        return np.ones(0, np.float32)
    # De qué edificio es el muro: la celda justo detrás. En una esquina esa celda cae en el borde de la planta,
    # así que se prueba también corrida a cada lado a lo largo del muro.
    own = np.full(len(xy), -1, dtype=np.int32)
    for side in (0.0, 0.6, -0.6):
        _, found = grid.sample(xy[:, 0] - n[:, 0] * 0.6 - n[:, 1] * side, xy[:, 1] - n[:, 1] * 0.6 + n[:, 0] * side)
        own = np.where(own < 0, found, own)
    out_top, out_id = grid.sample(xy[:, 0] + n[:, 0] * 0.6, xy[:, 1] + n[:, 1] * 0.6)
    floor = ground(xy[:, 0], xy[:, 1])
    # Sobre un volumen vecino más bajo (torre sobre zócalo, muro que asoma sobre el techo de al lado) su techo es el piso.
    lower = (out_id >= 0) & (out_id != own) & (out_top < z + 0.05)
    floor = np.where(lower, np.maximum(floor, out_top), floor)
    base = 1.0 - float(cfg["walls"]) * (1.0 - _smooth((z - floor) / max(0.1, float(cfg["wall_height"]))))
    # Horizonte en cinco direcciones hacia afuera del muro: cuánto cielo tapan los otros volúmenes.
    cos, sin = np.cos(DIRS), np.sin(DIRS)
    dx = n[:, None, 0] * cos[None] - n[:, None, 1] * sin[None]  # normal girada en cada ángulo
    dy = n[:, None, 0] * sin[None] + n[:, None, 1] * cos[None]
    px = xy[:, None, None, 0] + n[:, None, None, 0] * 0.3 + dx[..., None] * DISTS
    py = xy[:, None, None, 1] + n[:, None, None, 1] * 0.3 + dy[..., None] * DISTS
    tops, ids = grid.sample(px, py)
    rise = np.where(ids == own[:, None, None], -1.0, (tops - z[:, None, None]) / DISTS)
    horizon = np.clip(rise.max(axis=2), 0.0, None)
    blocked = horizon / np.sqrt(1.0 + horizon**2)  # seno del ángulo del horizonte
    occl = (blocked * cos).sum(axis=1) / cos.sum()
    corner = 1.0 - float(cfg["corners"]) * occl
    eave = np.ones(len(z))
    if top_gap is not None:
        gap = np.asarray(top_gap, np.float64)
        shade = np.isfinite(gap) & grid.pitched[own]
        eave[shade] = 1.0 - float(cfg["eaves"]) * np.clip(1.0 - gap[shade] / EAVE_BAND, 0.0, 1.0)
    return np.clip(base * corner * eave, FLOOR, 1.0).astype(np.float32)


def _simplify(values: np.ndarray, tol: float) -> list[int]:
    """Índices de columnas que bastan para que la interpolación lineal no se aleje más de ``tol`` (Douglas-Peucker)."""
    n = values.shape[0]
    keep = {0, n - 1}
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        t = (np.arange(a + 1, b) - a) / (b - a)
        guess = values[a][None] * (1 - t[:, None]) + values[b][None] * t[:, None]
        err = np.abs(values[a + 1 : b] - guess).max(axis=1)
        k = int(err.argmax())
        if err[k] > tol:
            keep.add(a + 1 + k)
            stack += [(a, a + 1 + k), (a + 1 + k, b)]
    return sorted(keep)


def _is_wall_quad(pos, nrm, idx) -> bool:
    if len(pos) != 4 or len(idx) != 6 or abs(float(nrm[0, 2])) > 0.05:
        return False
    if not np.array_equal(idx, [0, 1, 2, 0, 2, 3]):
        return False
    return (
        np.allclose(pos[0, :2], pos[3, :2], atol=1e-3)
        and np.allclose(pos[1, :2], pos[2, :2], atol=1e-3)
        and abs(pos[0, 2] - pos[1, 2]) < 1e-3
        and abs(pos[2, 2] - pos[3, 2]) < 1e-3
        and pos[2, 2] - pos[0, 2] > 0.3
    )


def _bilinear(corners, t, s) -> np.ndarray:
    """Coordenadas de textura o color en la grilla (t a lo largo, s hacia arriba) a partir de las cuatro esquinas
    de un muro (0, 1 abajo; 3, 2 arriba), como las reparte el rectángulo original."""
    a = np.asarray(corners, np.float64)
    low = a[0][None, None] * (1 - t[..., None]) + a[1][None, None] * t[..., None]
    high = a[3][None, None] * (1 - t[..., None]) + a[2][None, None] * t[..., None]
    return (low * (1 - s[..., None]) + high * s[..., None]).reshape(-1, a.shape[1])


def shade_walls(mesh: MeshBuilder, grid: BuildingGrid, ground, cfg: dict) -> int:
    """Hornea la oclusión en los muros de ``mesh`` (in situ). Devuelve cuántos vértices de muro tocó."""
    # Las piezas que ya acumuló el MeshBuilder: una por cada ``add``. Los muros llegan como rectángulos sueltos.
    parts = list(zip(mesh._pos, mesh._nrm, mesh._uv, mesh._col, mesh._idx))
    if not parts:
        return 0
    starts = np.cumsum([0] + [len(p[0]) for p in parts])
    quads, others = [], []
    for k, (pos, nrm, uv, col, idx) in enumerate(parts):
        local = idx - starts[k]
        (quads if _is_wall_quad(pos, nrm, local) else others).append(k)
    # 1. Columnas candidatas de cada muro, evaluadas todas juntas a dos alturas.
    cand_xy, cand_z, cand_n, spans = [], [], [], []
    for k in quads:
        pos, nrm = parts[k][0], parts[k][1]
        p0, p1 = pos[0, :2].astype(np.float64), pos[1, :2].astype(np.float64)
        length = float(np.hypot(*(p1 - p0)))
        count = max(2, int(np.ceil(length / COLUMN_STEP)) + 1)
        t = np.linspace(0.0, 1.0, count)
        xy = p0[None] + (p1 - p0)[None] * t[:, None]
        base, top = float(pos[0, 2]), float(pos[2, 2])
        g = ground(xy[:, 0], xy[:, 1])
        for zz in (np.clip(g + 0.6, base, top), np.clip(g + 4.0, base, top)):
            cand_xy.append(xy)
            cand_z.append(zz)
            cand_n.append(np.tile(nrm[0, :2].astype(np.float64), (count, 1)))
        spans.append((t, g))
    pitched = np.zeros(len(quads), bool)
    if quads:
        mid = np.array([(parts[k][0][0, :2] + parts[k][0][1, :2]) / 2 - parts[k][1][0, :2] * 0.6 for k in quads], np.float64)
        pitched = grid.pitched[grid.sample(mid[:, 0], mid[:, 1])[1]]
        all_f = wall_factor(grid, ground, np.concatenate(cand_xy), np.concatenate(cand_z), np.concatenate(cand_n), cfg)
    # 2. Cada muro: columnas que hacen falta y filas (base, suelo+0,5, suelo+1,5, bajo el alero, cornisa).
    new_parts: dict[int, tuple] = {}
    extra = {}
    cursor = 0
    height = float(cfg["wall_height"])
    for q, k in enumerate(quads):
        pos, nrm, uv, col, _ = parts[k]
        t, g = spans[q]
        count = len(t)
        f = np.stack([all_f[cursor : cursor + count], all_f[cursor + count : cursor + 2 * count]], axis=1)
        cursor += 2 * count
        cols = _simplify(f, COLUMN_TOL)
        t, g = t[cols], g[cols]
        base, top = float(pos[0, 2]), float(pos[2, 2])
        p0, p1 = pos[0].astype(np.float64), pos[1].astype(np.float64)
        rows = [np.full(len(t), base), g + height / 3.0, g + height] + ([np.full(len(t), top - EAVE_BAND)] if pitched[q] else []) + [np.full(len(t), top)]
        z = np.clip(np.stack(rows), base, top)
        z = np.maximum.accumulate(z, axis=0)
        # Fuera las filas que en todo el muro coinciden con la de abajo (muro alto en el aire, muro bajo).
        keep = [0] + [r for r in range(1, len(z)) if np.any(z[r] - z[r - 1] > 0.05)]
        if keep[-1] != len(z) - 1:
            keep[-1] = len(z) - 1
        z = z[keep]
        nr, nc = z.shape
        s = (z - base) / max(top - base, 1e-6)  # 0 abajo, 1 arriba
        tt = np.broadcast_to(t[None], (nr, nc))
        xy = p0[None, None, :2] + (p1 - p0)[None, None, :2] * tt[..., None]
        verts = np.concatenate([xy, z[..., None]], axis=-1).reshape(-1, 3)
        grid_idx = np.arange(nr * nc).reshape(nr, nc)
        a, b, c, d = grid_idx[:-1, :-1], grid_idx[:-1, 1:], grid_idx[1:, 1:], grid_idx[1:, :-1]
        tri = np.stack([a, b, c, a, c, d], axis=-1).reshape(-1)
        new_parts[k] = (verts.astype(np.float32), np.tile(nrm[0], (len(verts), 1)), _bilinear(uv, tt, s).astype(np.float32),
                        _bilinear(col, tt, s).astype(np.float32), tri.astype(np.uint32))  # fmt: skip
        extra[k] = (top - verts[:, 2])
    # 3. Rearma la malla y oscurece: los muros partidos con su distancia al alero; el resto, vértice por vértice.
    rebuilt = MeshBuilder()
    touched_xy, touched_z, touched_n, touched_gap, slots = [], [], [], [], []
    for k, (pos, nrm, uv, col, idx) in enumerate(parts):
        if k in new_parts:
            pos, nrm, uv, col, local = new_parts[k]
            gap = extra[k]
        else:
            local = idx - starts[k]
            gap = np.full(len(pos), np.nan)
        rebuilt.add(pos, nrm, local, uv, col)
        side = np.abs(nrm[:, 2]) < 0.5
        if side.any():
            flat = nrm[side, :2].astype(np.float64)
            flat /= np.maximum(np.linalg.norm(flat, axis=1, keepdims=True), 1e-6)
            touched_xy.append(pos[side, :2])
            touched_z.append(pos[side, 2])
            touched_n.append(flat)
            touched_gap.append(gap[side])
            slots.append((len(rebuilt._col) - 1, np.flatnonzero(side)))
    if touched_xy:
        f = wall_factor(grid, ground, np.concatenate(touched_xy), np.concatenate(touched_z), np.concatenate(touched_n), cfg, np.concatenate(touched_gap))
        at = 0
        for part, rows in slots:
            rebuilt._col[part] = rebuilt._col[part].copy()
            rebuilt._col[part][rows] *= f[at : at + len(rows), None]
            at += len(rows)
    mesh._pos, mesh._nrm, mesh._uv, mesh._col, mesh._idx, mesh._count = rebuilt._pos, rebuilt._nrm, rebuilt._uv, rebuilt._col, rebuilt._idx, rebuilt._count
    return int(sum(len(x) for x in touched_z))


# ---- manchas en el suelo


class _Spots:
    """Acumula las manchas (posiciones en planta con coordenadas de textura) y las asienta en el suelo al final."""

    def __init__(self):
        self.xy, self.uv, self.tri, self.probes = [], [], [], []
        self.count = 0

    def add(self, xy, uv, tri, probes):
        """``probes`` (n, 4, 2): puntos del suelo que cada vértice mira; queda a la altura del más alto de ellos (así
        una franja que cruza una solera no se hunde bajo la vereda, que a veces no llega justo hasta el muro)."""
        self.xy.append(np.asarray(xy, np.float64))
        self.uv.append(np.asarray(uv, np.float64))
        self.probes.append(np.asarray(probes, np.float64).reshape(len(xy), PROBES, 2))
        self.tri.append(np.asarray(tri, np.int64).reshape(-1) + self.count)
        self.count += len(xy)

    def mesh(self, terrain, offset) -> MeshBuilder:
        out = MeshBuilder()
        if not self.count:
            return out
        xy, probes = np.concatenate(self.xy), np.concatenate(self.probes).reshape(-1, 2)
        lift = np.maximum(offset(xy[:, 0], xy[:, 1]), offset(probes[:, 0], probes[:, 1]).reshape(len(xy), PROBES).max(axis=1))
        z = terrain(xy[:, 0], xy[:, 1]) + lift + LIFT
        up = np.tile([0.0, 0.0, 1.0], (len(xy), 1))
        out.add(np.column_stack([xy, z]), up, np.concatenate(self.tri), np.concatenate(self.uv), None)
        return out


def _halo(spots: _Spots, poly, width: float) -> None:
    """Franja alrededor del contorno: opaca contra el muro y transparente a ``width`` metros; abanicos en las esquinas."""
    poly = orient(poly, 1.0)
    for line in [poly.exterior, *poly.interiors]:
        ring = np.asarray(line.coords)[:-1, :2]
        if len(ring) < 3:
            continue
        nxt = np.roll(ring, -1, axis=0)
        edge = nxt - ring
        length = np.linalg.norm(edge, axis=1)
        ok = length > 1e-3
        normal = np.zeros_like(edge)
        normal[ok] = np.column_stack([edge[ok, 1], -edge[ok, 0]]) / length[ok, None]
        # Tres filas (contra el muro, a 0,4 del ancho y al borde): cada vértice va a la altura del piso que tiene
        # debajo, así la franja sigue la solera sin flotar sobre el suelo ni hundirse bajo la vereda.
        rows = np.array([0.0, HALO_MID, 1.0])
        for i in np.flatnonzero(length > 0.3):
            n = normal[i]
            pieces = max(1, int(np.ceil(length[i] / 10.0)))
            t = np.linspace(0.0, 1.0, pieces + 1)
            along = ring[i][None] + edge[i][None] * t[:, None]
            dist = rows * width
            xy = (along[None] + n[None, None] * np.maximum(dist, -0.05)[:, None, None]).reshape(-1, 2)
            xy[: pieces + 1] -= n * 0.05  # la primera fila entra un poco bajo el muro: sin rendija
            uv = np.column_stack([np.full(len(xy), 0.5), np.repeat(0.5 + 0.5 * rows, pieces + 1)])
            probe = (along[None] + n[None, None] * np.maximum(dist, 0.15)[:, None, None]).reshape(-1, 2)
            spots.add(xy, uv, _grid_tris(len(rows), pieces + 1), np.repeat(probe[:, None], PROBES, axis=1))
        # Esquinas salientes: el hueco entre las franjas de dos lados se llena con un abanico.
        prev = np.roll(np.arange(len(ring)), 1)
        for i in range(len(ring)):
            n0, n1 = normal[prev[i]], normal[i]
            if not ok[i] or not ok[prev[i]]:
                continue
            turn = float(n0[0] * n1[1] - n0[1] * n1[0])
            angle = float(np.arctan2(turn, float(n0 @ n1)))
            if angle <= 0.05:
                continue
            steps = max(1, int(np.ceil(angle / (np.pi / 6))))
            a0 = float(np.arctan2(n0[1], n0[0]))
            ang = a0 + np.linspace(0.0, angle, steps + 1)
            arc = np.column_stack([np.cos(ang), np.sin(ang)])
            bisector = (n0 + n1) / max(1e-6, float(np.linalg.norm(n0 + n1)))
            xy = np.vstack([ring[i], ring[i] + arc * width * HALO_MID, ring[i] + arc * width])
            uv = np.vstack([[0.5, 0.5], 0.5 + 0.5 * HALO_MID * arc, 0.5 + 0.5 * arc])
            probe = np.vstack([ring[i] + bisector * 0.15, xy[1:]])
            k = np.arange(steps)
            m = steps + 1
            tri = [np.stack([np.zeros(steps, int), 1 + k, 2 + k], axis=1), np.stack([1 + k, 1 + m + k, 2 + m + k, 1 + k, 2 + m + k, 2 + k], axis=1)]
            spots.add(xy, uv, np.concatenate([t.reshape(-1) for t in tri]), np.repeat(probe[:, None], PROBES, axis=1))


def _grid_tris(rows: int, cols: int) -> np.ndarray:
    """Triángulos (hacia arriba si las filas avanzan a la derecha del sentido de las columnas) de una grilla filas×columnas."""
    idx = np.arange(rows * cols).reshape(rows, cols)
    a, b, c, d = idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]
    return np.stack([a, c, b, a, d, c], axis=-1).reshape(-1)


def _disc(spots: _Spots, centre, radius: float, sides: int = 10) -> None:
    ang = np.arange(sides) * 2 * np.pi / sides
    ring = np.column_stack([np.cos(ang), np.sin(ang)])
    unit = np.vstack([[0.0, 0.0], ring * 0.5, ring])
    xy = np.asarray(centre)[None] + unit * radius
    uv = 0.5 + 0.5 * unit
    tri = []
    for k in range(sides):
        k1 = (k + 1) % sides
        tri += [[0, 1 + k, 1 + k1], [1 + k, 1 + sides + k, 1 + sides + k1], [1 + k, 1 + sides + k1, 1 + k1]]
    toward = np.asarray(centre, np.float64)[None, None] + unit[:, None] * radius * np.array([0.0, 0.3, 0.6, 1.0])[None, :, None]
    spots.add(xy, uv, tri, toward)


def _deck(spots: _Spots, span, scale: float = 1.25) -> float:
    """Sombra bajo el tablero de un puente alto: franja a lo largo del eje, más oscura al centro."""
    lift = np.asarray(span.z) - np.asarray(span.ground)
    on = np.asarray(span.on_bridge, bool) & (lift > 2.0)
    inside = np.asarray(span.inside, bool)
    reach = (np.asarray(span.half) + np.maximum(np.asarray(span.walk_left), np.asarray(span.walk_right)) + 0.25) * scale
    total = 0.0
    for i in range(len(span.s) - 1):
        if not (on[i] and on[i + 1] and (i >= len(inside) or inside[i])):
            continue
        p = np.asarray(span.xy[i : i + 2], np.float64)
        left = np.asarray(span.left[i : i + 2], np.float64)
        w = reach[i : i + 2, None]
        xy = np.vstack([p - left * w, p, p + left * w])
        uv = np.array([[0.5, 0.0], [0.5, 0.0], [0.5, 0.5], [0.5, 0.5], [0.5, 1.0], [0.5, 1.0]])
        tri = [[0, 1, 3], [0, 3, 2], [2, 3, 5], [2, 5, 4]]
        centre = np.vstack([p, p, p])
        spots.add(xy, uv, tri, np.stack([xy, (xy + centre) / 2, centre, centre], axis=1))
        total += float(np.hypot(*(p[1] - p[0])))
    return total


def contact_nodes(records: list, tops: list, trees: list, spans: list, terrain, offset, deck_offset, cfg: dict, material) -> tuple[list, dict]:
    """Nodos con las manchas de contacto. ``material(nombre, intensidad)`` da el índice del material de cada clase."""
    nodes, stats = [], {}
    low, high = (float(v) for v in cfg["halo_width"])
    groups = []
    if float(cfg["ground"]) > 0:
        halo = _Spots()
        for rec, top in zip(records, tops):
            height = float(rec["height"])
            width = float(np.clip(0.6 + 0.08 * height, low, high))
            for part in getattr(rec["poly"], "geoms", [rec["poly"]]):
                _halo(halo, part, width)
        groups.append(("ContactShadows_Buildings", halo, float(cfg["ground"]), offset))
        stats["building_halos"] = len(records)
    if float(cfg["trees"]) > 0 and trees:
        under = _Spots()
        for x, y, height, shrub in trees:
            radius = float(np.clip(0.7 * height, 0.5, 1.6) if shrub else np.clip(0.36 * height, 1.2, 6.0))
            _disc(under, (x, y), radius)
        groups.append(("ContactShadows_Trees", under, float(cfg["trees"]), offset))
        stats["tree_spots"] = len(trees)
    if float(cfg["bridges"]) > 0 and spans:
        decks = _Spots()
        length = sum(_deck(decks, span) for span in spans)
        groups.append(("ContactShadows_Bridges", decks, float(cfg["bridges"]), deck_offset))
        stats["bridge_shadow_m"] = round(length)
    for name, spots, strength, lift in groups:
        mesh = spots.mesh(terrain, lift)
        if not mesh.empty:
            nodes.append(Node(name, [(mesh, material(name, min(0.98, strength)))]))
    return nodes, stats


def bake(nodes: list, records: list, tree_points: list, spans: list, hf, streets, rules: dict, material) -> dict:
    """Hornea la oclusión en los muros de los nodos ``Buildings_*`` y agrega a ``nodes`` las manchas de contacto.

    ``records`` son los edificios de la escena (``poly``, ``height``, ``min_height``, ``roof``, ``skip``);
    ``tree_points`` las filas de árboles del JSON (``[x, y, -norte, alto, especie]``); ``spans`` los puentes;
    ``material(nombre, **campos)`` crea o reutiliza un material. Devuelve estadísticas."""
    from .layers import (
        floor_level,  # aquí para no cargar layers al importar este módulo en pruebas sueltas
    )

    cfg = settings(rules)
    if not cfg.get("enabled", True):
        return {}
    built = [rec for rec in records if not rec.get("skip") and rec["poly"] is not None and not rec["poly"].is_empty]
    tops = []
    for rec in built:
        ring = np.asarray(rec["poly"].exterior.coords) if rec["poly"].geom_type == "Polygon" else np.asarray(rec["poly"].envelope.exterior.coords)
        tops.append(floor_level(hf.sample(ring[:, 0], ring[:, 1])) + float(rec["height"]))
    stats: dict = {}
    terrain = lambda x, y: hf.sample(np.asarray(x, np.float64), np.asarray(y, np.float64))
    if built:
        x0, y0, x1, y1 = shapely.total_bounds([rec["poly"] for rec in built])
        grid = BuildingGrid([rec["poly"] for rec in built], tops, [bool(rec.get("roof")) for rec in built], (x0 - 14, y0 - 14, x1 + 14, y1 + 14))
        touched = 0
        for node in nodes:
            if node.name.startswith("Buildings_") and node.instances is None:
                for mesh, _ in node.primitives:
                    touched += shade_walls(mesh, grid, terrain, cfg)
        stats["wall_vertices"] = touched
    if streets is not None:
        offset = streets.ground_offset
        from dataclasses import replace

        deck_offset = replace(streets, spans=[]).ground_offset  # bajo un puente manda el suelo, no el tablero
    else:
        offset = deck_offset = lambda x, y: np.zeros(len(np.atleast_1d(x)))
    texture = falloff_texture()

    def spot_material(name: str, strength: float) -> int:
        return material(name, color=(0.0, 0.0, 0.0, strength), image=texture, image_mime="image/png", roughness=1.0)

    grounded = [(rec, top) for rec, top in zip(built, tops) if float(rec.get("min_height") or 0.0) <= 0.0]
    trees = [(float(row[0]), -float(row[2]), float(row[3]), row[4] == "shrub") for row in tree_points]
    extra, found = contact_nodes([r for r, _ in grounded], [t for _, t in grounded], trees, spans, terrain, offset, deck_offset, cfg, spot_material)
    nodes.extend(extra)
    stats.update(found)
    return stats
