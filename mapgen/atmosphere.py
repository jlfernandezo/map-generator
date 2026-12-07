"""Cielo y bruma del lugar: nubes y aire con la cantidad de polvo, humedad y smog que se esperan ahí.

Un .glb no lleva cielo ni niebla, pero sí puede llevar datos. Este módulo calcula, sin descargar nada más que
(si se puede) un relieve grueso alrededor, cómo se ve el aire del punto elegido:

* **Nubes.** Cobertura (fracción del cielo) y tipo (``cumulus``, ``stratus``, ``cirrus``) según el clima de
  ``mapgen.climate`` y la estación: en clima mediterráneo o templado llueve en invierno, en la sabana y el
  trópico en verano. Sin mes (``month`` = 0) se usa el promedio del año.
* **Bruma.** Visibilidad (km) del aire limpio de ese clima, que baja con el polvo de los climas secos, la humedad
  junto al mar, el tamaño de la ciudad (lo construido) y los valles cerrados por cerros (inversión térmica, más
  fuerte en invierno), y que sube con la altura. También su color: azulado si el aire es limpio, blanquecino si
  es húmedo, ocre con polvo y pardo grisáceo con smog.

Lo leen el complemento de Godot (``mapgen_environment.gd``: cielo con nubes, niebla y lejanía tintada) y el visor
web. Va en el ``.json`` del mapa (``atmosphere``) y en un nodo vacío ``MapgenAtmosphere`` del ``.glb``, con
los datos en sus ``extras`` (Godot los guarda como metadato). Todo se puede cambiar o apagar en las reglas
(``atmosphere``). Mismo lugar, mismas opciones: mismo cielo (la semilla sale de las coordenadas).
"""

from __future__ import annotations

import math
import zlib

import numpy as np

from .gltf import Node

NODE = "MapgenAtmosphere"
KEY = "mapgen_atmosphere"

# Colores de la bruma (RGB, 0..1).
CLEAN = np.array([0.70, 0.79, 0.90])  # aire limpio y seco: el azul del cielo baja hasta el horizonte
HUMID = np.array([0.84, 0.87, 0.90])  # humedad y sal: blanquecino
DUST = np.array([0.83, 0.76, 0.63])  # polvo del desierto o la estepa: ocre
SMOG = np.array([0.72, 0.68, 0.62])  # ciudad grande en un valle: pardo grisáceo

# Climas que llueven en el verano local (monzón, sabana); los demás, en invierno.
SUMMER_WET = ("tropical_wet", "tropical_dry", "arid_hot")


def wetness(lat: float, month: int, code: str) -> float:
    """0 en lo más seco del año, 1 en lo más lluvioso; 0,5 sin mes (promedio del año)."""
    if not month:
        return 0.5
    winter_month = 1 if lat >= 0 else 7
    winter = 0.5 * (1.0 + math.cos(2.0 * math.pi * (month - winter_month) / 12.0))  # 1 en pleno invierno
    if abs(lat) < 5.0:
        return 0.5  # en el ecuador casi no hay estaciones
    return 1.0 - winter if code in SUMMER_WET else winter


def winterness(lat: float, month: int) -> float:
    """1 en pleno invierno local, 0 en pleno verano, 0,5 sin mes."""
    if not month:
        return 0.5
    return 0.5 * (1.0 + math.cos(2.0 * math.pi * (month - (1 if lat >= 0 else 7)) / 12.0))


def declination(month: int) -> float:
    """Declinación del sol a mediados del mes (grados): +23,4 en junio, -23,4 en diciembre; 0 sin mes."""
    if not month:
        return 0.0
    day = (month - 1) * 30.4 + 15.0
    return round(-23.44 * math.cos(2.0 * math.pi * (day + 10.0) / 365.0), 1)


def basin(heights: np.ndarray, step: float, centre_height: float, rise: float = 250.0, inner_m: float = 3000.0) -> float:
    """Cuánto encierran los cerros al punto (0..1): fracción de las direcciones en que, más allá de ``inner_m``,
    el terreno sube ``rise`` metros o más sobre el centro. Un valle cerrado (inversión térmica) da cerca de 1."""
    ny, nx = heights.shape
    if nx < 3 or ny < 3:
        return 0.0
    cy, cx = (ny - 1) / 2.0, (nx - 1) / 2.0
    jj, ii = np.mgrid[0:ny, 0:nx]
    dist = np.hypot((ii - cx) * step, (jj - cy) * step)
    ang = np.arctan2(jj - cy, ii - cx)
    sectors = 16
    sector = ((ang + math.pi) / (2.0 * math.pi) * sectors).astype(int) % sectors
    far = dist >= inner_m
    closed = 0
    for k in range(sectors):
        sel = far & (sector == k)
        if sel.any() and float(np.nanmax(heights[sel])) >= centre_height + rise:
            closed += 1
    return closed / sectors


def probe_basin(fetcher, proj, radius_m: float, step_m: float = 2000.0) -> float | None:
    """``basin`` con un relieve grueso de ``radius_m`` alrededor del origen; None si no se pudo bajar."""
    if radius_m <= 0:
        return None
    from .fetch import FetchError
    from .terrain import fetch_heightfield

    n = int(math.ceil(2.0 * radius_m / step_m)) + 1
    try:
        field = fetch_heightfield(fetcher, proj, -radius_m, -radius_m, n, n, step_m, step_m, 0.0, None, None)
    except (FetchError, ValueError, OSError):
        return None
    if getattr(field, "missing_tiles", 0):
        return None
    heights = np.asarray(field.heights, dtype=np.float64)
    centre = float(heights[(n - 1) // 2, (n - 1) // 2])
    return basin(heights, step_m, centre, inner_m=min(3000.0, radius_m * 0.25))


def urban_index(built_fraction: float, mean_height: float, urban: bool) -> float:
    """Tamaño de la ciudad (0..1) visto desde el mapa: cuánto suelo está construido y qué tan alto."""
    if not urban:
        return 0.0
    return float(np.clip(0.7 * np.clip(built_fraction / 0.35, 0.0, 1.0) + 0.3 * np.clip(mean_height / 30.0, 0.0, 1.0), 0.0, 1.0))


def _fit_depth_fog(extinction: float, cap: float) -> dict:
    """Niebla por tramos para motores con «niebla de profundidad» (Godot): ``cap`` · (d / end) ^ curve.

    Se ajusta a una niebla exponencial con tope, ``cap`` · (1 - e^(-extinction·d / cap)): de cerca crece como la
    real, y de lejos no tapa todo: los cerros a 40 km quedan tintados, no borrados."""
    reach = 4.0 * cap / extinction
    d = np.linspace(0.0, reach, 160)
    target = cap * (1.0 - np.exp(-extinction * d / cap))
    best = (1e9, reach, 1.0)
    for end in np.linspace(0.4, 3.0, 27) * cap / extinction:
        for curve in np.linspace(0.45, 1.2, 16):
            approx = cap * np.clip(d / end, 0.0, 1.0) ** curve
            err = float(np.mean((approx - target) ** 2))
            if err < best[0]:
                best = (err, float(end), float(curve))
    return {"begin_m": 0.0, "end_m": round(best[1], 1), "curve": round(best[2], 3), "max": round(cap, 3)}


def describe(lat: float, lon: float, elevation: float, climate_code: str, rules: dict, *, urban: bool = False,
             built_fraction: float = 0.0, mean_height: float = 0.0, coast: bool = False, enclosed: float | None = None,
             seed: int = 1) -> dict | None:  # fmt: skip
    """Cielo y bruma del lugar (ver el docstring del módulo); ``None`` si las reglas lo apagan."""
    cfg = rules.get("atmosphere") or {}
    if not cfg.get("enabled", True) or not (cfg.get("clouds", True) or cfg.get("haze", True)):
        return None
    table = cfg.get("climates") or {}
    row = table.get(climate_code) or table.get("temperate") or {}
    month = int(cfg.get("month") or 0)
    if month and not 1 <= month <= 12:
        raise ValueError(f"Mes fuera de rango: {month} (1 a 12, o 0 para el promedio del año)")
    rng = np.random.default_rng([seed, zlib.crc32(f"{round(lat, 2)},{round(lon, 2)}".encode())])
    wet = wetness(lat, month, climate_code)
    winter = winterness(lat, month)
    reasons: list[str] = []
    out: dict = {"version": 1, "latitude": round(lat, 4), "month": month, "sun_declination": declination(month),
                 "climate": climate_code, "seed": int(rng.integers(0, 2**31 - 1))}  # fmt: skip

    if cfg.get("clouds", True):
        dry_cover, wet_cover = row.get("cover", (0.3, 0.6))
        cover = float(dry_cover + (wet_cover - dry_cover) * wet)
        cover = float(np.clip(cover + rng.uniform(-1.0, 1.0) * cfg.get("cover_jitter", 0.06), 0.0, 1.0))
        kinds = row.get("kind", {"dry": "cumulus", "wet": "stratus"})
        kind = kinds["wet"] if wet > 0.55 else kinds["dry"]
        if cover >= cfg.get("overcast", 0.8):
            kind = "stratus"  # cielo cubierto: una capa pareja
        elif cover <= 0.12 and kind == "stratus":
            kind = "cirrus"  # poca nube en una capa: velos altos
        out["clouds"] = {
            "coverage": round(cover, 3),
            "kind": kind,
            "wind_deg": round(float(rng.uniform(0.0, 360.0)), 1),  # hacia dónde se estiran y se mueven
            "scale": round(float(rng.uniform(0.85, 1.15)), 3),
            "sun_dimming": round(float(np.clip(0.75 * cover**2, 0.0, 0.7)), 3),  # cuánto tapan el sol en promedio
        }
        reasons.append(f"nubes {kind}: {cover:.0%} del cielo ({'promedio del año' if not month else f'mes {month}'})")

    if cfg.get("haze", True):
        vis = float(row.get("visibility_km", 40.0))
        dust = float(row.get("dust", 0.0))
        humid = float(row.get("humidity", 0.5))
        city = urban_index(built_fraction, mean_height, urban)
        shut = float(enclosed or 0.0)
        if coast:
            vis *= 1.0 - cfg.get("coastal_haze", 0.2)
            humid = max(humid, 0.75)
            reasons.append("junto al mar: aire húmedo, bruma blanquecina")
        if city > 0:
            vis *= 1.0 - cfg.get("urban_haze", 0.45) * city
            reasons.append(f"ciudad ({city:.0%} de lo que se considera una gran ciudad): smog")
        # Valle cerrado: el aire queda atrapado bajo la inversión térmica, sobre todo en invierno y si hay ciudad.
        trap = shut * (0.55 + 0.9 * (winter - 0.5)) * (0.4 + 0.6 * city)
        if trap > 0.05:
            vis *= 1.0 - cfg.get("basin_haze", 0.45) * min(1.0, trap)
            reasons.append(f"valle cerrado por cerros en el {shut:.0%} de las direcciones: el aire se estanca")
        vis *= 1.0 + max(0.0, elevation) / 1000.0 * cfg.get("altitude_clearing", 0.35)
        vis = float(np.clip(vis * (1.0 + rng.uniform(-1.0, 1.0) * 0.05), cfg.get("min_visibility_km", 6.0), cfg.get("max_visibility_km", 150.0)))
        smog = float(np.clip(city * (0.4 + 0.6 * shut), 0.0, 1.0))
        weights = np.array([1.0 - 0.7 * dust, humid * 0.9, dust, smog * 2.0])
        colour = (weights @ np.stack([CLEAN, HUMID, DUST, SMOG])) / weights.sum()
        extinction = 3.912 / (vis * 1000.0)  # Koschmieder: a la visibilidad queda un 2 % de contraste
        # Tope de la niebla: la lejanía queda tintada (más mientras más turbio el aire), nunca borrada del todo.
        cap = float(np.clip(0.5 + 0.35 * (1.0 - vis / cfg.get("max_visibility_km", 150.0)), 0.5, 0.85))
        out["haze"] = {
            "visibility_m": round(vis * 1000.0, 1),
            "extinction_per_m": round(extinction, 8),
            "colour": [round(float(c), 3) for c in colour],
            "dust": round(dust, 3),
            "humidity": round(humid, 3),
            "smog": round(smog, 3),
            "city": round(city, 3),
            "basin": round(shut, 3),
            "coast": bool(coast),
            "depth_fog": _fit_depth_fog(extinction, cap),
        }
        reasons.append(f"visibilidad unos {vis:.0f} km")
        from .aerial import params as aerial_params

        aerial = aerial_params(out, elevation, rules)  # niebla de distancia y perspectiva aérea (ver ``mapgen.aerial``)
        if aerial:
            out["aerial"] = aerial
    out["why"] = reasons
    return out


def node(data: dict) -> Node:
    """Nodo vacío del .glb con los datos en sus ``extras`` (Godot: metadato ``extras``; three.js: ``userData``)."""
    return Node(NODE, extras={KEY: data})
