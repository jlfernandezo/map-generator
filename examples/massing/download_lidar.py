"""Fetch the NYC validation window only. Requires laspy, lazrs, pyproj and curl."""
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

URL = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/NY_NewYorkCity/"
CENTER = np.array(Transformer.from_crs(4326, 3857, always_xy=True).transform(*CASES["plaza"][::-1]))


def fetch(folder):
    def get(name):
        path = folder / Path(name).name
        subprocess.run(["curl", "-fsSL", "--retry", "2", URL + name, "-o", str(path)], check=True)
        return path

    meta = json.loads(get("ept.json").read_text())
    assert meta["reprojection"]["out"] == "EPSG:3857"
    bounds = np.asarray(meta["bounds"])

    def collect(key):
        hierarchy = json.loads(get("ept-hierarchy/" + key + ".json").read_text())
        for name, count in hierarchy.items():
            depth, x, y, z = map(int, name.split("-"))
            width = (bounds[3:] - bounds[:3]) / 2**depth
            start = bounds[:3] + np.array([x, y, z]) * width
            if np.any((start > np.r_[CENTER + 65, 210]) | (start + width < np.r_[CENTER - 65, 0])):
                continue
            if count < 0:
                yield from collect(name)
            else:
                yield name

    def read(key):
        f = laspy.read(get("ept-data/" + key + ".laz"))
        xyz = f.xyz
        xyz[:, :2] -= CENTER
        return np.c_[xyz, f.classification][np.all(abs(xyz[:, :2]) < 65, axis=1)]

    with ThreadPoolExecutor(4) as pool:
        return np.vstack(list(pool.map(read, collect("0-0-0-0"))))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        np.save(sys.argv[1], fetch(Path(folder)))
