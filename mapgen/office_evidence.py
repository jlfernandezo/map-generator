"""Mediciones numéricas de fotos locales. No publica archivos, recortes ni texturas."""

import argparse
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    import gzip
    for r in json.loads(args.manifest.read_text()):
        data = json.loads(gzip.decompress((args.manifest.parent / r["extract"]).read_bytes()))
        print(r["way"], inspect(data, r, args.folder / r["file"]))


if __name__ == "__main__":
    main()
