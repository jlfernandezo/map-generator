"""Imagen satelital: mosaico de teselas XYZ recortado a un rectángulo local."""

from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image

from .fetch import FetchError, Fetcher, is_image
from .geo import Projection, lonlat_to_tile_frac, meters_per_pixel

PROVIDERS = {
    "esri": {
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "max_zoom": 19,
        "attribution": "Imagery © Esri, Maxar, Earthstar Geographics, and the GIS User Community",
    },
}


def _is_placeholder(img: Image.Image) -> bool:
    """Detecta la tesela gris «Map data not yet available» de zooms sin cobertura."""
    arr = np.asarray(img.convert("RGB").resize((32, 32)), dtype=np.float64)
    channel_spread = np.abs(arr[..., 0] - arr[..., 1]).mean() + np.abs(arr[..., 1] - arr[..., 2]).mean()
    return channel_spread < 1.5 and arr.std() < 12 and 170 < arr.mean() < 235


class Imagery:
    def __init__(self, fetcher: Fetcher, proj: Projection, url: str, max_zoom: int, attribution: str = ""):
        self.fetcher, self.proj = fetcher, proj
        self.url, self.max_zoom, self.attribution = url, max_zoom, attribution

    def pick_zoom(self, resolution: float, probe_xy: tuple[float, float] = (0.0, 0.0)) -> int:
        """Zoom para la resolución pedida (m/píxel), bajando si no hay cobertura."""
        zoom = self.max_zoom
        for z in range(10, self.max_zoom + 1):
            if meters_per_pixel(self.proj.lat0, z) <= resolution:
                zoom = z
                break
        lat, lon = self.proj.to_geo(*probe_xy)
        while zoom > 12:
            tx, ty = lonlat_to_tile_frac(lat, lon, zoom)
            try:
                data = self.fetcher.get(self.url.format(z=zoom, x=int(tx), y=int(ty)), allow_404=True, check=is_image)
            except FetchError:
                data = None
            if data is not None and not _is_placeholder(Image.open(io.BytesIO(data))):
                break
            zoom -= 1
        return zoom

    def crop(self, x0: float, y0: float, x1: float, y1: float, zoom: int, max_px: int = 4096) -> Image.Image:
        """Imagen del rectángulo local; arriba es el norte (y1), izquierda el oeste (x0)."""
        lat_n, lon_w = self.proj.to_geo(x0, y1)
        lat_s, lon_e = self.proj.to_geo(x1, y0)
        fx0, fy0 = lonlat_to_tile_frac(lat_n, lon_w, zoom)
        fx1, fy1 = lonlat_to_tile_frac(lat_s, lon_e, zoom)
        tx0, ty0 = int(math.floor(fx0)), int(math.floor(fy0))
        tx1, ty1 = int(math.floor(fx1)), int(math.floor(fy1))
        n = 2**zoom
        coords = [(x, y) for y in range(ty0, ty1 + 1) for x in range(tx0, tx1 + 1)]
        urls = [self.url.format(z=zoom, x=x % n, y=y) for x, y in coords]
        tiles = self.fetcher.get_many(urls, allow_404=True, check=is_image)
        mosaic = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256), (90, 90, 90))
        for (x, y), data in zip(coords, tiles):
            if data is None:
                continue
            tile = Image.open(io.BytesIO(data)).convert("RGB")
            if tile.size != (256, 256):
                tile = tile.resize((256, 256), Image.LANCZOS)
            mosaic.paste(tile, ((x - tx0) * 256, (y - ty0) * 256))
        box = ((fx0 - tx0) * 256, (fy0 - ty0) * 256, (fx1 - tx0) * 256, (fy1 - ty0) * 256)
        width = max(16, int(round(box[2] - box[0])))
        # El alto sigue la proporción del rectángulo local, no la de Mercator (difieren unas milésimas): así un
        # cuadrado local sale siempre cuadrado y calza con las grillas que se pintan encima.
        height = max(16, int(round(width * (y1 - y0) / (x1 - x0))))
        scale = min(1.0, max_px / max(width, height))
        size = (max(16, int(round(width * scale))), max(16, int(round(height * scale))))
        return mosaic.resize(size, Image.LANCZOS, box=box)
