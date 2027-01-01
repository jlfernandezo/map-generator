"""Reproduce the paired Swiss controls. All data remain in the specified working directory."""
import json
import sys
from pathlib import Path
from statistics import mean

from replay import download, run
from validate import validate

DTM = ("https://data.geo.admin.ch/ch.swisstopo.swissalti3d/swissalti3d_2019_2683-1247/"
       "swissalti3d_2019_2683-1247_0.5_2056_5728.tif")


BASE_REFERENCE = "https://www.swisstopo.admin.ch/dam/de/sd-web/soHQCQXhr5Kb/Kolloquium_swissBUILDINGS3D_20250425.pdf#page=9"


def summary(rows):
    print("matched", len(rows), "cut", sum(not r["rejection"] for r in rows))
    for target, estimates in (("laser_height_m", ["previous_m", "raw_height_m", "height_m"]),
                              ("lidar_columns_m3", ["raw_columns_m3", "cut_columns_m3"]),
                              ("register_m3", ["raw_volume_m3", "volume_m3"])):
        paired = [r for r in rows if r.get(target) and all(k in r for k in estimates)]
        print(target, "paired", len(paired))
        if not paired:
            continue
        for k in estimates:
            print(k, "MAE", mean(abs(r[k]-r[target]) for r in paired),
                  "MAPE %", 100*mean(abs(r[k]/r[target]-1) for r in paired))


def experiment(folder):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "terrain.tif"
    if not path.exists():
        path.write_bytes(download(DTM))
    terrain = dict(artificial_base=True, base_reference=BASE_REFERENCE, file="../terrain.tif", url=DTM, source="Federal Office of Topography swisstopo",
                   license="LicenseRef-swisstopo-OGD", vertical_crs="EPSG:5728")
    seen = set()
    for name, centre in (("original", (47.3735, 8.5415)), ("reserve", (47.3735, 8.548))):
        root = folder / name
        root.mkdir(exist_ok=True)
        for filename in ("zurich.zip", "ch5.laz"):
            source = folder / "original" / filename
            if name == "reserve" and not (root / filename).exists():
                (root / filename).hardlink_to(source)
        run(root, "zurich", centre=centre, terrain=terrain)
        rows = validate(root, compare=True)
        identifiers = {r["egid"] for r in rows if r["egid"]}
        assert not seen.intersection(identifiers)
        seen.update(identifiers)
        (root / "controls.json").write_text(json.dumps(rows, indent=2))
        summary(rows)


if __name__ == "__main__":
    experiment(Path(sys.argv[1]))
