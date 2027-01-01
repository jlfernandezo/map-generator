"""Comparación emparejada de GLB. Ejecutar con el proyector reservado de 7c60439."""
import csv
import json
from pathlib import Path
import sys

import numpy as np

from casas_contraste import panel_colour, reserved


def rows(paths):
    original = json.loads(paths[0].read_text())
    lat, lon = (original["origin"][key] for key in ("lat", "lon"))
    scene, fronts, cameras, held = reserved(paths[0].parent.parent, paths[0], lat, lon, original["options"]["radius"])
    controls = {cam.id: cam for cam in cameras}
    versions = []
    for path in paths:
        data = json.loads(path.read_text())
        assert data["origin"] == original["origin"]
        photos = {p["id"]: p for p in data["photos"]}
        assert not set(controls).intersection(photos)
        assert data["photos"] == original["photos"]
        houses = {h["osm_id"]: h for h in data["houses"]}
        assert len(houses) == len(scene["houses"]) == len(data["houses"])
        versions.append((path.with_suffix(".glb"), houses, photos))
    for i, home in enumerate(scene["houses"]):
        oid = home["osm_id"]
        front = fronts[i][0]

        def incidence(x, y):
            delta = [x, y] - front.centre
            return abs(delta @ front.axis) / np.linalg.norm(delta)

        samples = held[i]
        control = min(samples, key=lambda view: incidence(*view["xy"])) if samples else None
        row = {"osm": oid, "controls": len(samples),
               "reserved": controls[control["id"]].page_url if control else ""}
        for k, (model, houses, photos) in enumerate(versions):
            other = houses[oid]
            assert all(home[key] == other[key] for key in ("front_xy", "front_m", "floor_z", "axis_xy"))
            match = other["facade_match"]
            support = [photos[key] for key in match["support"]]
            row[f"support_{k}"] = len(support)
            row[f"decision_{k}"] = match.get("decision", match["status"])
            row[f"source_{k}"] = min(support, key=lambda p: incidence(
                p["position"][0], -p["position"][2]))["url"] if support else ""
            if samples:
                colour = panel_colour(model, front, home["floor_z"])
                error = np.mean([abs(v.get("raw", v["rgb"]) - colour) for v in samples])
                row[f"mae_{k}"] = round(float(error), 5)
            else:
                row[f"mae_{k}"] = ""
        yield row


if __name__ == "__main__":
    result = list(rows([Path(p) for p in sys.argv[1:]]))
    if result:
        writer = csv.DictWriter(sys.stdout, fieldnames=result[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(result)
