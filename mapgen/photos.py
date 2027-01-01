"""Fotos a nivel de calle como referencia para estimar colores de fachada.

Fuentes: Panoramax (abierta, sin clave) y Mapillary (con un token gratuito).
Para cada foto se sabe dónde estaba la cámara y hacia dónde miraba; con eso se
proyectan posibles caras sobre la imagen sin dar por segura su visibilidad.
"""

from __future__ import annotations

import io
import json
import math
from urllib.parse import urlsplit

import numpy as np
import shapely
from PIL import Image
from shapely.geometry import Point

from .fetch import FetchError, Fetcher
from .geo import Projection
from .photo_evidence import CAMERA_HEIGHT, Photo, select_views

PANORAMAX_URL = "https://api.panoramax.xyz/api/search?bbox={w:.6f},{s:.6f},{e:.6f},{n:.6f}&limit={limit}"
MAPILLARY_URL = (
    "https://graph.mapillary.com/images?fields=id,computed_geometry,geometry,computed_compass_angle,"
    "compass_angle,camera_type,thumb_1024_url&bbox={w:.6f},{s:.6f},{e:.6f},{n:.6f}&limit={limit}"
)
MAX_DISTANCE = 45.0


def _panoramax(feat, proj):
    props, assets = feat["properties"], feat["assets"]
    coords = feat["geometry"]["coordinates"]
    lon, lat = map(float, coords[:2])
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("coordinates")
    x, y = proj.to_local(lat, lon)
    heading = float(props["view:azimuth"])
    interior = props["pers:interior_orientation"]
    fov = float(interior["field_of_view"])
    if not math.isfinite(heading) or not (fov == 360 or 0 < fov < 180):
        raise ValueError("pose")
    links = {link["rel"]: link.get("href", "") for link in feat.get("links", [])}
    page = links.get("self", "")
    parts = urlsplit(page).path.split("/")
    collection = feat.get("collection")
    if not collection and "collections" in parts:
        collection = parts[parts.index("collections") + 1]
    asset = "sd" if (assets.get("sd") or {}).get("href") else "thumb"
    href = assets[asset]["href"]
    if not isinstance(href, str) or not href or not feat["id"] or not isinstance(collection or "", str):
        raise ValueError("missing_asset_or_id")
    accuracy = props.get("quality:horizontal_accuracy")
    if accuracy is not None:
        accuracy = float(accuracy)
        if not math.isfinite(accuracy) or accuracy < 0:
            accuracy = None
    projection = (props.get("exif") or {}).get("Xmp.GPano.ProjectionType") or interior.get("projection") or ""
    dimensions = interior.get("sensor_array_dimensions")
    aspect = None
    if dimensions:
        width, height = map(float, dimensions)
        if not (0 < width < math.inf and 0 < height < math.inf):
            raise ValueError("sensor_dimensions")
        aspect = width / height
    return Photo("panoramax", str(feat["id"]), float(x), float(y), heading, fov, href, page,
                 props.get("license") or "", asset, collection or "", props.get("datetime"),
                 props.get("geovisio:producer"), links.get("license", ""), accuracy,
                 projection=projection.lower(), sensor_aspect=aspect, panorama_url=href if fov == 360 and asset == "sd" else "")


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


def search_panoramax(fetcher: Fetcher, proj: Projection, south, west, north, east, limit: int = 1000, audit=None) -> list[Photo]:
    raw = fetcher.get(PANORAMAX_URL.format(w=west, s=south, e=east, n=north, limit=limit))
    photos = []
    for feat in json.loads(raw).get("features", []):
        try:
            photo = _panoramax(feat, proj)
        except (KeyError, ValueError, IndexError, TypeError, AttributeError, OverflowError):
            if audit is not None:
                audit.append(dict(source="panoramax", id=feat.get("id") if isinstance(feat, dict) else None,
                                  rejection="invalid_metadata"))
            continue
        if str(photo.license).lower() in ("", "unknown", "other", "proprietary") and not photo.license_url:
            if audit is not None:
                audit.append(dict(photo.record(), rejection="unknown_license"))
            continue
        photos.append(photo)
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
    """Deja a lo más una foto por secuencia y celda, para cubrir el área sin bajar miles de imágenes."""
    seen: dict[tuple[int, int, str], Photo] = {}
    for photo in photos:
        key = (int(photo.x // cell), int(photo.y // cell), photo.sequence)
        # Las panorámicas ven todas las fachadas a la vez: se prefieren.
        if key not in seen or (photo.asset == "sd", photo.fov) > (seen[key].asset == "sd", seen[key].fov):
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


def _face(poly, point, direction):
    """Resolve the hit to an exterior segment, excluding grazing corners and holes."""
    vertices = np.asarray(poly.exterior.coords)[:, :2]
    edges = np.diff(vertices, axis=0)
    lengths = np.linalg.norm(edges, axis=1)
    unit = edges / np.maximum(lengths[:, None], 1e-9)
    delta = point - vertices[:-1]
    along = (delta * unit).sum(axis=1)
    matches = np.flatnonzero((np.abs(delta[:, 0]*unit[:, 1] - delta[:, 1]*unit[:, 0]) < 1e-5)
                             & (along > .15) & (along < lengths - .15))
    if len(matches) != 1:
        return None
    i = int(matches[0])
    incidence = abs(direction[0]*unit[i, 1] - direction[1]*unit[i, 0])
    return i, incidence, vertices[i] + edges[i] / 2


def _ray_plan(photo, polys, tree, audit):
    """Prepare the exact sampling rays before requesting any image data."""
    origin = Point(photo.x, photo.y)
    panorama = photo.fov >= 300
    half = 180.0 if panorama else photo.fov / 2 * 0.9
    offsets = np.arange(-half, half, 3.0 if panorama else 2.0)
    bearings = np.radians(photo.heading + offsets)
    ends = np.column_stack([photo.x + np.sin(bearings) * MAX_DISTANCE, photo.y + np.cos(bearings) * MAX_DISTANCE])
    rays = shapely.linestrings(np.stack([np.tile([photo.x, photo.y], (len(ends), 1)), ends], axis=1))
    ray_idx, poly_idx = tree.query(rays, predicate="intersects")
    if len(ray_idx) == 0:
        audit["rejection"] = "no_hit"
        return None
    hits = shapely.intersection(rays[ray_idx], np.asarray(polys, dtype=object)[poly_idx])
    dist = shapely.distance(origin, hits)
    nearest = {}
    blocked = set()
    ambiguous = set()
    for i in np.argsort(dist):
        r, p, d = int(ray_idx[i]), int(poly_idx[i]), float(dist[i])
        if d < .5:
            audit["rejection"] = "inside_or_near_footprint"
            return None
        if r in nearest:
            blocked.add(p)
            if d - nearest[r][0] < .25:
                ambiguous.add(r)
        else:
            nearest[r] = d, p
    audit.update(behind_first_hit=sorted(blocked), ambiguous_rays=len(ambiguous))
    return offsets, ends, {r: hit for r, hit in nearest.items() if r not in ambiguous}


def sample_photo(photo: Photo, image: np.ndarray, polys: list, heights: list[float], tree, profiles: dict | None = None, observer=None, visible=None, *, audit=None, by_face=False, bases=None, plan=None, trace=None) -> dict[int, np.ndarray]:
    """Píxeles de fachada por edificio: {índice de edificio: muestras RGB}.

    Con ``profiles``, agrega por edificio perfiles verticales de la fachada: (alturas en m sobre el suelo, píxeles RGB)
    a lo largo de una columna de la foto, para ``facade_rhythm``."""
    h, w = image.shape[:2]
    if audit is None:
        audit = {}
    audit.pop("rejection", None)
    audit.update(size=[w, h], occlusion="unverified", faces=[])
    reason = photo.reject(w, h)
    if reason:
        audit["rejection"] = reason
        return {}
    if plan is None:
        plan = _ray_plan(photo, polys, tree, audit)
    if plan is None:
        return {}
    offsets, ends, nearest = plan
    out = {}
    faces = {}
    for r, (d, p) in nearest.items():
        direction = (ends[r] - [photo.x, photo.y]) / MAX_DISTANCE
        point = np.array([photo.x, photo.y]) + d * direction
        if visible and p in visible:
            col, _ = photo.project(offsets[r], 0, w, h)
            visible[p](photo, image, d, math.atan2(*direction), col)
        face = _face(polys[p], point, direction)
        if face is None:
            continue
        edge, incidence, centre = face
        key = (p, edge) if by_face else p
        view = faces.setdefault((p, edge), dict(
            building=p, edge=edge, id=photo.id, sequence=photo.sequence or None,
            bearing=round(math.degrees(math.atan2(centre[0]-photo.x, centre[1]-photo.y)), 3),
            quality=0., rays=0, status="candidate", occlusion="unknown"))
        low = bases[p] if bases is not None else 0.
        if incidence < .5 or heights[p] <= low:
            continue
        margin = min(.5, (heights[p] - low) / 4)
        bottom = math.degrees(math.atan2(low + margin - photo.height, d))
        top = math.degrees(math.atan2(heights[p] - margin - photo.height, d))
        if top < -32 or bottom > 32:
            continue
        start = max(bottom, min(4., (top + bottom) / 2), -32)
        elevations = np.linspace(min(start, 32.), min(top, 32.), 6)
        col, rows = photo.project(offsets[r], elevations, w, h)
        rows = rows[(rows >= 0) & (rows < h)].astype(int)
        cols = np.clip(np.array([col - 1, col, col + 1]).astype(int), 0, w - 1)
        if len(rows):
            pixels = image[np.ix_(np.unique(rows), cols)].reshape(-1, 3)
            out.setdefault(key, []).append(pixels)
            if trace is not None:
                trace.append((int(col), p, edge))
            view["rays"] += 1
            useful = int(_useful(pixels).sum())
            view["quality"] += float(useful * incidence / (d + (photo.accuracy_m or 0)))
            if "ray" not in view or useful > view["ray"]["useful"]:
                view["ray"] = dict(xy_m=point.round(3).tolist(), distance_m=round(d, 3),
                                   column=int(col), rows=[int(rows.min()), int(rows.max())], useful=useful)
        if profiles is not None and r % 3 == 0 and 4.0 <= d <= 35.0 and heights[p] >= 6.0:
            # Perfil vertical fino, del suelo al alero o a 35°: de ahí salen los pisos, las ventanas y los letreros.
            z = np.arange(max(low + .1, .8), min(heights[p] - 0.3, photo.height + d * math.tan(math.radians(35.0))), 0.1)
            if len(z) < 30:
                continue
            elev = np.degrees(np.arctan2(z - photo.height, d))
            _, vrows = photo.project(offsets[r], elev, w, h)
            ok = (vrows >= 0) & (vrows < h)
            if ok.sum() >= 30:
                profile = z[ok], image[vrows[ok].astype(int), int(np.clip(col, 0, w - 1))].astype(np.float64)
                profiles.setdefault(key, []).append(profile)
                if observer is not None:
                    observer(p, photo, tuple(point), *profile)
    audit["faces"] = list(faces.values())
    if not out:
        audit["rejection"] = "no_usable_rays"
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


def _budgeted_views(photos, limit, polys, tree, wallless):
    """When capped, prioritise projected frontage over catalogue ordering.

    This is a download heuristic only. No geometry or observation is inferred here.
    """
    if len(photos) <= limit:
        return photos
    candidates = []
    for photo in photos:
        plan = _ray_plan(photo, polys, tree, {})
        if plan is None:
            continue
        support = {}
        _, ends, hits = plan
        origin = np.array([photo.x, photo.y])
        for r, (distance, p) in hits.items():
            if p in wallless:
                continue
            direction = (ends[r] - origin) / MAX_DISTANCE
            face = _face(polys[p], origin + direction * distance, direction)
            if face is not None and face[1] >= .5:
                key = p, face[0]
                support[key] = support.get(key, 0.) + face[1]
        if support:
            candidates.append((photo, support))
    chosen = []
    counts = {}
    seen = set()

    def gain(item):
        photo, support = item
        return sum(min(value / 4, 1) / (1 + counts.get(key, 0)) *
                   (.15 if (key, photo.sequence) in seen else 1.) for key, value in support.items())

    while candidates and len(chosen) < limit:
        best = max(range(len(candidates)), key=lambda i: gain(candidates[i]))
        photo, support = candidates.pop(best)
        chosen.append(photo)
        for key in support:
            counts[key] = counts.get(key, 0) + 1
            seen.add((key, photo.sequence))
    return chosen


def colours_from_photos(
    fetcher: Fetcher,
    proj: Projection,
    bbox: tuple[float, float, float, float],
    polys: list,
    heights: list[float],
    mapillary_token: str | None = None,
    max_photos: int = 400,
    say=None,
    audit=None,
    bases=None,
    wallless=(),
    coverage=False,
    visible=None,
    observer=None,
    office_indices=(),
    panorama_targets=None,
    supplement=None,
    prepare_tracks=None,
) -> tuple[dict[int, dict], list[Photo], list[str]]:
    """Busca fotos, las analiza y devuelve (colores por edificio, fotos usadas, avisos)."""
    if audit is None:
        audit = []
    south, west, north, east = bbox
    photos: list[Photo] = []
    notes: list[str] = []
    for name, search in (
        ("Mapillary", (lambda: search_mapillary(fetcher, proj, south, west, north, east, mapillary_token)) if mapillary_token else None),
        ("Panoramax", lambda: search_panoramax(fetcher, proj, south, west, north, east, 1000, audit)),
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
    if prepare_tracks is not None:
        prepare_tracks(photos)
    pool = photos
    if coverage and max_photos > 0:
        photos = _budgeted_views(thin(pool, limit=len(pool)), max_photos, polys, tree, wallless)
    elif visible:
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
    candidates = {}
    kept_ids = {id(p) for p in photos}
    audit.extend(dict(p.record(), rejection="cell_or_budget") for p in pool if id(p) not in kept_ids)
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
        pending = []
        for photo in batch:
            record = photo.record()
            audit.append(record)
            plan = _ray_plan(photo, polys, tree, record)
            if plan is None:
                continue
            if not plan[2]:
                record["rejection"] = "ambiguous_rays_only"
                continue
            pending.append((photo, record, plan))
        if not pending:
            continue
        blobs = fetcher.get_many([p.image_url for p, _, _ in pending], allow_404=True, skip_errors=True)
        if not any(blobs):
            failed += 1
        for (photo, record, plan), blob in zip(pending, blobs):
            if not blob:
                record["rejection"] = "download_failed"
                continue
            record["bytes"] = len(blob)
            try:
                image = np.asarray(Image.open(io.BytesIO(blob)).convert("RGB"))
            except (OSError, Image.DecompressionBombError):
                record["rejection"] = "decode_failed"
                continue
            columns = {}
            found = sample_photo(photo, image, polys, heights, tree, columns, audit=record, by_face=True, bases=bases, plan=plan,
                                 observer=observer, visible=visible)
            for index in set(office_indices).intersection({key[0] for key in found}) if office_indices else ():
                from .office_evidence import street_runs
                runs = street_runs(photo, image, polys[index], tree, heights[index], photo.height)
                if runs:
                    office_runs.setdefault(index, []).extend(runs)
            for face in record["faces"]:
                key = face["building"], face["edge"]
                if key[0] in wallless:
                    face["rejection"] = "no_wall"
                    continue
                if key not in found:
                    face["rejection"] = "oblique_or_clipped"
                    continue
                candidates.setdefault(key, []).append((face, photo, found[key], columns.get(key, [])))

    for (building, edge), group in candidates.items():
        selected = select_views([item[0] for item in group])
        for face, photo, pixels, columns in group:
            if "rejection" in face:
                continue
            face["status"] = "multiview_estimate" if len(selected) > 1 else "single_view_estimate"
            views.setdefault(building, set()).add((photo.source, photo.id))
            samples.setdefault(building, []).append(pixels)
            if columns:
                profiles.setdefault(building, []).extend(columns)
            if photo not in used:
                used.append(photo)
    if failed:
        notes.append(f"No se pudieron bajar {failed} tandas de fotos")
    result = facade_colours(samples)
    for index, info in facade_rhythm(profiles).items():  # pisos, ventanas y letreros; también sin color fiable
        result.setdefault(index, {"colour": None, "glass": False, "samples": 0}).update(info)
    for index, info in result.items():
        info["street_views"] = len(views.get(index, ()))
        if prepare_tracks is not None:
            info["candidate_photo_ids"] = sorted({key for _, key in views.get(index, ())})
    for index, runs in office_runs.items():
        result.setdefault(index, {"colour": None, "glass": False, "samples": 0})["office_runs"] = runs
    return result, used, notes
