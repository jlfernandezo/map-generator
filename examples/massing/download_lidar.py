"""Fetch the NYC or Seattle validation window only. Requires laspy, lazrs, pyproj and curl."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import laspy
import numpy as np
from pyproj import Transformer

from examples.massing.export import CASES

SURVEYS = {
    "interchem": "NY_NewYorkCity",
    "salesforce": "NY_NewYorkCity",
    "apparel": "NY_NewYorkCity",
    "mstreet": "WA_KingCo_1_2021",
    "columbia": "WA_KingCo_1_2021",
    "plaza": "NY_NewYorkCity",
    "alden": "WA_KingCo_1_2021",
    "arctic": "WA_KingCo_1_2021",
    "dexter": "WA_KingCo_1_2021",
    "cyrene": "WA_KingCo_1_2021",
    "park": "WA_KingCo_1_2021",
}


def fetch(folder, key="plaza"):
    url = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/" + SURVEYS[key] + "/"
    center = np.array(Transformer.from_crs(4326, 3857, always_xy=True).transform(*CASES[key][::-1]))

    def get(name):
        path = folder / Path(name).name
        subprocess.run(["curl", "-fsSL", "--retry", "2", url + name, "-o", str(path)], check=True)
        return path

    meta = json.loads(get("ept.json").read_text())
    assert meta["srs"]["horizontal"] == "3857"
    bounds = np.asarray(meta["bounds"])

    def collect(key):
        hierarchy = json.loads(get("ept-hierarchy/" + key + ".json").read_text())
        for name, count in hierarchy.items():
            depth, x, y, z = map(int, name.split("-"))
            width = (bounds[3:] - bounds[:3]) / 2**depth
            start = bounds[:3] + np.array([x, y, z]) * width
            if np.any((start > np.r_[center + 65, 210]) | (start + width < np.r_[center - 65, 0])):
                continue
            if count < 0:
                yield from collect(name)
            else:
                yield name

    def read(key):
        f = laspy.read(get("ept-data/" + key + ".laz"))
        xyz = f.xyz
        xyz[:, :2] -= center
        return np.c_[xyz, f.classification, f.point_source_id, f.gps_time][np.all(abs(xyz[:, :2]) < 65, axis=1)]

    with ThreadPoolExecutor(4) as pool:
        return np.vstack(list(pool.map(read, collect("0-0-0-0"))))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        np.save(sys.argv[1], fetch(Path(folder), *sys.argv[2:]))
