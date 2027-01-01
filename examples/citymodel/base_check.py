"""External negative control. Never declare an artificial foundation from the offset."""
import json
import argparse
from collections import Counter
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer

from mapgen import citymodel
from mapgen.cityterrain import Terrain
from mapgen.geo import Projection
from replay import SITES, download, run

ROOT = "https://download1.bayernwolke.de/a/"
MODEL = ROOT + "lod2/citygml/690_5334.gml"
GRID = ROOT + "dgm/dgm1/691_5334.tif"


def audit(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for url, name in ((GRID, Path(GRID).name), (MODEL, "munich.gml")):
        file = folder / name
        if not file.exists():
            file.write_bytes(download(url))
    lat, lon = Transformer.from_crs(25832, 4326, always_xy=True).transform(691500, 5334500)[::-1]
    proj = Projection(lat, lon)
    spec = dict(source="Bayerische Vermessungsverwaltung", license="CC-BY-4.0", url=MODEL,
                file="munich.gml", vertical_crs="EPSG:7837")
    manifest = folder / "munich-grid-source.json"
    manifest.write_text(json.dumps(spec))
    report = dict(rejected=Counter())
    solids = citymodel.read(manifest, proj, shapely.box(-480, -480, 480, 480), report)
    grid = Terrain(folder / Path(GRID).name, proj, report["crs"], spec["vertical_crs"])
    rows = []
    for solid in solids:
        try:
            low, high = grid.interval(solid.footprint)
        except ValueError as exc:
            report["rejected"][str(exc)] += 1
            continue
        rows.append(dict(source_id=solid.identifier, base=solid.ground, p10=low, p90=high,
                         offset=low-solid.ground))
    (folder / "base-check.json").write_text(json.dumps(dict(report=report, terrain=GRID, rows=rows)))
    print(report, len(rows), "/", len(solids))
    if rows:
        offsets = np.array([r["offset"] for r in rows])
        print("P10, P50, P90, MAE, positive", np.percentile(offsets, [10, 50, 90]),
              np.mean(abs(offsets)), np.sum(offsets > 0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--scene", action="store_true")
    args = parser.parse_args()
    audit(args.folder)
    if args.scene:
        source = "Bayerische Vermessungsverwaltung"
        SITES["munich"] = (48.1372, 11.5761, source, MODEL, ".gml")
        run(args.folder, "munich")
        output = args.folder / "munichafter.glb"
        intact = output.read_bytes()
        run(args.folder, "munich", terrain=dict(file=Path(GRID).name, source=source, url=GRID,
                                               license="CC-BY-4.0", vertical_crs="EPSG:7837"))
        report = json.loads(output.with_suffix(".json").read_text())["city_model"]
        assert report["matched"] and report["terrain_error"] == "unconfirmed_artificial_base"
        assert output.read_bytes() == intact
        print("Unconfirmed artificial base, intact GLB verified")
