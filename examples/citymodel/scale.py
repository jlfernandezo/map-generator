"""CPU cost of the optional cut alone on distinct real shells, before OSM filtering."""
import importlib.util
import json
import sys
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import shapely
from pyproj import Transformer

from mapgen import citymodel, cityterrain
from mapgen.geo import Projection
from replay import extract_sample


def benchmark(folder, baseline):
    module = importlib.util.spec_from_file_location("mapgen.baseline", baseline)
    previous = importlib.util.module_from_spec(module)
    module.loader.exec_module(previous)
    lon, lat = Transformer.from_crs(2056, 4326, always_xy=True).transform(2600500, 1199500)
    proj = Projection(lat, lon)
    spec = json.loads((folder / "bern-source.json").read_text())
    spec["file"] = "wide.gml"
    if not (folder / spec["file"]).exists():
        extract_sample(folder / "bern.zip", folder / spec["file"], lat, lon, radius=505)
    report = dict(rejected=Counter())
    solids = citymodel.read(folder / "bern-source.json", proj, shapely.box(-480, -480, 480, 480), report, spec=spec)
    ids = Counter(s.identifier for s in solids)
    shells = [s for s in solids if ids[s.identifier] == 1]
    print(len(shells), "unique shells", report["crs"])
    for size in (50, 200, 500, 1000):
        matches = dict(enumerate(shells[:size]))
        total = sum(len(s.triangles) for s in matches.values())
        if len(matches) < size or total > citymodel.SCENE_BUDGET:
            break
        records = [dict(feat=SimpleNamespace(tags={})) for _ in matches]
        rows = [dict(source_id=s.identifier, status="matched", height_m=s.height, volume_m3=s.volume)
                for s in matches.values()]
        times = [[], []]
        for trial in range(6):
            results = []
            for i in ((0, 1) if trial % 2 == 0 else (1, 0)):
                audit = dict(crs=report["crs"], objects=[r.copy() for r in rows], triangles=total)
                batch = matches.copy()
                start = time.process_time()
                (previous, cityterrain)[i].apply(spec, folder, proj, records, batch, audit)
                times[i].append(1000 * (time.process_time() - start))
                results.append(batch)
            assert all(np.array_equal(results[0][j].triangles, results[1][j].triangles) for j in matches)
        print(size, total, audit["triangles"], audit["terrain"]["applied"], np.median(np.array(times)[:, 1:], axis=1))


if __name__ == "__main__":
    benchmark(Path(sys.argv[1]), sys.argv[2])
