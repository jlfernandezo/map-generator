"""Mediciones sobre fotos locales anotadas. Exporta reglas JSON sin guardar ningún píxel."""
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image


def measure(image, row):
    if list(image.size) != row["size"]:
        raise ValueError("El encuadre no coincide con la anotación")

    def sample(key):
        x0, y0, x1, y1 = row[key]
        if not (0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height):
            raise ValueError("Muestra fuera de la imagen")
        return np.asarray(image.crop((x0, y0, x1, y1)).convert("RGB"))

    def colour(key):
        return "#%02x%02x%02x" % tuple(np.median(sample(key), axis=(0, 1)).astype(int))

    h, w = sample("opening").shape[:2]
    tags = {"mapgen:mall_node": str(row["entrance"]), "mapgen:mall_sign": row["name"],
            "mapgen:mall_source": row["url"], "mapgen:mall_portal": row["portal"],
            "mapgen:portal_ratio": round(w / h, 3), "mapgen:mall_wall": colour("wall"),
            "mapgen:mall_glass": colour("window")}
    if row.get("placement") == "estimated":
        # Una referencia del inmueble sin puerta verificable sólo prueba la paleta del muro.
        return {key: tags[key] for key in ("mapgen:mall_wall", "mapgen:mall_source")} | {
            "mapgen:mall_placement": "estimated"}
    if "bay_scan" in row:
        # Huecos oscuros contiguos entre machones, con ancho mínimo para excluir montantes.
        line = np.median(sample("bay_scan"), axis=(0, 2))
        dark = line < (line.max() + line.min()) / 2
        starts, ends = np.flatnonzero(np.diff(np.r_[False, dark, False])).reshape(-1, 2).T
        bays = int(np.sum(ends - starts > max(3, len(line) * .055)))
        if 2 <= bays <= 12:
            tags["mapgen:mall_bays"] = bays
    return tags


def rules(rows, directory):
    tags = {}
    for row in rows:
        with Image.open(directory / row["image"]) as image:
            tags[row["osm"]] = measure(image, row)
        for other in row.get("adjacent", []):
            tags[other["osm"]] = {"building:levels": other["levels_estimate"]}
    return {"shop_signs": {"logos": False}, "tags": tags}


if __name__ == "__main__":
    manifest, photos, output = map(Path, sys.argv[1:])
    output.write_text(json.dumps(rules(json.loads(manifest.read_text()), photos), indent=2) + "\n")
