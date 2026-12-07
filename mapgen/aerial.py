"""Perspectiva aérea: lo lejano más claro, más azul y menos saturado que lo cercano.

Entre el ojo y un cerro a 30 km hay kilómetros de aire. Las moléculas del aire dispersan sobre todo el azul
(Rayleigh): lo lejano se aclara y se azula aunque el aire esté limpio. El polvo, el smog y la humedad (aerosoles)
agregan su propio velo, del color de la bruma, y apagan los colores. Los aerosoles viven sobre todo en la capa
baja del aire («capa de mezcla», de unos cientos de metros a un par de kilómetros): las cumbres que asoman sobre
ella se ven más nítidas que el valle.

Este módulo saca, de los datos de cielo y bruma de ``mapgen.atmosphere``, los parámetros de niebla de distancia
que el complemento de Godot aplica en el ``WorldEnvironment`` (``mapgen_environment.gd``) y el color que la
lejanía (``mapgen.backdrop`` y ``mapgen.skyline``) lleva ya horneado:

* **Densidad** de la niebla (por metro), del alcance de la vista que ya considera la ciudad (cuánto hay
  construido y qué tan alto), el valle, el mar, el clima y la altura sobre el mar.
* **Humedad** del aire: la del clima mezclada con la que corresponde a la latitud (trópico húmedo, franja seca
  de los 20–30°, latitudes medias húmedas, polos secos).
* **Color**: el del cielo cerca del horizonte, de azulado (aire limpio) al color de la bruma (aire turbio).
* **Altura**: la cima de la capa de mezcla (más gruesa con calor, polvo y ciudad; aplastada en los valles con
  inversión térmica y en invierno) y una niebla baja que llena los bajos (valles, ríos, costa) con aire húmedo.
* **Perspectiva aérea** (cuánto de la niebla toma el color del cielo), **desaturación** de lo lejano y cuánto
  dispersa la luz del sol.

Todo determinista (mismos datos, mismos parámetros) y configurable en las reglas (``aerial``).
"""

from __future__ import annotations

import math

import numpy as np

# Horizonte de un cielo limpio de día (el mismo que usa ``mapgen_environment.gd``) y el azul que la dispersión de
# Rayleigh le da a lo lejano (sRGB, 0..1).
CLEAR_HORIZON = np.array([0.62, 0.72, 0.84])
RAYLEIGH_BLUE = np.array([0.56, 0.68, 0.86])
LUMA = np.array([0.2126, 0.7152, 0.0722])


def zonal_humidity(lat: float) -> float:
    """Humedad típica del aire (0..1) a esa latitud, sin saber nada más del lugar: alta en el ecuador (la zona de
    convergencia), baja en la franja de los desiertos subtropicales (20–30°), otra vez alta en las latitudes
    medias (los frentes de los 45–60°) y baja hacia los polos (aire muy frío, poca agua)."""
    a = abs(float(lat))
    tropic = math.exp(-((a / 12.0) ** 2))
    subtropic = math.exp(-(((a - 25.0) / 9.0) ** 2))
    midlat = math.exp(-(((a - 52.0) / 12.0) ** 2))
    return float(np.clip(0.55 + 0.35 * tropic - 0.25 * subtropic + 0.2 * midlat - 0.25 * np.clip((a - 65.0) / 20.0, 0.0, 1.0), 0.1, 0.95))


def _srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1.0 / 2.4) - 0.055)


def params(atmo: dict, elevation: float, rules: dict) -> dict | None:
    """Parámetros de perspectiva aérea a partir de los datos de ``mapgen.atmosphere.describe`` (con su ``haze``).

    ``elevation`` es la altura sobre el mar del origen. ``None`` si las reglas la apagan o no hay bruma."""
    cfg = rules.get("aerial") or {}
    haze = atmo.get("haze") if atmo else None
    if not cfg.get("enabled", True) or not haze:
        return None
    lat = float(atmo.get("latitude", 0.0))
    vis = float(haze["visibility_m"])
    city, shut, dust = float(haze.get("city", 0.0)), float(haze.get("basin", 0.0)), float(haze.get("dust", 0.0))
    smog = float(haze.get("smog", 0.0))
    zonal = zonal_humidity(lat)
    w = float(cfg.get("latitude_weight", 0.35))
    humid = float(np.clip((1.0 - w) * float(haze.get("humidity", 0.5)) + w * zonal, 0.0, 1.0))
    if haze.get("coast"):
        humid = max(humid, 0.7)
    murk = float(np.clip(1.0 - vis / (float(cfg.get("clear_visibility_km", 120.0)) * 1000.0), 0.0, 1.0))
    winter = 0.5
    month = int(atmo.get("month") or 0)
    if month:
        winter = 0.5 * (1.0 + math.cos(2.0 * math.pi * (month - (1 if lat >= 0 else 7)) / 12.0))

    # Densidad: la extinción de Koschmieder de la bruma (ya con ciudad, valle, mar, clima y altura), escalada.
    density = float(haze["extinction_per_m"]) * float(cfg.get("density_scale", 1.0))

    # Color: el horizonte del cielo limpio, que se vuelve del color de la bruma mientras más turbio el aire.
    tint = np.asarray(haze.get("colour", CLEAR_HORIZON), dtype=np.float64)
    amount = 0.25 + 0.6 * murk  # igual que el cielo de Godot: el horizonte toma el color de la bruma
    colour = CLEAR_HORIZON * (1.0 - amount) + tint * amount

    # Capa de mezcla: más gruesa con calor seco (polvo) y ciudad, más delgada en valles cerrados en invierno.
    top = float(cfg.get("layer_top_m", 1200.0))
    top *= 1.0 + 0.6 * dust + 0.25 * city - 0.15 * humid
    top *= 1.0 - 0.55 * shut * (0.4 + 0.6 * winter)
    top = float(np.clip(top, cfg.get("min_layer_m", 250.0), cfg.get("max_layer_m", 3000.0)))

    # Niebla baja: llena los bajos bajo el origen con aire húmedo. Godot la suma por altura (no por distancia),
    # por eso empieza unos metros bajo el suelo del mapa: lo que está cerca y al nivel de la calle queda limpio.
    ground_density = float(cfg.get("ground_fog", 0.0012)) * humid**2 * (1.0 + 0.5 * bool(haze.get("coast"))) * (0.6 + 0.8 * winter)
    ground_density *= 1.0 / (1.0 + max(0.0, elevation) / 1500.0)  # en altura el aire es más seco
    ground = {"height_m": -float(cfg.get("ground_fog_clearance_m", 60.0)), "density_per_m": round(ground_density, 6)}

    # Perspectiva aérea: con aire limpio la niebla es el azul del cielo; con aire turbio, el velo plano de la bruma.
    aerial = float(np.clip(cfg.get("aerial_perspective", 0.75) - 0.4 * murk, 0.2, 1.0))
    desat = float(np.clip(cfg.get("far_desaturation", 0.35) * (0.6 + 0.6 * murk + 0.4 * humid + 0.3 * smog), 0.0, 0.85))
    desat_m = float(cfg.get("desaturation_distance", 0.4)) * vis
    scatter = float(np.clip(0.06 + 0.25 * max(humid - 0.4, 0.0) + 0.2 * dust + 0.15 * smog, 0.0, 0.5))
    return {
        "version": 1,
        "density_per_m": round(density, 8),
        "colour": [round(float(c), 3) for c in np.clip(colour, 0.0, 1.0)],
        "humidity": round(humid, 3),
        "zonal_humidity": round(zonal, 3),
        "layer_top_m": round(top, 1),
        "scale_height_m": float(cfg.get("scale_height_m", 1200.0)),
        "ground_fog": ground,
        "aerial_perspective": round(aerial, 3),
        "desaturation": round(desat, 3),
        "desaturation_distance_m": round(desat_m, 1),
        "sun_scatter": round(scatter, 3),
        "rayleigh_per_m": float(cfg.get("rayleigh_per_m", 1.2e-5)),
        "bake": float(cfg.get("bake", 0.0)),
        "max": float(cfg.get("max", 0.8)),
    }


def path_factor(z: np.ndarray, top: float, scale: float) -> np.ndarray:
    """Fracción de la bruma de la capa baja que cruza la mirada desde el origen hasta un punto a ``z`` metros
    sobre él: 1 si el punto está dentro de la capa; menos si asoma sobre ella (la densidad cae con ``scale``)."""
    z = np.maximum(np.asarray(z, dtype=np.float64), 0.0)
    above = np.maximum(z - top, 0.0)
    inside = np.where(z > top, top / np.maximum(z, 1e-6), 1.0)
    thin = np.where(above > 1e-6, scale / np.maximum(above, 1e-6) * (1.0 - np.exp(-above / scale)), 1.0)
    return inside + (1.0 - inside) * thin


def fade(colours: np.ndarray, dist: np.ndarray, z: np.ndarray | float, p: dict, linear: bool = True) -> np.ndarray:
    """Colores (N, 3) de algo que está a ``dist`` metros y ``z`` metros sobre el origen, vistos a través del aire:
    menos saturados, más azules (Rayleigh) y del color de la bruma (aerosoles, ralos sobre la capa de mezcla).

    ``linear``: los colores vienen y vuelven en lineal (los de vértice de glTF); si no, en sRGB (los de una foto).
    El motor (Godot) suma su propia niebla encima: aquí va solo una parte (``bake``) de la bruma, más el azul y la
    pérdida de color que la niebla del motor no hace."""
    c = np.asarray(colours, dtype=np.float64)
    c = c if linear else _srgb_to_linear(c)
    d = np.maximum(np.asarray(dist, dtype=np.float64), 0.0)
    zz = np.broadcast_to(np.asarray(z, dtype=np.float64), d.shape)
    aer = 1.0 - np.exp(-p["density_per_m"] * p["bake"] * d * path_factor(zz, p["layer_top_m"], p["scale_height_m"]))
    ray = 1.0 - np.exp(-p["rayleigh_per_m"] * d)
    cap = p["max"]
    aer, ray = (aer * cap)[..., None], (ray * cap)[..., None]
    grey = (c @ LUMA)[..., None]
    lost = p["desaturation"] * (1.0 - (1.0 - aer) * (1.0 - ray))
    c = c * (1.0 - lost) + grey * lost
    c = c * (1.0 - ray) + _srgb_to_linear(RAYLEIGH_BLUE) * ray
    c = c * (1.0 - aer) + _srgb_to_linear(p["colour"]) * aer
    return (c if linear else _linear_to_srgb(c)).astype(np.float32)


def default(rules: dict | None = None, latitude: float = 0.0) -> dict:
    """Parámetros para cuando no hay datos de bruma del lugar (la lejanía de un corredor sin tramos): aire de
    35 km de alcance, color azulado."""
    from .rules import load_rules

    rules = rules or load_rules()
    haze = {"visibility_m": 35000.0, "extinction_per_m": 3.912 / 35000.0, "colour": [0.72, 0.78, 0.86], "humidity": 0.5}
    return params({"latitude": latitude, "haze": haze}, 0.0, {**rules, "aerial": {**(rules.get("aerial") or {}), "enabled": True}})


def fade_image(jpeg: bytes, heights: np.ndarray, rect, datum: float, dist_of, p: dict, coarse: int = 96) -> bytes:
    """La foto satelital de la lejanía (JPEG de ``rect``, arriba el norte) vista a través del aire: cada píxel con
    ``fade`` según su distancia (``dist_of(x, y)``, vectorizada) y su altura (la grilla ``heights[j, i]`` del
    mismo rectángulo, con j hacia el norte). Se calcula en una grilla gruesa y se estira a la foto."""
    from io import BytesIO

    from PIL import Image

    img = Image.open(BytesIO(jpeg)).convert("RGB")
    w, h = img.size
    x0, y0, x1, y1 = rect
    gx, gy = np.meshgrid(np.linspace(x0, x1, coarse), np.linspace(y1, y0, coarse))  # fila 0 = norte
    dist = np.asarray(dist_of(gx.ravel(), gy.ravel()), dtype=np.float64).reshape(coarse, coarse)
    ny, nx = heights.shape
    ii = np.clip(np.round((gx - x0) / (x1 - x0) * (nx - 1)).astype(int), 0, nx - 1)
    jj = np.clip(np.round((gy - y0) / (y1 - y0) * (ny - 1)).astype(int), 0, ny - 1)
    z = np.nan_to_num(np.asarray(heights, dtype=np.float64)[jj, ii] - datum)

    def stretch(a):
        return np.asarray(Image.fromarray(a.astype(np.float32), mode="F").resize((w, h), Image.BILINEAR), dtype=np.float64)

    dist, z = stretch(dist), stretch(z)
    pix = np.asarray(img, dtype=np.uint8).copy()
    for r in range(0, h, 256):  # por bandas: una foto de 4096 px en float64 de una vez no cabe en una máquina chica
        band = pix[r : r + 256].astype(np.float64) / 255.0
        out = fade(band.reshape(-1, 3), dist[r : r + 256].ravel(), z[r : r + 256].ravel(), p, linear=False)
        pix[r : r + 256] = np.clip(out.reshape(band.shape) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    buf = BytesIO()
    Image.fromarray(pix).save(buf, "JPEG", quality=85)
    return buf.getvalue()
