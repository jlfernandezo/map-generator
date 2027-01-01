"""Mediciones numéricas de fotos locales. No publica archivos, recortes ni texturas."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import Point

from .geo import Projection
from .osm import parse_osm


def rhythm(gray):
    """Periodicidad horizontal en una franja frontal, descartando picos débiles y armónicos."""
    if min(gray.shape) < 24:
        return None
    delta = np.diff(gray.mean(axis=0))
    spectrum = np.abs(np.fft.rfft((delta - delta.mean()) * np.hanning(len(delta)), len(delta) * 8))
    band = spectrum[32:min(65 * 8, len(delta) * 2)]
    if not len(band) or band.max() < max(30, np.median(band) * 10):
        return None
    best = (band.argmax() + 32) / 8
    for divisor in (4, 3, 2):
        fundamental = round(best * 8 / divisor)
        if fundamental >= 32 and spectrum[fundamental] > .7 * band.max():
            return fundamental / 8
    return float(best)


def upper_rhythm(lum, length, span):
    """Frecuencia de montantes en altura. Las filas pueden estar desfasadas por inclinación."""
    delta = np.diff(lum, axis=1)
    n = delta.shape[1]
    amp = np.abs(np.fft.rfft((delta - delta.mean(axis=1, keepdims=True)) * np.hanning(n), n * 8))
    band = amp[:, 32:int(8 * min(65, length / .65, span / 6))]
    if not band.size:
        return None
    peaks = []
    for rows in np.array_split(band, 3):
        spectrum = rows.mean(axis=0)
        if spectrum.max() < max(30, np.median(spectrum) * 3):
            continue
        peaks.append((spectrum.argmax() + 32) / 8)
    if len(peaks) >= 2 and np.ptp(peaks) <= .75:
        return float(np.median(peaks))
    return None


def street_runs(photo, image, footprint, tree, height, camera_height, *, upper=False):
    """Rectifica frentes completos que se ven desde la cámara sin cruzar otro muro."""
    import shapely
    from shapely.geometry.polygon import orient

    if footprint.geom_type != "Polygon" or not (0 < photo.fov < 175 or photo.fov >= 300):
        return []
    from .layers import _wall_runs

    ring = np.asarray(orient(footprint, 1).exterior.coords)[:-1]
    eye = np.array([photo.x, photo.y])
    rows, cols = (1024, 2048) if image is None else image.shape[:2]
    runs = []
    groups = _wall_runs(ring) if upper else ([j] for j in range(len(ring)))
    for run in groups:
        a, b = ring[run[0]], ring[(run[-1] + 1) % len(ring)]
        if len(run) > 1 and shapely.LineString([a, b]).hausdorff_distance(
                shapely.LineString([*ring[run], b])) > .08:
            continue
        length = np.linalg.norm(b - a)
        if length < 9:
            continue
        normal = np.array([b[1] - a[1], a[0] - b[0]]) / length
        v = eye - (a + b) / 2
        distance = v @ normal
        if not 9 < distance < 45 or distance < .88 * np.linalg.norm(v):
            continue
        # El triángulo abierto descarta oclusión por vecinos y por la propia huella cóncava.
        left, right = a, b
        cone = shapely.Polygon([eye, left, right]).buffer(-.08)
        if len(tree.query(cone, predicate="intersects")):
            if not upper or len(run) < 2:
                continue
            # Un acceso adosado puede ocultar una esquina del tramo colineal.
            k = max(run, key=lambda j: np.linalg.norm(ring[(j + 1) % len(ring)] - ring[j]))
            left, right = ring[k], ring[(k + 1) % len(ring)]
            if np.linalg.norm(right - left) < length * .75:
                continue
            cone = shapely.Polygon([eye, left, right]).buffer(-.08)
            if len(tree.query(cone, predicate="intersects")):
                continue
        points = np.linspace(left, right, 512, endpoint=False) - eye
        angle = np.arctan2(points[:, 0], points[:, 1]) - np.radians(photo.heading)
        angle = (angle + np.pi) % (2 * np.pi) - np.pi
        d = np.linalg.norm(points, axis=1)
        z = np.linspace(2, min(height - camera_height - .5, distance * .53), 64)[:, None]
        if upper:
            if photo.fov < 300 or height < 24:
                continue
            z = np.linspace(8, min(height - camera_height - 2, 34), 96)[:, None]
        if photo.fov >= 300:
            from .photos import panorama_pixels
            x, y = panorama_pixels((rows, cols), points, photo.heading, z)
            span = np.ptp(np.unwrap(angle)) * cols / (2 * np.pi)
        else:
            if np.abs(angle).max() >= np.radians(.47 * photo.fov):
                continue
            focal = cols / (2 * np.tan(np.radians(photo.fov / 2)))
            x = cols / 2 + focal * np.tan(angle)
            y = rows / 2 - focal * z / (d * np.cos(angle))
            span = np.ptp(x)
        if span < 96 or y.min() < 0 or y.max() >= rows or np.ptp(y, axis=0).min() < 28:
            continue
        if image is None:
            return True
        lum = image[y.astype(int), x.astype(int) % cols] @ [.299, .587, .114]
        if upper:
            width = float(np.linalg.norm(right - left))
            cycles = upper_rhythm(lum, width, span)
            if cycles is not None:
                runs.append([float(np.degrees(np.arctan2(*normal)) % 360), float(length), cycles * float(length) / width])
            continue
        first, last = rhythm(lum[:32]), rhythm(lum[32:])
        if first and last and round(first) == round(last) and span >= 6 * first and 1 <= length / first <= 6:
            bearing = np.degrees(np.arctan2(*normal)) % 360
            runs.append([float(bearing), float(length), round(first)])
    return runs


def measure(image, box):
    x, y, right, bottom = box
    if not (0 <= x < right <= 1 and 0 <= y < bottom <= 1):
        raise ValueError("Región fuera de la foto")
    w, h = image.size
    region = image.crop((round(x*w), round(y*h), round(right*w), round(bottom*h))).convert("RGB")
    return {"median_rgb": np.median(np.asarray(region), axis=(0, 1)).astype(int).tolist(),
            "cycles": rhythm(np.asarray(region.convert("L"), float))}


def associate(osm, record):
    """La coordenada es la del sujeto, no el punto donde estaba la cámara."""
    proj = Projection(*record["subject"])
    matches = [f for f in parse_osm(osm, proj) if f.kind == "building" and f.geom.contains(Point(0, 0))]
    if len(matches) != 1 or matches[0].osm_id != record["way"] or matches[0].tags.get("name") != record["name"]:
        raise ValueError("Identidad del inmueble ambigua o incorrecta")
    return matches[0]


def inspect(osm, record, path):
    associate(osm, record)
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError("Foto distinta, revisar la región de medida")
    with Image.open(path) as image:
        return measure(image, record["box"])


def summarize(records):
    """Un inmueble por perfil. La exposición de una vista no determina el albedo."""
    if not records or len({r["way"] for r in records}) != 1:
        raise ValueError("No mezclar inmuebles")
    return {"way": records[0]["way"], "name": records[0]["name"], "subject": records[0]["subject"],
            "tones": [r["median_rgb"] for r in records],
            "runs": [[r["bearing"], r["span"], round(r["cycles"])] for r in records
                     if r["cycles"] and "bearing" in r and "span" in r]}


def matches(f, proj, record):
    if not isinstance(record, dict) or record.get("way") != f.osm_id or record.get("name") != f.tags.get("name"):
        return False
    try:
        lat, lon = map(float, record["subject"])
        tones = np.asarray(record.get("tones"), float)
        if (tones.ndim != 2 or tones.shape[1] != 3 or not 1 <= len(tones) <= 32 or
                not ((tones >= 0) & (tones <= 255)).all()):
            return False
        for angle, length, bays in record.get("runs", []):
            if not (0 <= angle < 360 and isinstance(bays, int) and 1 <= bays <= 128 and .8 <= length / bays <= 12):
                return False
    except (KeyError, ValueError, TypeError):
        return False
    return -90 <= lat <= 90 and -180 <= lon <= 180 and f.geom.contains(Point(*proj.to_local(lat, lon)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--rules", type=Path, help="Reglas de entrada. Se escribe el JSON nuevo en stdout.")
    args = parser.parse_args()
    grouped = {}
    for r in json.loads(args.manifest.read_text()):
        data = json.loads(gzip.decompress((args.manifest.parent / r["extract"]).read_bytes()))
        result = inspect(data, r, args.folder / r["file"])
        grouped.setdefault(r["way"], []).append({**r, **result})
    output = {way: summarize(rows) for way, rows in grouped.items()}
    if args.rules:
        rules = json.loads(args.rules.read_text())
        for way, values in output.items():
            profile = rules["tags"][f"way/{way}"]["mapgen:office_site"]
            rules["buildings"]["volumes"][profile]["photo"] = values
        output = rules
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
