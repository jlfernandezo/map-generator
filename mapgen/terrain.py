"""Elevación: teselas Terrarium (Mapzen/AWS Open Data) -> grilla de alturas."""

from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image

from .fetch import FetchError, Fetcher, is_image
from .geo import Projection, lonlat_to_tile_frac, zoom_for_resolution

TERRARIUM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
TERRARIUM_MAX_ZOOM = 14


def _decode(png: bytes) -> np.ndarray:
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=np.float64)
    return rgb[..., 0] * 256.0 + rgb[..., 1] + rgb[..., 2] / 256.0 - 32768.0


def _gaussian_blur(grid: np.ndarray, sigma_cells: float) -> np.ndarray:
    if sigma_cells < 0.3:
        return grid
    radius = max(1, int(math.ceil(sigma_cells * 3)))
    xs = np.arange(-radius, radius + 1)
    kernel = np.exp(-(xs**2) / (2 * sigma_cells**2))
    kernel /= kernel.sum()
    padded = np.pad(grid, radius, mode="edge")
    tmp = np.apply_along_axis(lambda r: np.convolve(r, kernel, mode="valid"), 1, padded)
    return np.apply_along_axis(lambda c: np.convolve(c, kernel, mode="valid"), 0, tmp)


def _slide(grid: np.ndarray, size: int, op) -> np.ndarray:
    """Mínimo o máximo móvil en una ventana cuadrada de ``size`` celdas."""
    pad = size // 2
    out = grid
    for axis in (0, 1):
        widths = [(0, 0), (0, 0)]
        widths[axis] = (pad, size - 1 - pad)
        windows = np.lib.stride_tricks.sliding_window_view(np.pad(out, widths, mode="edge"), size, axis=axis)
        out = op(windows, axis=-1)
    return out


def flatten_false_relief(
    heights: np.ndarray,
    cell: float,
    window_m: float,
    max_slope_deg: float,
    remove_dips: bool = True,
    building_heights: np.ndarray | None = None,
) -> np.ndarray:
    """Quita subidas y bajadas que probablemente no existen.

    La elevación abierta es un modelo de superficie: en ciudad trae los edificios
    «pegados» al suelo como lomos de pocos metros. La regla es: un lomo (o un hoyo)
    que sube y vuelve a bajar dentro de ``window_m`` metros, con una pendiente de
    hasta ``max_slope_deg`` grados, se considera falso y se aplana. Lo que supera
    esa pendiente, o sigue subiendo más allá de la ventana, se respeta.

    ``building_heights`` (misma forma que ``heights``) es la altura de los edificios
    del mapa en cada celda: un lomo que no es más alto que los edificios que tiene
    encima también se considera falso, aunque supere la pendiente.
    """
    if window_m <= 0 or max_slope_deg <= 0:
        return heights
    # Se trabaja en una grilla de al menos 8 m por celda: el ruido es más ancho que eso.
    factor = max(1, int(round(8.0 / cell)))
    coarse = heights[::factor, ::factor]
    size = max(3, int(round(window_m / (cell * factor))) | 1)
    limit = math.tan(math.radians(max_slope_deg)) * window_m / 2.0  # alto máximo de un lomo falso
    bump_limit = np.full(coarse.shape, limit)
    if building_heights is not None:
        # La elevación tiene unos 30 m de detalle: un edificio «mancha» también las celdas vecinas.
        spread = max(3, int(round(60.0 / (cell * factor))) | 1)
        bump_limit = np.maximum(bump_limit, _slide(building_heights[::factor, ::factor], spread, np.max))

    def remove(grid: np.ndarray, lows, highs, allowed) -> np.ndarray:
        base = _slide(_slide(grid, size, lows), size, highs)  # sin lomos más angostos que la ventana
        removed = np.abs(grid - base)
        # Un lomo se juzga entero, por su punto más alto: si supera el límite, es real y se deja.
        peak = _slide(removed / allowed, size, np.max)
        keep = np.clip((peak - 1.0) / 0.5, 0.0, 1.0)
        keep = _gaussian_blur(keep * keep * (3 - 2 * keep), size / 6.0)
        return base + keep * (grid - base)

    result = remove(coarse, np.min, np.max, bump_limit)
    if remove_dips:
        result = remove(result, np.max, np.min, limit)
    change = result - coarse
    if factor > 1:
        ys = np.arange(heights.shape[0]) / factor
        xs = np.arange(heights.shape[1]) / factor
        j = np.minimum(ys.astype(int), change.shape[0] - 2) if change.shape[0] > 1 else np.zeros(len(ys), int)
        i = np.minimum(xs.astype(int), change.shape[1] - 2) if change.shape[1] > 1 else np.zeros(len(xs), int)
        v, u = np.clip(ys - j, 0, 1)[:, None], np.clip(xs - i, 0, 1)[None, :]
        change = (
            change[np.ix_(j, i)] * (1 - u) * (1 - v)
            + change[np.ix_(j, i + 1)] * u * (1 - v)
            + change[np.ix_(j + 1, i)] * (1 - u) * v
            + change[np.ix_(j + 1, i + 1)] * u * v
        )
    return heights + change


class HeightField:
    """Grilla regular de alturas sobre el rectángulo local [x0, x1] x [y0, y1].

    ``heights[j, i]`` es la altura en ``(x0 + i*dx, y0 + j*dy)``. ``sample`` interpola
    con la misma triangulación que usa la malla del terreno, de modo que lo que se
    apoya sobre el terreno (calles, árboles, edificios) coincide con él.
    """

    def __init__(self, x0: float, y0: float, dx: float, dy: float, heights: np.ndarray):
        self.x0, self.y0, self.dx, self.dy = x0, y0, dx, dy
        self.heights = np.asarray(heights, dtype=np.float64)
        self.ny, self.nx = self.heights.shape

    @property
    def x1(self) -> float:
        return self.x0 + (self.nx - 1) * self.dx

    @property
    def y1(self) -> float:
        return self.y0 + (self.ny - 1) * self.dy

    def sample(self, x, y) -> np.ndarray:
        fx = (np.asarray(x, dtype=np.float64) - self.x0) / self.dx
        fy = (np.asarray(y, dtype=np.float64) - self.y0) / self.dy
        fx = np.clip(fx, 0, self.nx - 1)
        fy = np.clip(fy, 0, self.ny - 1)
        i = np.minimum(fx.astype(np.int64), self.nx - 2)
        j = np.minimum(fy.astype(np.int64), self.ny - 2)
        u, v = fx - i, fy - j
        h = self.heights
        h00, h10, h01, h11 = h[j, i], h[j, i + 1], h[j + 1, i], h[j + 1, i + 1]
        # Cada celda se parte por la diagonal (0,0)-(1,1), igual que la malla.
        lower = h00 + u * (h10 - h00) + v * (h11 - h10)
        upper = h00 + u * (h11 - h01) + v * (h01 - h00)
        return np.where(u >= v, lower, upper)


def _repair_pits(mosaic):
    """Corrige valores negativos aislados antes de que contaminen la interpolación.

    Una depresión real o un fondo marino continuo no tiene un anillo de
    muestras someras cientos de metros por encima en tan solo tres píxeles.
    """
    low = mosaic < -500
    if not low.any():
        return
    # Solo inspeccionar el borde del agua profunda, no el océano completo.
    candidates = low & (_slide(mosaic >= -500, 7, np.max))
    y, x = np.nonzero(candidates)
    if not len(y):
        return
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(mosaic, 3, mode="edge"), (7, 7))
    for start in range(0, len(y), 4096):
        i, j = y[start:start + 4096], x[start:start + 4096]
        values = windows[i, j].reshape(-1, 49)
        q1, centre, q3 = np.percentile(values, [25, 50, 75], axis=1)
        isolated = (q1 > -500) & (q3 - q1 < 120) & (centre - mosaic[i, j] > 450)
        mosaic[i[isolated], j[isolated]] = centre[isolated]


def _sample_tiles(fetcher: Fetcher, lat: np.ndarray, lon: np.ndarray, zoom: int) -> tuple[np.ndarray, int]:
    """Elevación bilineal (en centros de píxel) de las baldosas Terrarium en esos puntos, y cuántas baldosas faltaron."""
    tx, ty = lonlat_to_tile_frac(lat, lon, zoom)
    tx_min, tx_max = int(math.floor(tx.min())), int(math.floor(tx.max()))
    ty_min, ty_max = int(math.floor(ty.min())), int(math.floor(ty.max()))
    # Un píxel de margen para la interpolación bilineal en el borde.
    if tx.max() * 256 + 1 >= (tx_max + 1) * 256:
        tx_max += 1
    if ty.max() * 256 + 1 >= (ty_max + 1) * 256:
        ty_max += 1
    n = 2**zoom
    coords = [(x, y) for y in range(ty_min, ty_max + 1) for x in range(tx_min, tx_max + 1)]
    urls = [TERRARIUM_URL.format(z=zoom, x=x % n, y=min(max(y, 0), n - 1)) for x, y in coords]
    tiles = fetcher.get_many(urls, skip_errors=True, check=is_image)
    missing = sum(png is None for png in tiles)
    if missing == len(tiles):
        raise FetchError("No se pudo descargar ninguna baldosa de elevación")
    width, height = (tx_max - tx_min + 1) * 256, (ty_max - ty_min + 1) * 256
    mosaic = np.full((height, width), np.nan, dtype=np.float64)
    for (x, y), png in zip(coords, tiles):
        if png is not None:
            mosaic[(y - ty_min) * 256 : (y - ty_min + 1) * 256, (x - tx_min) * 256 : (x - tx_min + 1) * 256] = _decode(png)
    _repair_pits(mosaic)
    if missing:
        # Una baldosa que no llegó se rellena con la altura media del resto: un llano, no un precipicio.
        mosaic[np.isnan(mosaic)] = float(np.nanmean(mosaic))

    # Muestreo bilineal en centros de píxel.
    px = np.clip((tx - tx_min) * 256 - 0.5, 0, width - 1.001)
    py = np.clip((ty - ty_min) * 256 - 0.5, 0, height - 1.001)
    i, j = px.astype(np.int64), py.astype(np.int64)
    u, v = px - i, py - j
    return (
        mosaic[j, i] * (1 - u) * (1 - v)
        + mosaic[j, i + 1] * u * (1 - v)
        + mosaic[j + 1, i] * (1 - u) * v
        + mosaic[j + 1, i + 1] * u * v
    ), missing


def fetch_heightfield(
    fetcher: Fetcher,
    proj: Projection,
    x0: float,
    y0: float,
    nx: int,
    ny: int,
    dx: float,
    dy: float,
    smooth_m: float = 12.0,
    flatten: dict | None = None,
    building_heights: np.ndarray | None = None,
) -> HeightField:
    """Descarga la elevación y la remuestrea a la grilla local pedida."""
    zoom = zoom_for_resolution(proj.lat0, max(dx, 4.0), TERRARIUM_MAX_ZOOM, min_zoom=8)
    xs = x0 + np.arange(nx) * dx
    ys = y0 + np.arange(ny) * dy
    gx, gy = np.meshgrid(xs, ys)
    lat, lon = proj.to_geo(gx, gy)
    heights, missing = _sample_tiles(fetcher, lat, lon, zoom)
    if flatten and flatten.get("enabled", True):
        heights = flatten_false_relief(
            heights,
            max(dx, dy),
            float(flatten["window_m"]),
            float(flatten["max_slope_deg"]),
            bool(flatten.get("remove_dips", True)),
            building_heights if flatten.get("use_buildings", True) else None,
        )
    heights = _gaussian_blur(heights, smooth_m / max(dx, dy))
    hf = HeightField(x0, y0, dx, dy, heights)
    hf.missing_tiles = missing
    return hf


def sample_points(fetcher: Fetcher, proj: Projection, x, y, step: float = 4.0) -> np.ndarray:
    """Elevación cruda (sin suavizar ni aplanar) en puntos sueltos, con la misma fuente y zoom que ``fetch_heightfield``.

    No depende de qué cuadrado se esté generando: dos tramos vecinos de un corredor leen lo mismo en el mismo punto,
    aunque el punto quede fuera de su propio relieve (el perfil de un viaducto largo, por ejemplo)."""
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    zoom = zoom_for_resolution(proj.lat0, max(step, 4.0), TERRARIUM_MAX_ZOOM, min_zoom=8)
    lat, lon = proj.to_geo(x, y)
    lat, lon = np.atleast_1d(lat).ravel(), np.atleast_1d(lon).ravel()
    out = np.empty(len(lat))
    # De a una baldosa (y sus vecinas para el borde): una línea larga en diagonal no pide todo su rectángulo.
    tx, ty = lonlat_to_tile_frac(lat, lon, zoom)
    tile = np.floor(tx).astype(np.int64) * (1 << 30) + np.floor(ty).astype(np.int64)
    for key in np.unique(tile):
        sel = tile == key
        heights, missing = _sample_tiles(fetcher, lat[sel], lon[sel], zoom)
        if missing:
            raise FetchError("Faltan baldosas de elevación en esos puntos")
        out[sel] = heights
    return out.reshape(x.shape)


def flat_heightfield(x0: float, y0: float, nx: int, ny: int, dx: float, dy: float) -> HeightField:
    return HeightField(x0, y0, dx, dy, np.zeros((ny, nx)))


def street_ground(z, cell, built, streets):
    """Rebaja solo crestas urbanas rodeadas por calles más bajas en las cuatro direcciones."""
    roads = streets & ~built
    if roads.sum() < 20 or built.sum() < 4:
        return z
    # Dos perfiles ortogonales. Un lado del cerro que sigue subiendo, o una
    # ventana sin calles al otro lado, impide recortar la pendiente.
    along = max(2, round(105 / cell))
    across = max(1, round(40 / cell))
    inset = max(1, round(20 / cell))
    anchors = np.where(roads, z, np.inf)

    def minima(a, before, after, axis):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (before, after)
        data = np.pad(a, pad, constant_values=np.inf)
        return np.lib.stride_tricks.sliding_window_view(data, before + after + 1, axis=axis).min(axis=-1)

    sides = []
    for axis in (0, 1):
        band = minima(anchors, across, across, 1 - axis)
        for sign in (-1, 1):
            line = band if sign > 0 else np.flip(band, axis)
            low = minima(line, 0, along - inset, axis)
            low = np.roll(low, -inset, axis=axis)
            low.swapaxes(0, axis)[-inset:] = np.inf
            sides.append(low if sign > 0 else np.flip(low, axis))
    high, low = np.maximum.reduce(sides), np.minimum.reduce(sides)
    valid = built & (high < z - 8.0) & (high < low + 12)
    ridge = _slide(np.where(roads, z, -np.inf), 2 * along + 1, np.max)
    valid &= ridge < z + 18
    # Exigir una mancha continua de evidencia, no dos píxeles de una cima.
    valid &= _gaussian_blur(valid.astype(float), 12 / cell) >= 0.08
    if not valid.any():
        return z
    # La elevación se difumina hasta las calles contiguas. Solo extender
    # el ajuste una celda Terrarium y atenuarlo al salir de esa manzana.
    radius = max(1, round(36 / cell))
    ceiling = _slide(np.where(valid, high, np.inf), radius * 2 + 1, np.min)
    support = np.isfinite(ceiling)
    weight = _gaussian_blur(support.astype(float), 12 / cell)
    target = _gaussian_blur(np.where(support, ceiling, 0.0), 12 / cell)
    return z - np.maximum(0.0, weight * (z - 0.3) - target)


def correct_blocks(hf, buildings, roads):
    import shapely

    if not buildings or not roads:
        return
    y, x = np.indices(hf.heights.shape)
    x, y = hf.x0 + x * hf.dx, hf.y0 + y * hf.dy
    blocks = shapely.union_all(buildings)
    lanes = shapely.union_all(roads).buffer(max(3.5, hf.dx * 0.6))
    hf.heights = street_ground(hf.heights, hf.dx, shapely.contains_xy(blocks, x, y), shapely.contains_xy(lanes, x, y))
