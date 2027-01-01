"""Vistas públicas Panoramax. La entrada es un recorte OSM, sin anotaciones de imagen."""

from collections import defaultdict
from pathlib import Path
import io
import json
import argparse
import base64
import itertools
import uuid

import numpy as np
from PIL import Image
from shapely import STRtree
from shapely.geometry import Point, LineString

from . import layers, photos, public_facades, public_mosaic
from .fetch import Fetcher, FetchError
from .geo import Projection
from .osm import parse_osm

LICENSES = {"etalab-2.0", "CC0-1.0"}
MARGIN = 0.24
LOW = 0.75
TOP = 6.15


def candidates(data, proj, stac):
    features = [
        f for f in parse_osm(data, proj) if f.kind in ("building", "building_part")
    ]
    tree = STRtree([f.geom for f in features])
    cameras = []
    for row in stac["features"]:
        if not row.get("assets", {}).get("sd", {}).get("href") or not row.get("id"):
            continue
        props = row["properties"]
        if (
            (props.get("pers:interior_orientation") or {}).get("field_of_view") != 360
            or not props.get("geovisio:producer")
            or not props.get("datetime")
        ):
            continue
        if not all(
            isinstance(props.get(k), (int, float)) and np.isfinite(props[k])
            for k in ("view:azimuth", "quality:horizontal_accuracy")
        ):
            continue
        if (
            not 0 <= props.get("quality:horizontal_accuracy", 99) <= 4
            or props.get("license") not in LICENSES
        ):
            continue
        lon, lat = row["geometry"]["coordinates"][:2]
        xy = np.array(proj.to_local(lat, lon))
        if not len(tree.query(Point(xy), predicate="intersects")):
            cameras.append((xy, row))
    result = []
    # IDs de way y relation pertenecen a espacios diferentes.
    ways = {
        el["id"]
        for el in data["elements"]
        if el["type"] == "way" and public_facades.use(el.get("tags", {}))
    }
    relations = {el["id"] for el in data["elements"] if el["type"] == "relation"}
    eligible = ways - relations
    for f in features:
        if f.osm_id not in eligible or not public_facades.use(f.tags):
            continue
        for wall in public_facades._walls(f.geom, None):
            a, u, v, length, inner = wall
            if inner or not 10 <= length <= 85:
                continue
            for xy, row in cameras:
                dist = (xy - a) @ v
                offset = (xy - a) @ u - length / 2
                if (
                    not 5 <= dist <= 30
                    or abs(offset) > 0.85 * dist
                    or length > 9 * dist
                ):
                    continue
                # Nueve líneas de visión desde la posición de la cámara, hasta la cara.
                for t in np.linspace(0.06, 0.94, 9):
                    sight = LineString([xy, a + u * length * t + v * 0.08])
                    if len(tree.query(sight, predicate="intersects")):
                        break
                else:
                    score = abs(offset) / dist + abs(length / dist - 2) * 0.18
                    result.append((score, f, wall, xy, row))
    return sorted(result, key=lambda item: item[0])


def select(rows, limit=5):
    seen = defaultdict(list)
    for score, f, wall, xy, row in rows:
        key = (f.osm_id, tuple(wall[0]))
        if len(seen[key]) >= limit or any(
            np.linalg.norm(xy - other) < 1.5 for other in seen[key]
        ):
            continue
        seen[key].append(xy)
        yield f, wall, xy, row


def rectify(rgb, wall, xy, heading, top=TOP, margin=MARGIN):
    a, u, v, length, _ = wall
    # La convención de rumbo y centro es la misma que en photos.sample_photo.
    xy_wall = a + np.linspace(margin, 1 - margin, 384)[:, None] * length * u - xy
    bearing = np.degrees(np.arctan2(xy_wall[:, 0], xy_wall[:, 1]))
    elevations = np.degrees(
        np.arctan2(
            np.linspace(top, LOW, 128)[:, None] - photos.CAMERA_HEIGHT,
            np.linalg.norm(xy_wall, axis=1),
        )
    )
    h, w = rgb.shape[:2]
    x = (((bearing - heading) / 360 + 0.5) % 1 * w).astype(int)
    y = ((0.5 - elevations / 180) * h).astype(int)
    return rgb[y, x]


def agreement(a, b):
    """Correlación en dos dimensiones y perfil horizontal, sin buscar traslaciones."""
    x, y = [
        np.asarray(Image.fromarray(im).convert("L").resize((64, 24)), float)
        for im in (a, b)
    ]
    if min(x.std(), y.std()) < 15 or np.abs(x - y).mean() > 32:
        return 0
    if min(x.mean(0).std(), y.mean(0).std()) < 8:
        return 0
    return min(
        float(np.corrcoef(x.ravel(), y.ravel())[0, 1]),
        float(np.corrcoef(x.mean(0), y.mean(0))[0, 1]),
    )


def ridges(im, width):
    """Picos claros estrechos que continúan por la mayor parte de la altura."""
    profile = im.mean(2)
    step = max(2, round(0.36 * im.shape[1] / width))
    delta = profile[:, step:-step] - np.maximum(
        profile[:, : -2 * step], profile[:, 2 * step :]
    )
    peaks = np.where((delta > 23).mean(0) > 0.55)[0] + step
    return [
        float(group.mean() / im.shape[1])
        for group in np.split(peaks, np.where(np.diff(peaks) > step)[0] + 1)
        if group.size
    ]


def read_view(fetcher, row, images=None):
    key = str(uuid.UUID(row["id"]))
    path = "/".join([key[i : i + 2] for i in range(0, 8, 2)] + [key[9:], "sd.jpg"])
    url = (
        "https://panoramax-storage-public-fast.s3.gra.perf.cloud.ovh.net/derivates/"
        + path
    )
    if images is None and url != row["assets"]["sd"]["href"]:
        raise ValueError("unexpected source")
    raw = (
        (images / (key + ".jpg")).read_bytes()
        if images
        else fetcher.get(url, retries=1)
    )
    with Image.open(io.BytesIO(raw), formats=["JPEG"]) as im:
        if im.width != 2 * im.height or not 2048 <= im.width <= 8192:
            raise ValueError("unexpected size")
        return np.asarray(im.convert("RGB"))


def survey(data, proj, catalog, fetcher, images=None):
    groups = defaultdict(list)
    for f, wall, xy, row in select(candidates(data, proj, catalog)):
        try:
            rgb = read_view(fetcher, row, images)
        except (FetchError, OSError, ValueError, KeyError):
            continue
        height, base = layers.building_heights(f.tags, f.osm_id, f.geom.area)
        top = min(12.0, height - base - 0.85)
        if not 3.5 <= top or base > 0:
            continue
        im = rectify(rgb, wall, xy, row["properties"]["view:azimuth"], top)
        if photos._useful(im.reshape(-1, 3)).mean() > 0.68:
            groups[
                f.osm_id, tuple(wall[0]), top, tuple(f.geom.centroid.coords[0])
            ].append(
                (
                    wall,
                    xy,
                    row,
                    im,
                    rectify(rgb, wall, xy, row["properties"]["view:azimuth"], top, 0),
                )
            )
    choices = {}
    for (key, _, top, centroid), views in groups.items():
        # Apartar la segunda toma antes de medir correlaciones.
        withheld = views.pop(1) if len(views) >= 3 else None
        for (wall, xy, row, im, wide), (
            _,
            other,
            second,
            check,
            wide_check,
        ) in itertools.combinations(views, 2):
            if row["id"] == second["id"] or np.array_equal(im, check):
                continue
            score = agreement(im, check)
            if score < 0.65:
                continue
            a, u, v, length, _ = wall
            width = length * (1 - 2 * MARGIN)
            ribs = [
                x
                for x in ridges(im, width)
                if any(abs(x - y) * width < 0.45 for y in ridges(check, width))
            ]
            # Preferir la toma frontal con menor escorzo para texturizar.
            rank = score - 0.08 * abs(length / ((xy - a) @ v) - 2)
            if key in choices and choices[key][0] >= rank:
                continue
            mosaic = public_mosaic.combine(wide, wide_check, length, top)
            if mosaic is None:
                continue
            texture, mask, metrics = mosaic
            sources = [
                dict(
                    id=r["id"],
                    producer=r["properties"]["geovisio:producer"],
                    date=r["properties"]["datetime"],
                    license=r["properties"]["license"],
                    url=r["assets"]["sd"]["href"],
                )
                for r in (row, second)
            ]
            info = dict(
                start=proj.to_geo(*a),
                end=proj.to_geo(*(a + u * length)),
                agreement=round(score, 3),
                sources=sources,
                width_m=length,
                ridges=ribs,
                **metrics,
                eye=[*(xy - np.array(centroid)), photos.CAMERA_HEIGHT],
                target=[
                    *(a + u * length / 2 - np.array(centroid)),
                    (LOW + TOP) / 2,
                ],
                pair_scoring_interval=[MARGIN, 1 - MARGIN],
                estimated_height_band_m=[LOW, top],
                remainder="approximation",
            )
            if withheld:
                info["holdout"] = {
                    "id": withheld[2]["id"],
                    "agreement": round(agreement(im, withheld[3]), 3),
                    "ridges": len(ridges(withheld[3], width)),
                    "extension": public_mosaic.check_extension(
                        texture, mask, withheld[4], MARGIN, np.median(im, axis=(0, 1))
                    ),
                }
            info["confidence"] = (
                "moderate"
                if score >= 0.75 and info.get("holdout", {}).get("agreement", 0) >= 0.65
                else "low"
            )
            choices[key] = (rank, info, texture)
    rules = {"tags": {}}
    report = {}
    for el in data["elements"]:
        if el["type"] != "way" or not public_facades.use(el.get("tags", {})):
            continue
        key = "way/" + str(el["id"])
        if el["id"] not in choices:
            report[key] = {"status": "approximation: insufficient matching views"}
            continue
        _, info, im = choices[el["id"]]
        stream = io.BytesIO()
        Image.fromarray(im).save(stream, format="PNG")
        rules["tags"][key] = {
            "mapgen:survey": json.dumps(
                dict(info, png=base64.b64encode(stream.getvalue()).decode())
            )
        }
        report[key] = info
    return rules, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("osm", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument(
        "--images",
        type=Path,
        help="Fotos locales UUID.jpg de un catálogo STAC autorizado",
    )
    args = parser.parse_args()
    data = json.loads(args.osm.read_text())
    points = [
        (p["lat"], p["lon"])
        for el in data["elements"]
        if public_facades.use(el.get("tags", {}))
        for p in el.get("geometry", [])
    ]
    if not points:
        parser.error("Falta una huella pública OSM con geometría")
    proj = Projection(*np.mean(points, axis=0))
    fetcher = Fetcher(args.folder / "cache")
    if args.catalog:
        catalog = json.loads(args.catalog.read_text())
    else:
        s, w = np.min(points, axis=0)
        n, e = np.max(points, axis=0)
        catalog = json.loads(
            fetcher.get(
                photos.PANORAMAX_URL.format(
                    s=s - 0.0005, n=n + 0.0005, w=w - 0.001, e=e + 0.001, limit=500
                )
            )
        )
    rules, report = survey(data, proj, catalog, fetcher, args.images)
    args.folder.mkdir(parents=True, exist_ok=True)
    for name, out in [("rules", rules), ("report", report)]:
        (args.folder / (name + ".json")).write_text(
            json.dumps(out, indent=2, ensure_ascii=False) + "\n"
        )


def panel(poly, proj, blind, raw, ref, eave):
    """Vuelve a validar ambos extremos en la proyección final, incluso en teselas."""
    if len(raw) > 300000:
        return None
    try:
        info = json.loads(raw)
        top = info["estimated_height_band_m"][1]
        if not 3.5 <= top <= min(12, eave - ref):
            return None
        if (
            not 0.65 <= info["agreement"] <= 1
            or len(info["sources"]) != 2
            or len({r["id"] for r in info["sources"] if r["license"] in LICENSES}) != 2
        ):
            return None
        start, end = [np.array(proj.to_local(*info[k])) for k in ("start", "end")]
        image = base64.b64decode(info.pop("png"), validate=True)
        with Image.open(io.BytesIO(image), formats=["PNG"]) as im:
            if im.size != (384, 128) or im.mode != "RGB":
                return None
            pixels = np.array(im)
        rgb = np.asarray(info["median_rgb"], dtype=float)
        if (
            rgb.shape != (3,)
            or not np.all((rgb >= 0) & (rgb <= 255))
            or len(info["ridges"]) > 64
        ):
            return None
        ribs = [MARGIN + x * (1 - 2 * MARGIN) for x in info["ridges"] if 0 < x < 1]
        openings = info.get("openings", [])
        if len(openings) > 48 or any(
            not (0 <= x0 < x1 <= 1 and 0 <= z0 < z1 <= 1) for x0, x1, z0, z1 in openings
        ):
            return None
        # Extraer el tinte interior de cada vano del mosaico verificado.
        panes = []
        for x0, x1, z0, z1 in openings:
            crop = pixels[
                round(128 * (1 - z1)) : round(128 * (1 - z0)),
                round(384 * x0) : round(384 * x1),
            ]
            if not crop.size:
                return None
            tint = (np.median(crop, axis=(0, 1)) / 255) ** 2.2
            panes.append((x0, x1, z0, z1, tint))
        extent = (0, 1) if "coverage" in info else (MARGIN, 1 - MARGIN)
        for a, u, v, length, inner in public_facades._walls(poly, blind):
            if (
                not inner
                and np.linalg.norm(start - a) < 0.05
                and np.linalg.norm(end - a - u * length) < 0.05
            ):
                left, right = [a + length * u * t + v * 0.045 for t in extent]
                vertices = [
                    [*left, ref],
                    [*right, ref],
                    [*right, ref + top],
                    [*left, ref + top],
                ]
                return (
                    (a, (rgb / 255) ** 2.2, ribs, top, panes),
                    v,
                    vertices,
                    image,
                    info,
                )
    except (
        IndexError,
        SyntaxError,
        ValueError,
        KeyError,
        TypeError,
        OSError,
        AttributeError,
    ):
        return None


if __name__ == "__main__":
    main()
