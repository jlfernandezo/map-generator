"""Offline check of shop-band appearance and exact name OCR. Never save crops or OCR text."""

import csv
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from shapely.geometry import box

from mapgen import forecourts, fuel_evidence, fuel_site, layers, osm, photos
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.rules import load_rules


def check_name(chip, brand):
    stream = io.BytesIO()
    Image.fromarray(chip).resize((chip.shape[1] * 6, chip.shape[0] * 6)).save(stream, "PNG")
    result = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
        input=stream.getvalue(),
        capture_output=True,
        check=True,
        timeout=9,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    )
    return any(
        row["text"].casefold() == brand.casefold() and float(row["conf"]) >= 65
        for row in csv.DictReader(result.stdout.decode(errors="replace").splitlines(), delimiter="\t")
    )


def check(meta_path, cache):
    here = Path(__file__).parent
    data = json.loads((here / "context" / meta_path.name).read_text())
    meta = json.loads(meta_path.read_text())
    proj = Projection(data["lat"], data["lon"])
    features = osm.parse_osm(data, proj)
    area = box(-95, -95, 95, 95)
    records = []
    for f in features:
        if f.kind == "building":
            height, low = layers.building_heights(f.tags, f.osm_id, f.geom.area)
            records.append({"feat": f, "poly": f.geom, "height": height, "min_height": low})
    forecourts.associate(records, data, proj, area)
    fuel_site.prepare(records, features, data, proj, area, load_rules())
    source = Fetcher(cache, offline=True)
    for row in meta["stats"]["fuel_evidence"]:
        if not row.get("shop_band"):
            continue
        rec = next(r for r in records if r["feat"].osm_id == row["osm_id"])
        brand = rec["fuel"].tags.get("brand")
        if not brand:
            continue
        tone = np.array(list(bytes.fromhex(row["shop_band"][1:])))
        for extension in (".geojson", ".check.geojson"):
            catalog = json.loads((here / "photo" / (meta_path.stem + extension)).read_text())
            matched, errors = 0, []
            for f in catalog["features"]:
                if extension == ".check.geojson":
                    assert f["id"] not in {item["id"] for item in meta["photos"]}
                x, y = proj.to_local(*f["geometry"]["coordinates"][::-1])
                url = f["assets"]["sd"]["href"]
                img = np.asarray(Image.open(io.BytesIO(source.get(url))).convert("RGB"))
                p = photos.Photo(
                    "panoramax",
                    f["id"],
                    x,
                    y,
                    f["properties"]["view:azimuth"],
                    f["properties"]["pers:interior_orientation"]["field_of_view"],
                    url,
                )
                chip = fuel_evidence.shop_band(rec["fuel_site"], p, img)
                if chip is None:
                    continue
                errors.append(float(np.mean(np.abs(np.median(chip, axis=(0, 1)) - tone))))
                matched += int(check_name(chip, brand))
            print(
                extension,
                "sampled",
                len(errors),
                "of",
                len(catalog["features"]),
                "OCR hits",
                matched,
                "RGB MAE",
                round(float(np.mean(errors)), 2) if errors else None,
            )


if __name__ == "__main__":
    check(Path(sys.argv[1]), sys.argv[2])
