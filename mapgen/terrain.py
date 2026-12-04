"""Elevación: teselas Terrarium (Mapzen/AWS Open Data) -> grilla de alturas."""

from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image

from .fetch import Fetcher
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
) -> HeightField:
    """Descarga la elevación y la remuestrea a la grilla local pedida."""
    zoom = zoom_for_resolution(proj.lat0, max(dx, 4.0), TERRARIUM_MAX_ZOOM, min_zoom=8)
    xs = x0 + np.arange(nx) * dx
    ys = y0 + np.arange(ny) * dy
    gx, gy = np.meshgrid(xs, ys)
    lat, lon = proj.to_geo(gx, gy)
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
    tiles = fetcher.get_many(urls)
    width, height = (tx_max - tx_min + 1) * 256, (ty_max - ty_min + 1) * 256
    mosaic = np.zeros((height, width), dtype=np.float64)
    for (x, y), png in zip(coords, tiles):
        mosaic[(y - ty_min) * 256 : (y - ty_min + 1) * 256, (x - tx_min) * 256 : (x - tx_min + 1) * 256] = _decode(png)

    # Muestreo bilineal en centros de píxel.
    px = np.clip((tx - tx_min) * 256 - 0.5, 0, width - 1.001)
    py = np.clip((ty - ty_min) * 256 - 0.5, 0, height - 1.001)
    i, j = px.astype(np.int64), py.astype(np.int64)
    u, v = px - i, py - j
    heights = (
        mosaic[j, i] * (1 - u) * (1 - v)
        + mosaic[j, i + 1] * u * (1 - v)
        + mosaic[j + 1, i] * (1 - u) * v
        + mosaic[j + 1, i + 1] * u * v
    )
    heights = _gaussian_blur(heights, smooth_m / max(dx, dy))
    return HeightField(x0, y0, dx, dy, heights)


def flat_heightfield(x0: float, y0: float, nx: int, ny: int, dx: float, dy: float) -> HeightField:
    return HeightField(x0, y0, dx, dy, np.zeros((ny, nx)))
