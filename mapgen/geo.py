"""Proyección local y matemática de teselas.

Sistema local, en metros, con origen en el punto elegido:
``x`` hacia el este, ``y`` hacia el norte, ``z`` hacia arriba.
Es una proyección equirectangular; el error es despreciable a pocos
kilómetros del origen, que es el tamaño de mapa al que apunta la herramienta.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EARTH_RADIUS = 6378137.0


@dataclass(frozen=True)
class Projection:
    lat0: float
    lon0: float

    @property
    def _kx(self) -> float:
        return math.radians(1.0) * EARTH_RADIUS * math.cos(math.radians(self.lat0))

    @property
    def _ky(self) -> float:
        return math.radians(1.0) * EARTH_RADIUS

    def to_local(self, lat, lon):
        """(lat, lon) en grados -> (x, y) en metros. Acepta escalares o arrays."""
        x = (np.asarray(lon, dtype=np.float64) - self.lon0) * self._kx
        y = (np.asarray(lat, dtype=np.float64) - self.lat0) * self._ky
        return x, y

    def to_geo(self, x, y):
        """(x, y) en metros -> (lat, lon) en grados."""
        lon = np.asarray(x, dtype=np.float64) / self._kx + self.lon0
        lat = np.asarray(y, dtype=np.float64) / self._ky + self.lat0
        return lat, lon


def lonlat_to_tile_frac(lat, lon, zoom: int):
    """(lat, lon) -> coordenadas fraccionarias de tesela (x, y) en Web Mercator."""
    n = 2.0**zoom
    lat_r = np.radians(np.clip(np.asarray(lat, dtype=np.float64), -85.0511, 85.0511))
    x = (np.asarray(lon, dtype=np.float64) + 180.0) / 360.0 * n
    y = (1.0 - np.arcsinh(np.tan(lat_r)) / math.pi) / 2.0 * n
    return x, y


def meters_per_pixel(lat: float, zoom: int, tile_size: int = 256) -> float:
    return 2 * math.pi * EARTH_RADIUS * math.cos(math.radians(lat)) / (tile_size * 2**zoom)


def zoom_for_resolution(lat: float, target_m_per_px: float, max_zoom: int, min_zoom: int = 1) -> int:
    """Menor zoom cuya resolución es igual o mejor que la pedida."""
    for z in range(min_zoom, max_zoom + 1):
        if meters_per_pixel(lat, z) <= target_m_per_px:
            return z
    return max_zoom
