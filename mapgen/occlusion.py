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
  más oscura en la junta misma con la vereda; una mancha en cada rincón interior (esquinas entrantes de la
  manzana y de los patios); una mancha difusa bajo cada árbol, del ancho de su copa; y una sombra a lo largo
  de los puentes y viaductos altos. Van en una malla aparte (``ContactShadows``) con una textura de caída
  radial, así no dependen de lo fina que sea la malla del terreno o de las calles; no proyectan sombra y se
  dejan de dibujar de lejos.
* **Objetos** (autos estacionados y en tránsito, paraderos, bancas, postes, quioscos, personas y el
  mobiliario menor): una sombra de contacto bajo cada uno, un solo cuadrado por tipo de objeto, del tamaño de
  lo que el objeto apoya en el suelo y con su mismo giro, que se instancia con las mismas copias del objeto
  (sigue la pendiente si el objeto la sigue). Todas comparten un material con una textura de dos celdas:
  caída redonda (postes, personas) y rectángulo de esquinas suaves (autos, bancas, paraderos).

La intensidad de cada parte se ajusta en ``rules["ambient_occlusion"]`` y ``enabled: false`` lo apaga entero.
"""

from __future__ import annotations

import io

import numpy as np
import shapely
from PIL import Image
from shapely.geometry.polygon import orient

from .gltf import MeshBuilder, Node, view_range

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
    "seam": 0.3,  # oscuridad extra en la junta muro-vereda: el halo es más oscuro contra el muro y cae más rápido
    "inner_corners": 0.35,  # mancha en los rincones interiores de manzanas y patios
    "objects": 0.7,  # sombra de contacto bajo autos, mobiliario, postes y personas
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


def object_atlas(size: int = 64) -> bytes:
    """PNG negro de dos celdas (``size`` × ``size`` cada una): a la izquierda la caída redonda, a la derecha un
    rectángulo de núcleo parejo y bordes suaves (superelipse), para lo que apoya un rectángulo en el suelo."""
    t = np.linspace(-1, 1, size)
    x, y = np.meshgrid(t, t)
    disc = np.clip(1.0 - np.hypot(x, y), 0.0, 1.0) ** 1.6
    d = (np.abs(x) ** 4 + np.abs(y) ** 4) ** 0.25
    rect = _smooth((1.0 - d) / 0.32)  # parejo hasta el 68 % y de ahí al borde: lo oscuro llega hasta la carrocería
    rgba = np.zeros((size, 2 * size, 4), dtype=np.uint8)
    rgba[:, :size, 3] = np.round(disc * 255)
    rgba[:, size:, 3] = np.round(rect * 255)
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


def _halo(spots: _Spots, poly, width: float, mid_uv: float = HALO_MID) -> None:
    """Franja alrededor del contorno: opaca contra el muro y transparente a ``width`` metros; abanicos en las esquinas.

    ``mid_uv`` es el radio de textura de la fila intermedia: más que ``HALO_MID`` hace caer la sombra más rápido
    entre el muro y esa fila (la junta queda oscura y el resto del halo como antes, ver ``seam_mid``)."""
    poly = orient(poly, 1.0)
    tex = np.array([0.0, mid_uv, 1.0])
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
            uv = np.column_stack([np.full(len(xy), 0.5), np.repeat(0.5 + 0.5 * tex, pieces + 1)])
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
            uv = np.vstack([[0.5, 0.5], 0.5 + 0.5 * mid_uv * arc, 0.5 + 0.5 * arc])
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


def seam_mid(ground: float, seam: float) -> tuple[float, float]:
    """Intensidad del material del halo y radio de textura de su fila intermedia para que la junta con el muro
    llegue a ``ground + seam`` y desde la fila intermedia hacia afuera el halo quede igual que con ``ground``."""
    strength = min(0.98, ground + max(0.0, seam))
    if strength <= 0:
        return 0.0, HALO_MID
    return strength, float(1.0 - (1.0 - HALO_MID) * np.sqrt(ground / strength))


def inner_corners(polys: list, widths: list, min_edge: float = 1.0) -> list[tuple[float, float, float]]:
    """Rincones interiores: vértices entrantes del contorno de las manzanas (las plantas unidas, así un rincón
    entre dos edificios vecinos cuenta y un muro medianero no) y todas las esquinas de los patios.

    Devuelve (x, y, radio, ángulo inicial, abertura) con el radio de la mancha (1,6 veces el ancho del halo del
    edificio más ancho que toca el rincón, y un tercio más dentro de un patio, que recibe aún menos cielo) y el
    sector abierto del rincón, de la dirección de vuelta por el muro de llegada a la del muro de salida."""
    if not polys:
        return []
    merged = shapely.union_all([shapely.make_valid(p).buffer(0.05, join_style="mitre") for p in polys]).simplify(0.15)
    tree = shapely.STRtree(polys)
    out = []
    for part in getattr(merged, "geoms", [merged]):
        if part.geom_type != "Polygon" or part.is_empty:
            continue
        part = orient(part, 1.0)
        for ring, patio in [(part.exterior, False)] + [(r, True) for r in part.interiors]:
            pts = np.asarray(ring.coords)[:-1, :2]
            if len(pts) < 3:
                continue
            prev, nxt = pts - np.roll(pts, 1, axis=0), np.roll(pts, -1, axis=0) - pts
            lp, ln = np.linalg.norm(prev, axis=1), np.linalg.norm(nxt, axis=1)
            cross = prev[:, 0] * nxt[:, 1] - prev[:, 1] * nxt[:, 0]
            sin = cross / np.maximum(lp * ln, 1e-9)
            # Entrante (el contorno gira a la derecha con el edificio a la izquierda), de 30° a 150°.
            for i in np.flatnonzero((sin < -0.5) & (lp > min_edge) & (ln > min_edge)):
                x, y = (float(v) for v in pts[i])
                near = tree.query(shapely.Point(x, y).buffer(0.5))
                width = max((widths[int(k)] for k in near), default=float(np.mean(widths)))
                start = float(np.arctan2(-prev[i, 1], -prev[i, 0]))
                sweep = float(np.arctan2(-sin[i], float(-(prev[i] @ nxt[i])) / max(lp[i] * ln[i], 1e-9)))
                out.append((x, y, width * 1.6 * (1.33 if patio else 1.0), start, sweep))
    return out


def _wedge(spots: _Spots, centre, radius: float, start: float, sweep: float, margin: float = 0.25) -> None:
    """Mancha en abanico: solo el sector abierto de un rincón (más un margen que queda bajo los muros)."""
    a = start - margin + np.linspace(0.0, sweep + 2 * margin, max(2, int(np.ceil((sweep + 2 * margin) / (np.pi / 6)))) + 1)
    arc = np.column_stack([np.cos(a), np.sin(a)])
    m = len(a)
    unit = np.vstack([[0.0, 0.0], arc * 0.5, arc])
    xy = np.asarray(centre, np.float64)[None] + unit * radius
    k = np.arange(m - 1)
    tri = [np.stack([np.zeros(m - 1, int), 1 + k, 2 + k], axis=1), np.stack([1 + k, 1 + m + k, 2 + m + k, 1 + k, 2 + m + k, 2 + k], axis=1)]
    toward = np.asarray(centre, np.float64)[None, None] + unit[:, None] * radius * np.array([0.0, 0.3, 0.6, 1.0])[None, :, None]
    # El centro está en la esquina misma: mira el suelo un poco hacia adentro del sector.
    mid = start + sweep / 2
    toward[0] = np.asarray(centre, np.float64) + np.array([np.cos(mid), np.sin(mid)]) * 0.15
    spots.add(xy, 0.5 + 0.5 * unit, np.concatenate([t.reshape(-1) for t in tri]), toward)


def tree_crowns(nodes: list) -> list[tuple[float, float, float, bool]]:
    """(x, y, radio de copa, ¿matorral?) de cada copia de los nodos ``Trees_*``: el radio sale del modelo, medido
    en la copa (la mitad de arriba), por la escala horizontal de la copia."""
    out = []
    cache: dict = {}
    for node in nodes:
        if not node.name.startswith("Trees_") or node.instances is None or not len(node.instances):
            continue
        key = tuple(id(m) for m, _ in node.primitives)
        if key not in cache:
            pts = [m.arrays()[0] for m, _ in node.primitives if not m.empty]
            if not pts:
                continue
            pts = np.vstack(pts)
            z0, z1 = float(pts[:, 2].min()), float(pts[:, 2].max())
            crown = pts[pts[:, 2] >= z0 + 0.4 * (z1 - z0)]
            cache[key] = float(np.percentile(np.hypot(crown[:, 0], crown[:, 1]), 95)) if len(crown) else 0.0
        reach = cache[key]
        if reach <= 0:
            continue
        shrub = node.name.startswith("Trees_shrub")
        for row in np.asarray(node.instances, np.float64):
            out.append((float(row[0]), float(row[1]), float(reach * row[4]), shrub))
    return out


def _tree_radius(tree) -> float:
    """Radio de la mancha bajo un árbol: el de su copa si se conoce (5.º campo), si no según el alto."""
    if len(tree) > 4 and tree[4] is not None:
        return float(np.clip(tree[4] * (1.1 if tree[3] else 1.0), 0.4, 9.0))
    height, shrub = float(tree[2]), bool(tree[3])
    return float(np.clip(0.7 * height, 0.5, 1.6) if shrub else np.clip(0.36 * height, 1.2, 6.0))


def contact_nodes(records: list, tops: list, trees: list, spans: list, terrain, offset, deck_offset, cfg: dict, material) -> tuple[list, dict]:
    """Nodos con las manchas de contacto. ``material(nombre, intensidad)`` da el índice del material de cada clase.

    ``trees``: (x, y, alto, ¿matorral?) y, si se conoce, el radio de la copa como quinto campo."""
    nodes, stats = [], {}
    low, high = (float(v) for v in cfg["halo_width"])
    groups = []
    widths = [float(np.clip(0.6 + 0.08 * float(rec["height"]), low, high)) for rec in records]
    if float(cfg["ground"]) > 0:
        halo = _Spots()
        strength, mid = seam_mid(float(cfg["ground"]), float(cfg.get("seam", 0.0)))
        for rec, width in zip(records, widths):
            for part in getattr(rec["poly"], "geoms", [rec["poly"]]):
                _halo(halo, part, width, mid)
        groups.append(("ContactShadows_Buildings", halo, strength, offset))
        stats["building_halos"] = len(records)
    if float(cfg.get("inner_corners", 0.0)) > 0 and records:
        corners = _Spots()
        found = inner_corners([rec["poly"] for rec in records], widths)
        for x, y, radius, start, sweep in found:
            _wedge(corners, (x, y), radius, start, sweep)
        groups.append(("ContactShadows_Corners", corners, float(cfg["inner_corners"]), offset))
        stats["inner_corners"] = len(found)
    if float(cfg["trees"]) > 0 and trees:
        under = _Spots()
        for tree in trees:
            _disc(under, (tree[0], tree[1]), _tree_radius(tree))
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


# ---- sombras de contacto de los objetos: un cuadrado por tipo, instanciado con las copias del objeto

# Nombre del nodo del objeto (exacto o seguido de «_») -> (forma de la mancha, margen en metros alrededor de lo
# que el objeto apoya en el suelo). «disc» usa la celda redonda del atlas, «box» la rectangular.
OBJECT_SHADOWS = {
    "ParkedCars": ("box", 0.45),
    "Traffic": ("box", 0.45),
    "BusShelters": ("box", 0.35),
    "Benches": ("box", 0.25),
    "Hydrant": ("disc", 0.15),
    "Planter": ("box", 0.18),
    "Kiosks": ("box", 0.3),
    "PostBoxes": ("box", 0.2),
    "BikeParking": ("box", 0.2),
    "WasteBins": ("disc", 0.2),
    "DrinkingFountains": ("disc", 0.2),
    "Lamps": ("disc", 0.3),
    "SignPoles": ("disc", 0.22),
    "TrafficLights": ("disc", 0.3),
    "PowerPoles": ("disc", 0.35),
    "PowerTowers": ("box", 0.5),
    "Bollards": ("disc", 0.12),
    "Pedestrians": ("disc", 0.22),
}
BASE_BAND = (0.4, 0.35, 1.0)  # lo que apoya en el suelo: bajo max(0,4 m, 35 % del alto), sin pasar de 1 m


def object_kind(name: str) -> str | None:
    for key in OBJECT_SHADOWS:
        if name == key or name.startswith(key + "_"):
            return key
    return None


def base_box(meshes) -> tuple[float, float, float, float, float]:
    """(x0, x1, y0, y1, z0) en coordenadas del modelo de lo que apoya en el suelo: lo que queda bajo una franja
    que crece con el alto del objeto (ruedas y carrocería baja de un auto, el fuste de un farol sin su brazo,
    los pilares de un paradero sin su techo). ``z0`` es el suelo del modelo: su origen (los modelos se
    apoyan en z = 0, aunque un poste se entierre o las ruedas queden a ras), o su punto más bajo si el modelo
    entero flota más de 15 cm sobre su origen."""
    pts = np.vstack([m.arrays()[0] for m in meshes if not m.empty])
    z0, z1 = float(pts[:, 2].min()), float(pts[:, 2].max())
    z0 = z0 if z0 > 0.15 else 0.0
    low, share, cap = BASE_BAND
    band = min(cap, max(low, share * (z1 - z0)))
    foot = pts[pts[:, 2] <= z0 + band]
    if not len(foot):
        foot = pts
    return float(foot[:, 0].min()), float(foot[:, 0].max()), float(foot[:, 1].min()), float(foot[:, 1].max()), z0


def shadow_quad(meshes, shape: str, pad: float) -> MeshBuilder:
    """Cuadrado horizontal, hacia arriba, bajo lo que el objeto apoya en el suelo, con ``pad`` metros de margen
    (redondo: un cuadrado con el lado del círculo que lo cubre) y la celda del atlas de su forma."""
    x0, x1, y0, y1, z0 = base_box(meshes)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2 + pad, (y1 - y0) / 2 + pad
    if shape == "disc":
        hx = hy = max(hx, hy)
    pos = np.array([[cx - hx, cy - hy], [cx + hx, cy - hy], [cx + hx, cy + hy], [cx - hx, cy + hy]])
    u0 = 0.0 if shape == "disc" else 0.5
    uv = np.array([[u0, 1.0], [u0 + 0.5, 1.0], [u0 + 0.5, 0.0], [u0, 0.0]])
    mesh = MeshBuilder()
    mesh.add(np.column_stack([pos, np.full(4, z0 + LIFT)]), np.tile([0.0, 0.0, 1.0], (4, 1)), np.array([0, 1, 2, 0, 2, 3]), uv, None)
    return mesh


MAX_RAISE = 0.3  # lo más que se sube una sombra para quedar sobre la calzada o la vereda (más es otro piso)


def raise_to_surface(rows: np.ndarray, box, surface) -> np.ndarray:
    """Copias con la z subida lo justo para que la sombra no quede bajo el pavimento: el objeto se apoya en el
    terreno, pero la calzada y la vereda van unos centímetros encima. Se mira el suelo en el centro y las cuatro
    esquinas de lo que el objeto apoya (no del margen, que puede caer sobre una solera)."""
    x0, x1, y0, y1 = box
    local = np.array([[(x0 + x1) / 2, (y0 + y1) / 2], [x0, y0], [x1, y0], [x1, y1], [x0, y1]])
    c, sn = np.cos(rows[:, 3])[:, None], np.sin(rows[:, 3])[:, None]
    lx, ly = local[None, :, 0] * rows[:, 4:5], local[None, :, 1] * rows[:, 4:5]
    dx, dy = c * lx - sn * ly, sn * lx + c * ly
    px, py = rows[:, 0:1] + dx, rows[:, 1:2] + dy
    floor = np.asarray(surface(px.ravel(), py.ravel()), np.float64).reshape(px.shape)
    plane = rows[:, 2:3] + (rows[:, 6:7] * dx + rows[:, 7:8] * dy if rows.shape[1] >= 8 else 0.0)
    out = rows.copy()
    out[:, 2] += np.clip((floor - plane).max(axis=1), 0.0, MAX_RAISE)
    return out


def object_shadows(nodes: list, cfg: dict, material, surface=None) -> tuple[list, dict]:
    """Nodos ``ContactShadows_Objects_*``: una sombra bajo cada copia de los objetos de ``OBJECT_SHADOWS``.

    Un cuadrado por tipo de objeto (los nodos del mismo tipo con el mismo apoyo lo comparten) con las mismas
    copias del objeto (posición, giro, escala horizontal y pendiente), y un único material para todos.
    Los semáforos, que van como nodos propios, se toman de sus hijos. ``material(nombre, intensidad)``;
    ``surface(x, y)``, si se da, la altura del pavimento (ver ``raise_to_surface``)."""
    strength = float(cfg.get("objects", 0.0))
    if strength <= 0:
        return [], {}
    found: dict[tuple, list] = {}
    quads: dict[tuple, MeshBuilder] = {}

    def take(kind: str, prims, rows: np.ndarray) -> None:
        meshes = [m for m, _ in prims if not m.empty]
        if not meshes or not len(rows):
            return
        shape, pad = OBJECT_SHADOWS[kind]
        quad = shadow_quad(meshes, shape, pad)
        key = (kind, *np.round(quad.arrays()[0][[0, 2]].ravel(), 2))
        quads.setdefault(key, quad)
        full = np.zeros((len(rows), 8))
        full[:, : min(8, rows.shape[1])] = rows[:, :8]
        full[:, 5] = 1.0  # el cuadrado no crece con el alto del objeto (los postes de señales se estiran así)
        if surface is not None:
            full = raise_to_surface(full, base_box(meshes)[:4], surface)
        found.setdefault(key, []).append(full)

    for node in nodes:
        kind = object_kind(node.name)
        if kind is None:
            continue
        if node.instances is not None:
            take(kind, node.primitives, np.asarray(node.instances, np.float64))
        else:
            placed = [child for child in node.children if child.placement is not None and child.primitives]
            for child in placed:
                x, y, z, yaw = child.placement
                take(kind, child.primitives, np.array([[x, y, z, yaw, 1.0, 1.0]]))
    if not found:
        return [], {}
    mat = material("ContactShadows_Objects", min(0.98, strength))
    out, counts = [], {}
    numbers: dict[str, int] = {}
    for key, parts in found.items():
        kind = key[0]
        rows = np.vstack(parts)
        if not np.any(rows[:, 6:8]):
            rows = rows[:, :6]
        number = numbers.get(kind, 0)
        numbers[kind] = number + 1
        name = f"ContactShadows_Objects_{kind}" + (f"_{number}" if number else "")
        # La distancia de dibujo también en el nodo que agrupa las copias, si al exportar se reparten en grupos.
        out.append(Node(name, [(quads[key], mat)], rows, extras=view_range(name)))
        counts[kind] = counts.get(kind, 0) + len(rows)
    return out, {"object_shadows": dict(sorted(counts.items()))}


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
        tops.append(floor_level(hf.sample(ring[:, 0], ring[:, 1]), rec.get("hill")) + float(rec["height"]))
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
        from dataclasses import replace

        from .streets import ROAD_OFFSET

        # La calzada va ROAD_OFFSET sobre el terreno y ``ground_offset`` no lo cuenta: sin esto las manchas quedan
        # bajo el pavimento de la calle (en el pasto quedan esos centímetros más arriba, sin que se note).
        bare, bare_deck = streets.ground_offset, replace(streets, spans=[]).ground_offset  # bajo un puente manda el suelo
        offset = lambda x, y: np.maximum(bare(x, y), ROAD_OFFSET)  # noqa: E731
        deck_offset = lambda x, y: np.maximum(bare_deck(x, y), ROAD_OFFSET)  # noqa: E731
    else:
        offset = deck_offset = lambda x, y: np.zeros(len(np.atleast_1d(x)))
    texture = falloff_texture()

    def spot_material(name: str, strength: float) -> int:
        return material(name, color=(0.0, 0.0, 0.0, strength), image=texture, image_mime="image/png", roughness=1.0)

    def object_material(name: str, strength: float) -> int:
        return material(name, color=(0.0, 0.0, 0.0, strength), image=object_atlas(), image_mime="image/png", roughness=1.0)

    grounded = [(rec, top) for rec, top in zip(built, tops) if float(rec.get("min_height") or 0.0) <= 0.0]
    # Bajo los árboles, del ancho de la copa de cada copia; sin nodos de árboles, según el alto del JSON.
    trees = tree_crowns(nodes)
    if trees:
        trees = [(x, y, 0.0, shrub, radius) for x, y, radius, shrub in trees]
    else:
        trees = [(float(row[0]), -float(row[2]), float(row[3]), row[4] == "shrub") for row in tree_points]
    extra, found = contact_nodes([r for r, _ in grounded], [t for _, t in grounded], trees, spans, terrain, offset, deck_offset, cfg, spot_material)
    objects, counted = object_shadows(nodes, cfg, object_material, lambda x, y: terrain(x, y) + deck_offset(x, y))
    nodes.extend(extra + objects)
    stats.update(found)
    stats.update(counted)
    return stats
