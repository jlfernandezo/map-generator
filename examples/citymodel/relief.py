"""Run the fixed four-area comparison. Downloaded data and per-building controls stay local."""
import json
import shutil
import sys
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

from replay import download, run
from terrain_check import BASE_REFERENCE, DTM
from validate import validate

BERN_LAS = ("https://data.geo.admin.ch/ch.swisstopo.swisssurface3d/swisssurface3d_2023_2600-1199/"
            "swisssurface3d_2023_2600-1199_2056_5728.las.zip")
CENTRES = {"original": (47.3735, 8.5415), "reserve": (47.3735, 8.548),
           "south": (47.3705, 8.5415), "bern": (46.9479341680948, 7.447827221670185)}


def compare(rows, report):
    accepted = {r["osm_id"]: r for r in report["objects"] if r["status"] == "matched"}
    assert set(accepted) == {r["osm"] for r in rows} and len(accepted) == len(rows)
    print("Identities", Counter(r.get("identity", "no_data") for r in rows))
    print("Strict cut", report["terrain"]["applied"], "/", len(rows))
    for r in rows:
        obj = accepted[r["osm"]]
        kept = "terrain_level_m" in obj
        # Both policies use the same P10 when cutting. An abstention restores
        # the unmodified geometry and its integral on exactly the same cells.
        r["strict_height_m"] = r["height_m"] if kept else r["raw_height_m"]
        assert abs(r["strict_height_m"] - obj["height_m"]) < .001
        r["strict_columns_m3"] = r.get("cut_columns_m3" if kept else "raw_columns_m3")
        r["strict_rejection"] = obj.get("terrain_rejection")
    for ref, old, field in (("laser_height_m", "height_m", "height_m"),
                            ("lidar_columns_m3", "cut_columns_m3", "columns_m3")):
        paired = [r for r in rows if r.get(ref) is not None]
        if not paired:
            print(ref, "no data")
            continue
        errors = np.array([[abs(r[key]-r[ref]) for key in ("raw_"+field, old, "strict_"+field)] for r in paired])
        print(ref, len(paired), "MAE raw, previous, strict", errors.mean(axis=0))
        for idx in [0, 1]:
            diff = errors[:, 2] - errors[:, idx]
            print("vs", ("raw", "previous")[idx], "better, worse, equal",
                  (diff < -.001).sum(), (diff > .001).sum(), (abs(diff) <= .001).sum())


def experiment(folder):
    seen = set()
    for label, centre in CENTRES.items():
        name = "bern" if label == "bern" else "zurich"
        root = folder / label
        root.mkdir(parents=True, exist_ok=True)
        dtm = DTM
        if name == "bern":
            dtm = DTM.replace("2683-1247", "2600-1199")
            if not (root / "bern.las").exists():
                archive = root / "laser.zip"
                if not archive.exists():
                    archive.write_bytes(download(BERN_LAS))
                with zipfile.ZipFile(archive) as z, z.open("2600_1199.las") as src, (root / "bern.las").open("wb") as dest:
                    shutil.copyfileobj(src, dest)
        elif label != "original":
            for file in ("zurich.zip", "ch5.laz", "terrain.tif"):
                if not (root / file).exists():
                    (root / file).hardlink_to(folder / "original" / file)
        if not (root / "terrain.tif").exists():
            (root / "terrain.tif").write_bytes(download(dtm))
        terrain = dict(file="terrain.tif", url=dtm, source="Federal Office of Topography swisstopo",
                       license="LicenseRef-swisstopo-OGD", vertical_crs="EPSG:5728",
                       artificial_base=True, base_reference=BASE_REFERENCE)
        run(root, name, centre=centre, terrain=terrain, paired=True)
        rows = validate(root, name=name, compare=True)
        identifiers = {r["egid"] for r in rows if r["egid"]}
        assert not seen.intersection(identifiers)
        seen.update(identifiers)
        report = json.loads((root / f"{name}strict.json").read_text())["city_model"]
        compare(rows, report)
        (root / "controls.json").write_text(json.dumps(rows, indent=2))


if __name__ == "__main__":
    experiment(Path(sys.argv[1]))
