"""Medir montantes en panorámicas públicas y separar secuencias de control antes del ajuste."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path

import numpy as np
import shapely
from PIL import Image

from . import office_evidence, offices, osm, photos
from .fetch import FetchError, Fetcher
from .geo import Projection


def consensus(rows):
    """Cada foto vota una vez. Conservar una sola frecuencia para frentes equivalentes."""
    groups = []
    for row in rows:
        if row["reserved"]:
            continue
        for angle, width, cycles in row["runs"]:
            for a, w, votes in groups:
                if abs((a - angle + 180) % 360 - 180) <= 10 and abs(width - w) <= .08 * w:
                    break
            else:
                votes = {}
                groups.append((angle, width, votes))
            votes[row["id"]] = (cycles / width, row["eye"])
    accepted = []
    for a, w, votes in groups:
        if len(votes) < 3:
            continue
        freq, eyes = zip(*votes.values())
        if np.linalg.norm(np.ptp(eyes, axis=0)) < 4 or np.ptp(freq) > .09 * np.median(freq):
            continue
        n = round(float(np.median(freq)) * w)
        if 4 <= n <= 128 and .65 <= w / n <= 6:
            accepted.append([a, w, n])
    return accepted


def measure(raw, catalogue, centre, read):
    proj = Projection(*centre)
    buildings = [f for f in osm.parse_osm(raw, proj) if f.kind in ("building", "building_part")]
    targets = [f for f in buildings if f.kind == "building" and f.geom.contains(shapely.Point(0, 0))]
    if len(targets) != 1 or not offices.eligible(targets[0].tags):
        raise ValueError("Se requiere un punto interior de una única oficina")
    target = targets[0]
    height = osm.parse_length(target.tags.get("height"))
    if not height or height < 24:
        raise ValueError("Falta altura de torre documentada")
    tree = shapely.STRtree([f.geom for f in buildings])
    selected = []
    for item in catalogue:
        x, y = proj.to_local(*item["coordinates"][:2][::-1])
        camera = photos.Photo("panoramax", item["id"], x, y, item["heading"], 360, item["url"])
        if office_evidence.street_runs(camera, None, target.geom, tree, height, photos.CAMERA_HEIGHT, upper=True):
            selected.append((item, camera))
    selected.sort(key=lambda pair: (pair[0]["datetime"], pair[0]["id"]))
    rows = []
    for item, camera in selected:
        try:
            blob = read(item)
        except FetchError:
            rows.append({"id": camera.id, "reserved": item["collection"] != selected[0][0]["collection"],
                         "error": "unavailable", "runs": []})
            continue
        digest = hashlib.sha256(blob).hexdigest()
        if digest != item.get("sha256", digest):
            raise ValueError("El archivo descargado ha cambiado")
        with Image.open(io.BytesIO(blob)) as img:
            pixels = np.asarray(img.convert("RGB"))
        runs = office_evidence.street_runs(camera, pixels, target.geom, tree, height, photos.CAMERA_HEIGHT, upper=True)
        rows.append({"id": camera.id, "eye": [float(camera.x), float(camera.y)],
                     "reserved": item["collection"] != selected[0][0]["collection"],
                     "sha256": digest, "runs": runs})
    accepted = consensus(rows)
    rules = {}
    if accepted:
        values = ",".join(f"{a:.3f}:{w:.3f}:{n}" for a, w, n in accepted)
        rules[f"way/{target.osm_id}"] = {"mapgen:office_views": values, "mapgen:office_pier": "metal"}
    errors = []
    for row in rows:
        if row["reserved"]:
            for angle, width, cycles in row["runs"]:
                count = offices.match(accepted, angle, width)
                if count:
                    errors.append(abs(count - cycles))
    return {"tags": rules}, {
        "way": target.osm_id, "source": target.tags, "accepted": accepted, "views": rows,
        "confidence": "estimated" if accepted else "fallback",
        "reserved": sum(r["reserved"] for r in rows), "comparable": len(errors),
        "mean_absolute_cycles": float(np.mean(errors)) if errors else None,
    }


def catalogue_from_stac(data):
    for feature in data["features"]:
        p = feature["properties"]
        if ((p.get("pers:interior_orientation") or {}).get("field_of_view") != 360
                or p.get("view:azimuth") is None or "sd" not in feature["assets"]
                or p.get("license") not in ("etalab-2.0", "CC-BY-SA-4.0")):
            continue
        yield dict(id=feature["id"], collection=feature["collection"], coordinates=feature["geometry"]["coordinates"][:2],
                   heading=p["view:azimuth"], datetime=p["datetime"], url=feature["assets"]["sd"]["href"],
                   author=p.get("geovisio:producer"), license=p["license"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extract", type=Path)
    parser.add_argument("catalogue", type=Path, help="Respuesta STAC de Panoramax o índice reducido")
    parser.add_argument("centre", type=float, nargs=2)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--cache-dir")
    args = parser.parse_args()
    data = json.loads(args.catalogue.read_text())
    index = catalogue_from_stac(data) if isinstance(data, dict) else data
    web = Fetcher(args.cache_dir)
    rules, report = measure(json.loads(gzip.decompress(args.extract.read_bytes())), index, args.centre,
                            lambda item: web.get(item["url"]))
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(rules, indent=2))


if __name__ == "__main__":
    main()
