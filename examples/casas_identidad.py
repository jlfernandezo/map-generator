"""Pares anónimos de revisión local. Nunca distribuir los recortes o la caché."""
import csv
import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from casas_contraste import reserved
from mapgen.fetch import Fetcher
from mapgen.geo import Projection
from mapgen.photos import search_panoramax


def crop(cache, camera, home):
    # Centrar la esfera para inspección. Las dos marcas delimitan el ancho de la fachada.
    image = np.asarray(Image.open(io.BytesIO(cache.get(camera.panorama_url))).convert("RGB"))
    h, w = image.shape[:2]
    delta = home["front_xy"] - np.array([camera.x, camera.y])
    heading = np.degrees(np.arctan2(*delta))
    centre = int((heading - camera.heading) * w / 360 + w/2)
    rows = slice(round(.285*h), round(.627*h))
    columns = np.arange(centre-round(.146*w), centre+round(.146*w)) % w
    tile = Image.fromarray(image[rows][:, columns]).resize((300, 175))
    draw = ImageDraw.Draw(tile)
    for m in [-.5, .5]:
        v = delta + m * home["front_m"] * np.array(home["axis_xy"])
        x = 150 + ((np.degrees(np.arctan2(*v))-heading+180) % 360-180) * 300*w/(360*len(columns))
        draw.line([x, 96, x, 124], fill="red", width=2)
    return tile


def prepare(root, baseline, selected, cards):
    name = root.name
    path = root / baseline / (name+".json")
    meta = json.loads(path.read_text())
    lat, lon = meta["origin"]["lat"], meta["origin"]["lon"]
    radius = meta["options"]["radius"]
    _, fronts, cameras, held = reserved(root, path, lat, lon, radius)
    other = json.loads((root/"identity"/path.name).read_text())
    assert meta["photos"] == other["photos"] and meta["origin"] == other["origin"]
    by_id = {h["osm_id"]: h for h in other["houses"]}
    assert len(by_id) == len(meta["houses"]) == len(other["houses"])
    proj = Projection(lat, lon)
    train = Fetcher(root/"train", offline=True)
    test = Fetcher(root/"test", offline=True)
    inputs = {p.id: p for p in search_panoramax(train, proj, *proj.to_geo(-radius, -radius),
                                               *proj.to_geo(radius, radius))}
    controls = {p.id: p for p in cameras}
    assert not set(inputs).intersection(controls)
    for i, home in enumerate(meta["houses"]):
        uid = home["osm_id"]
        if selected is not None and uid not in selected:
            continue
        result = by_id[uid]
        assert all(home[k] == result[k] for k in ("front_xy", "axis_xy", "front_m", "floor_z"))
        front = fronts[i][0]
        available = held[i]
        control = min(available, key=lambda v: abs((v["xy"]-front.centre) @ front.axis), default=None)
        ref = controls[control["id"]] if control else None

        def incidence(key):
            camera = inputs[key]
            delta = [camera.x, camera.y] - front.centre
            return abs(delta @ front.axis) / np.linalg.norm(delta)

        old = min(home["facade_match"]["support"], key=incidence, default=None)
        match = result["facade_match"]
        association = match["association"]
        new = association["photo_id"]
        row = dict(site=name, osm=uid, controls=len(available), control=ref.page_url if ref else "",
                   old_source=inputs[old].page_url if old else "", new_source=inputs[new].page_url if new else "",
                   old_card="", new_card="", estimate=match["decision"], street=association["street_id"],
                   portal=association["mapped_portal"], rejected=json.dumps(association["rejected"], sort_keys=True))
        if ref:
            for key in {old: None, new: None}:
                if key is None:
                    continue
                tiles = [crop(test, ref, home), crop(train, inputs[key], home)]
                fields = [field for field, cid in [("old_card", old), ("new_card", new)] if cid == key]
                cards.append((row, fields, tiles))
        yield row


def main(out, original, historical):
    out.mkdir(exist_ok=True, parents=True)
    with (Path(__file__).resolve().parents[1]/"docs/casas/retencion/revision.csv").open() as file:
        common = {int(r["osm"]) for r in csv.DictReader(file) if "-" not in (r["v0"], r["v1"], r["v2"])}
    cards = []
    rows = [r for paths, baseline, selected in [(historical, "final", common), (original, "original", None)]
            for root in paths for r in prepare(root, baseline, selected, cards)]
    rng = random.Random(28)
    rng.shuffle(cards)
    for number, (row, fields, tiles) in enumerate(cards, 1):
        for field in fields:
            row[field] = number
        rng.shuffle(tiles)
        image = Image.new("RGB", (625, 175))
        image.paste(tiles[0], (25, 0))
        image.paste(tiles[1], (325, 0))
        ImageDraw.Draw(image).text((2, 4), str(number), fill="white")
        image.save(out/f"{number:03}.jpg", quality=94)
    with (out/"key.csv").open("w") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "frentes,", len(cards), "pares únicos")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("sites", type=Path, nargs="+")
    parser.add_argument("--historical", type=Path, nargs="+", default=[])
    args = parser.parse_args()
    main(args.output, args.sites, args.historical)
