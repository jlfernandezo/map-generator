"""Fotos a nivel de calle como referencia: de ellas sale el color real de cada fachada.

Fuentes: Panoramax (abierta, sin clave) y Mapillary (con un token gratuito).
Para cada foto se sabe dónde estaba la cámara y hacia dónde miraba; con eso se
calcula qué edificio aparece en cada columna de la imagen y se toma su color.
"""

from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass

import numpy as np
import shapely
from PIL import Image
from shapely.geometry import Point

from .fetch import FetchError, Fetcher
from .geo import Projection

PANORAMAX_URL = "https://api.panoramax.xyz/api/search?bbox={w:.6f},{s:.6f},{e:.6f},{n:.6f}&limit={limit}"
MAPILLARY_URL = (
    "https://graph.mapillary.com/images?fields=id,computed_geometry,geometry,computed_compass_angle,"
    "compass_angle,camera_type,thumb_1024_url&bbox={w:.6f},{s:.6f},{e:.6f},{n:.6f}&limit={limit}"
)
CAMERA_HEIGHT = 2.2
MAX_DISTANCE = 45.0


@dataclass
class Photo:
    source: str
    id: str
    x: float
    y: float
    heading: float  # rumbo de la cámara en grados: 0 = norte, 90 = este
    fov: float  # campo de visión horizontal; 360 = panorámica equirectangular
    image_url: str
    page_url: str = ""
    license: str = ""
    producer: str = ""
    panorama_url: str = ""  # una miniatura puede ser un recorte en perspectiva de la esfera


def sd_url(row):
    """Canonical SD derivative for a validated Panoramax UUID."""
    from uuid import UUID

    key = str(UUID(row["id"]))
    parts = "/".join([key[i : i + 2] for i in range(0, 8, 2)] + [key[9:], "sd.jpg"])
    return "https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/" + parts


def panorama_pixels(shape, rays, heading, z):
    """East/north vectors, clockwise degrees and heights relative to the camera."""
    h, w = shape[:2]
    yaw = np.arctan2(rays[:, 0], rays[:, 1]) - np.radians(heading)
    col = w * ((0.5 + yaw / (2 * np.pi)) % 1)
    row = h * (0.5 - np.arctan2(z, np.linalg.norm(rays, axis=1)) / np.pi)
    return col, row


def panorama_strip(image, rays, heading, heights, *, nearest=False):
    x, y = panorama_pixels(image.shape, rays, heading, np.asarray(heights)[:, None] - CAMERA_HEIGHT)
    if nearest:
        x, y = np.rint(x), np.rint(y)
    return image[np.clip(y.astype(int), 0, image.shape[0] - 1), x.astype(int) % image.shape[1]]


def search_panoramax(fetcher: Fetcher, proj: Projection, south, west, north, east, limit: int = 1000) -> list[Photo]:
    raw = fetcher.get(PANORAMAX_URL.format(w=west, s=south, e=east, n=north, limit=limit))
    photos = []
    for feat in json.loads(raw).get("features", []):
        props, assets = feat.get("properties", {}), feat.get("assets", {})
        coords = (feat.get("geometry") or {}).get("coordinates")
        heading = props.get("view:azimuth")
        asset = assets.get("thumb") or assets.get("sd")
        if not coords or heading is None or not asset:
            continue
        fov = (props.get("pers:interior_orientation") or {}).get("field_of_view") or 70
        # Panoramax recorta la miniatura a una vista frontal incluso en cámaras 360°.
        if float(fov) >= 300:
            asset = assets.get("sd") or asset
        x, y = proj.to_local(coords[1], coords[0])
        page = next((link["href"] for link in feat.get("links", []) if link.get("rel") == "self"), "")
        photos.append(Photo("panoramax", str(feat.get("id")), float(x), float(y), float(heading), float(fov), asset["href"], page, props.get("license") or "", props.get("geovisio:producer") or "",
                            panorama_url=(assets.get("sd") or {}).get("href", "") if float(fov) >= 300 else ""))
    return photos


def search_mapillary(fetcher: Fetcher, proj: Projection, south, west, north, east, token: str, limit: int = 2000) -> list[Photo]:
    url = MAPILLARY_URL.format(w=west, s=south, e=east, n=north, limit=limit)
    raw = fetcher.get(url, headers={"Authorization": f"OAuth {token}"})
    photos = []
    for item in json.loads(raw).get("data", []):
        coords = (item.get("computed_geometry") or item.get("geometry") or {}).get("coordinates")
        heading = item.get("computed_compass_angle", item.get("compass_angle"))
        if not coords or heading is None or not item.get("thumb_1024_url"):
            continue
        fov = 360.0 if item.get("camera_type") in ("spherical", "equirectangular") else 70.0
        x, y = proj.to_local(coords[1], coords[0])
        page = f"https://www.mapillary.com/app/?pKey={item['id']}"
        photos.append(Photo("mapillary", str(item["id"]), float(x), float(y), float(heading), fov, item["thumb_1024_url"], page, "CC-BY-SA-4.0"))
    return photos


def thin(photos: list[Photo], cell: float = 12.0, limit: int = 400) -> list[Photo]:
    """Deja a lo más una foto por celda, para cubrir el área sin bajar miles de imágenes."""
    seen: dict[tuple[int, int], Photo] = {}
    for photo in photos:
        key = (int(photo.x // cell), int(photo.y // cell))
        # Las panorámicas ven todas las fachadas a la vez: se prefieren.
        if key not in seen or (photo.fov >= 300 > seen[key].fov):
            seen[key] = photo
    kept = list(seen.values())
    if len(kept) > limit:
        kept = [kept[i] for i in np.linspace(0, len(kept) - 1, limit).astype(int)]
    return kept


def _useful(rgb: np.ndarray) -> np.ndarray:
    """Descarta cielo, vegetación y sombras o vidrios muy oscuros."""
    r, g, b = rgb[:, 0].astype(int), rgb[:, 1].astype(int), rgb[:, 2].astype(int)
    sky = (b > r + 10) & (b >= g) & (rgb.max(axis=1) > 150)
    plant = (g > r + 12) & (g > b + 12)
    dark = rgb.max(axis=1) < 45
    return ~(sky | plant | dark)


def sample_photo(photo: Photo, image: np.ndarray, polys: list, heights: list[float], tree, profiles: dict | None = None, observer=None, visible=None) -> dict[int, np.ndarray]:
    """Píxeles de fachada por edificio: {índice de edificio: muestras RGB}.

    Con ``profiles``, agrega por edificio perfiles verticales de la fachada: (alturas en m sobre el suelo, píxeles RGB)
    a lo largo de una columna de la foto, para ``facade_rhythm``."""
    h, w = image.shape[:2]
    if photo.fov >= 300 and abs(w / h - 2) > 0.08:
        return {}  # una miniatura frontal no es una panorámica equirectangular
    origin = Point(photo.x, photo.y)
    panorama = photo.fov >= 300
    half = 180.0 if panorama else photo.fov / 2 * 0.9
    offsets = np.arange(-half, half, 3.0 if panorama else 2.0)
    bearings = np.radians(photo.heading + offsets)
    ends = np.column_stack([photo.x + np.sin(bearings) * MAX_DISTANCE, photo.y + np.cos(bearings) * MAX_DISTANCE])
    rays = shapely.linestrings(np.stack([np.tile([photo.x, photo.y], (len(ends), 1)), ends], axis=1))
    ray_idx, poly_idx = tree.query(rays, predicate="intersects")
    if len(ray_idx) == 0:
        return {}
    hits = shapely.intersection(rays[ray_idx], np.asarray(polys, dtype=object)[poly_idx])
    dist = shapely.distance(origin, hits)
    nearest: dict[int, tuple[float, int]] = {}
    for r, p, d in zip(ray_idx, poly_idx, dist):
        if d < nearest.get(int(r), (1e9, -1))[0]:
            nearest[int(r)] = (float(d), int(p))
    if any(d < 0.5 for d, _ in nearest.values()):
        return {}  # la cámara cae dentro de un edificio: posición poco fiable
    tan_half_v = math.tan(math.radians(photo.fov / 2)) * h / w if not panorama else 0.0
    out: dict[int, list] = {}
    for r, (d, p) in nearest.items():
        top = math.degrees(math.atan2(max(1.0, heights[p] - CAMERA_HEIGHT - 0.5), d))
        elevations = np.linspace(4.0, min(top, 32.0), 6) if top > 6.0 else np.array([min(top, 4.0)])
        if panorama:
            col = ((offsets[r] / 360.0) + 0.5) % 1.0 * w
            rows = h / 2 - elevations / 180.0 * h
        else:
            col = (0.5 + math.tan(math.radians(offsets[r])) / (2 * math.tan(math.radians(photo.fov / 2)))) * w
            rows = h / 2 - np.tan(np.radians(elevations)) / tan_half_v * h / 2
        if visible is not None and p in visible:
            visible[p](photo, image, d, bearings[r], col)
        rows = rows[(rows >= 0) & (rows < h)].astype(int)
        cols = np.clip(np.array([col - 1, col, col + 1]).astype(int), 0, w - 1)
        if len(rows):
            out.setdefault(p, []).append(image[np.ix_(rows, cols)].reshape(-1, 3))
        if profiles is not None and r % 3 == 0 and 4.0 <= d <= 35.0 and heights[p] >= 6.0:
            # Perfil vertical fino, del suelo al alero o a 35°: de ahí salen los pisos, las ventanas y los letreros.
            z = np.arange(0.8, min(heights[p] - 0.3, CAMERA_HEIGHT + d * math.tan(math.radians(35.0))), 0.1)
            if len(z) < 30:
                continue
            elev = np.degrees(np.arctan2(z - CAMERA_HEIGHT, d))
            vrows = h / 2 - (elev / 180.0 * h if panorama else np.tan(np.radians(elev)) / tan_half_v * h / 2)
            ok = (vrows >= 0) & (vrows < h)
            if ok.sum() >= 30:
                profile = z[ok], image[vrows[ok].astype(int), int(np.clip(col, 0, w - 1))].astype(np.float64)
                profiles.setdefault(p, []).append(profile)
                if observer is not None:
                    hit = (photo.x + d * math.sin(bearings[r]), photo.y + d * math.cos(bearings[r]))
                    observer(p, photo, hit, *profile)
    return {p: np.concatenate(chunks) for p, chunks in out.items()}


# Estilos de fachada que un color de ladrillo en las fotos puede cambiar a ladrillo (no los de vidrio ni los industriales).
BRICK_STYLES = ("residential", "institutional", "retail")


def looks_like_brick(colour) -> bool:
    """¿Es este color de muro (RGB lineal 0..1) el de un ladrillo a la vista?

    Rojos, anaranjados y cafés de saturación media y luz media: así se ve el ladrillo en una foto a cualquier hora del
    día. Un estuco rosado o crema es más claro o más pálido; un rojo pintado, más saturado."""
    r, g, b = (float(max(0.0, c)) ** (1 / 2.2) for c in colour[:3])
    hi, lo = max(r, g, b), min(r, g, b)
    if hi <= 0 or r != hi:
        return False
    sat = (hi - lo) / hi
    hue = 60.0 * ((g - b) / (hi - lo) % 6) if hi > lo else 0.0
    return hue <= 32.0 and 0.28 <= sat <= 0.72 and 0.22 <= hi <= 0.74


def facade_colours(samples: dict[int, list[np.ndarray]], min_samples: int = 24) -> dict[int, dict]:
    """Color de fachada por edificio a partir de las muestras de todas las fotos.

    Devuelve {índice: {"colour": RGB lineal 0..1, "glass": bool, "samples": n}}.
    """
    result = {}
    for index, chunks in samples.items():
        rgb = np.concatenate(chunks)
        keep = _useful(rgb)
        if keep.sum() < min_samples:
            continue
        good = rgb[keep].astype(np.float64)
        # El muro es lo más claro de la fachada: se deja fuera la mitad oscura (ventanas, sombras).
        luminance = good @ [0.3, 0.59, 0.11]
        wall = good[luminance >= np.median(luminance)]
        colour = np.median(wall, axis=0) / 255.0
        # Fachada de vidrio: casi todo lo que se ve es reflejo del cielo u oscuro.
        glass = (1.0 - keep.mean()) > 0.7
        result[index] = {"colour": np.clip(colour, 0.03, 1.0) ** 2.2, "glass": bool(glass), "samples": int(keep.sum())}
    return result


LEVEL_RANGE = (2.6, 4.5)  # m: alturas de piso que se aceptan en una fachada


def _level_height(z: np.ndarray, lum: np.ndarray) -> tuple[float, float] | None:
    """(altura de piso, fuerza del ritmo 0..1) de un perfil de luminancia por altura, o None si no hay ritmo claro."""
    grid = np.arange(3.2, z.max(), 0.1)  # sin la planta baja, que casi nunca sigue el ritmo de las de arriba
    if len(grid) < 2 * int(LEVEL_RANGE[1] / 0.1) + 2:
        return None
    v = np.interp(grid, z, lum)
    v = v - np.convolve(v, np.ones(41) / 41, mode="same")  # sin la luz que cambia de abajo arriba
    v = v[20:-20] if len(v) > 60 else v
    if len(v) < 2 * int(LEVEL_RANGE[1] / 0.1) or v.std() < 2.0:
        return None
    v = (v - v.mean()) / v.std()
    lags = np.arange(int(LEVEL_RANGE[0] / 0.1), int(LEVEL_RANGE[1] / 0.1) + 1)
    ac = np.array([np.mean(v[:-k] * v[k:]) for k in lags])
    best = int(np.argmax(ac))
    if ac[best] < 0.3:
        return None
    return float(lags[best] * 0.1), float(ac[best])


def facade_rhythm(profiles: dict[int, list]) -> dict[int, dict]:
    """Lo que dicen las fotos de cada fachada además del color.

    Devuelve {índice: {...}} con, si se ve claro: ``level_height`` (m entre pisos, del ritmo vertical de
    ventanas y antepechos), ``window_ratio`` (fracción de la fachada sobre la planta baja que es hueco o vidrio) y
    ``sign_colour`` (RGB lineal del letrero de la planta baja: el color saturado que domina entre 2,6 y 4,6 m)."""
    out: dict[int, dict] = {}
    for index, rows in profiles.items():
        info: dict = {}
        found = [r for r in (_level_height(z, rgb @ [0.3, 0.59, 0.11]) for z, rgb in rows) if r is not None]
        if len(found) >= 2 or (found and found[0][1] > 0.5):
            info["level_height"] = round(float(np.median([f[0] for f in found])), 2)
        upper = np.concatenate([rgb[z > 3.2] for z, rgb in rows])
        keep = upper[_useful(upper) | (upper.max(axis=1) < 45)] if len(upper) else upper
        if len(keep) >= 60:
            lum = keep @ [0.3, 0.59, 0.11]
            wall = np.percentile(lum, 80)
            info["window_ratio"] = round(float(np.mean(lum < wall * 0.62)), 2)
        band = np.concatenate([rgb[(z >= 2.6) & (z <= 4.6)] for z, rgb in rows])
        if len(band) >= 20:
            hi, lo = band.max(axis=1), band.min(axis=1)
            bright = (hi - lo) / np.maximum(hi, 1.0) > 0.45
            bright &= hi > 70
            if bright.mean() > 0.25:
                info["sign_colour"] = np.clip(np.median(band[bright], axis=0) / 255.0, 0.02, 1.0) ** 2.2
        if info:
            out[index] = info
    return out


def colours_from_photos(
    fetcher: Fetcher,
    proj: Projection,
    bbox: tuple[float, float, float, float],
    polys: list,
    heights: list[float],
    mapillary_token: str | None = None,
    max_photos: int = 400,
    say=None,
    visible=None,
    observer=None,
    office_indices=(),
    panorama_targets=None,
    supplement=None,
) -> tuple[dict[int, dict], list[Photo], list[str]]:
    """Busca fotos, las analiza y devuelve (colores por edificio, fotos usadas, avisos)."""
    south, west, north, east = bbox
    photos: list[Photo] = []
    notes: list[str] = []
    for name, search in (
        ("Mapillary", (lambda: search_mapillary(fetcher, proj, south, west, north, east, mapillary_token)) if mapillary_token else None),
        ("Panoramax", lambda: search_panoramax(fetcher, proj, south, west, north, east)),
    ):
        if search is None:
            continue
        try:
            photos += search()
        except (FetchError, ValueError, KeyError) as exc:
            if name == "Mapillary" and any(code in str(exc) for code in ("HTTP 400", "HTTP 401", "HTTP 403")):
                notes.append("Mapillary rechazó el token: revisa que sea el «Client Token» de tu aplicación")
            else:
                notes.append(f"{name} no respondió: {exc}")
    if not photos or not polys:
        return {}, [], notes
    tree = shapely.STRtree(polys)
    pool = photos
    if visible:
        # Panoramas near a canopy need denser angular coverage. Round-robin
        # across targets so one busy block cannot exhaust the global budget.
        candidates = [polys[i] for i in visible]
        targets = shapely.STRtree(candidates)
        near = [[] for _ in candidates]
        other = []
        for p in photos:
            if p.fov >= 300 and p.source == "panoramax":
                eye = Point(p.x, p.y)
                index = targets.nearest(eye)
                distance = candidates[index].distance(eye)
                if 5 < distance < 22:
                    near[index].append(p)
                    continue
            other.append(p)
        groups = []
        for poly, views in zip(candidates, near):
            if views:
                selected = thin(views, cell=5, limit=len(views))
                groups.append(sorted(selected, key=lambda p: abs(poly.distance(Point(p.x, p.y)) - 10)))
        photos = [group[i] for i in range(12) for group in groups if i < len(group)][:max_photos]
        if len(photos) < max_photos:
            photos += thin(other, limit=max_photos - len(photos))
    else:
        photos = thin(photos, limit=max_photos)
    if panorama_targets:
        target_tree = shapely.STRtree(panorama_targets)
        budget = 72
        for frame in photos:
            if budget and frame.panorama_url and len(target_tree.query(Point(frame.x, frame.y), predicate="dwithin", distance=36)):
                frame.image_url = frame.panorama_url
                budget -= 1
        if supplement and budget and len(photos) < max_photos:
            extra = supplement(pool, photos, min(budget, max_photos - len(photos)))
            for frame in extra:
                frame.image_url = frame.panorama_url
            photos.extend(extra)
    samples: dict[int, list[np.ndarray]] = {}
    profiles: dict[int, list] = {}
    views: dict[int, set] = {}
    office_runs = {}
    used = []
    failed = 0
    for start in range(0, len(photos), 16):
        batch = photos[start : start + 16]
        if say:
            say(start / len(photos), f"Fotos de calle {start + 1}-{start + len(batch)} de {len(photos)}")
        blobs = fetcher.get_many([p.image_url for p in batch], allow_404=True, skip_errors=True)
        if not any(blobs):
            failed += 1
        for photo, blob in zip(batch, blobs):
            if not blob:
                continue
            try:
                image = np.asarray(Image.open(io.BytesIO(blob)).convert("RGB"))
            except OSError:
                continue
            if panorama_targets and photo.source == "panoramax" and photo.fov >= 300 and (
                not photo.panorama_url or photo.image_url != photo.panorama_url or abs(image.shape[1] / image.shape[0] - 2) > .03
            ):
                continue
            found = sample_photo(photo, image, polys, heights, tree, profiles, visible=visible, observer=observer)
            if found:
                used.append(photo)
                for index, pixels in found.items():
                    samples.setdefault(index, []).append(pixels)
                    views.setdefault(index, set()).add((photo.source, photo.id))
                    if index in office_indices:
                        from .office_evidence import street_runs
                        runs = street_runs(photo, image, polys[index], tree, heights[index], CAMERA_HEIGHT)
                        if runs:
                            office_runs.setdefault(index, []).extend(runs)
    if failed:
        notes.append(f"No se pudieron bajar {failed} tandas de fotos")
    result = facade_colours(samples)
    for index, info in facade_rhythm(profiles).items():  # pisos, ventanas y letreros; también sin color fiable
        result.setdefault(index, {"colour": None, "glass": False, "samples": 0}).update(info)
    for index, info in result.items():
        info["street_views"] = len(views.get(index, ()))
    for index, runs in office_runs.items():
        result.setdefault(index, {"colour": None, "glass": False, "samples": 0})["office_runs"] = runs
    return result, used, notes
