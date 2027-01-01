"""Build an AGL survey and validate the fitted bands on disjoint spatial cells."""

import json
import sys
from pathlib import Path

import numpy as np
import shapely

from examples.massing.export import HERE, CASES
from mapgen import geo, massing, massing_roofs, osm


def readings(key, proj, path):
    if key == "berlin":
        x, y = np.mgrid[-60:60, -60:60] + 0.5
        z = np.zeros_like(x)
        for feat in json.loads(path.read_text())["features"]:
            geom = shapely.transform(
                shapely.geometry.shape(feat["geometry"]),
                lambda lon, lat: proj.to_local(lat, lon),
                interleaved=False,
            )
            mask = shapely.contains_xy(geom, x, y)
            z[mask] = np.maximum(z[mask], feat["properties"]["hoehe"])
        return x.ravel(), y.ravel(), z.ravel(), "Geoportal Berlin / Gebäudehöhen (Laserscan)"
    from pyproj import Transformer

    a = np.load(path)
    cx, cy = Transformer.from_crs(4326, 3857, always_xy=True).transform(*CASES[key][::-1])
    lon, lat = Transformer.from_crs(3857, 4326, always_xy=True).transform(a[:, 0] + cx, a[:, 1] + cy)
    x, y = proj.to_local(lat, lon)
    ground = np.median(a[a[:, 3] == 2, 2])
    print("Ground median", ground)
    return x, y, a[:, 2] - ground, "USGS NY_NewYorkCity EPT / local classified ground"


def compare(key, path, folder):
    proj = geo.Projection(*CASES[key])
    raw = json.loads((HERE / (key + ".json")).read_text())
    fs = osm.parse_osm(raw, proj)
    area = shapely.box(-70, -70, 70, 70)
    kept, plans = massing.collect(fs, area)
    outline = kept[0].geom
    baseline = plans[id(outline)]
    x, y, z, source = readings(key, proj, path)
    valid = shapely.contains_xy(outline, x, y) & (z > 2)
    # Median per occupied metre cell gives equal weight to sparse and dense strips.
    cells = {}
    for a, b, h in zip(x[valid], y[valid], z[valid]):
        cells.setdefault((int(np.floor(a)), int(np.floor(b))), []).append(h)
    x, y, z = np.asarray([(a + 0.5, b + 0.5, np.median(v)) for (a, b), v in sorted(cells.items())]).T
    # Cells at the map boundary can contain returns but have a centre outside the envelope.
    inside = shapely.contains_xy(outline, x, y)
    x, y, z = x[inside], y[inside], z[inside]
    train = (np.floor(x) + np.floor(y)) % 2 == 0
    lat, lon = proj.to_geo(x[train], y[train])
    samples = [[round(a, 8), round(b, 8), round(h, 3)] for a, b, h in zip(lat, lon, z[train])]
    rows = [dict(source=source, datum="roof_above_ground_m", samples=samples)]
    (folder / (key + ".rules.json")).write_text(json.dumps({"buildings": {"roof_observations": rows}}))
    measured = massing_roofs.observations(rows, proj)
    _, revised = massing.collect(fs, area, measured, massing_roofs.viewpoints(raw, proj))
    new = revised[id(outline)]
    print(key, new.observation)
    reference = None
    if key == "berlin":
        from examples.massing.compare import compare as compare_volume

        reference = compare_volume(key, path, measured)

    def predict(plan):
        tops = np.zeros_like(x)
        for b in plan.bands:
            tops[shapely.contains_xy(b.footprint, x, y)] = b.top
        return tops

    old_h, new_h = predict(baseline), predict(new)

    def stats(use):
        actual = z[use]
        report = {"cells": int(use.sum()), "median_agl": float(np.median(actual))}
        for label, h in [("before", old_h), ("after", new_h)]:
            delta = h[use] - actual
            report[label] = dict(
                median_m=float(np.median(h[use])),
                mae_m=float(np.mean(abs(delta))),
                relative_bias_pct=100 * float(delta.sum() / actual.sum()),
            )
        return report

    # Reference as vertical columns to grade. The solid model separately excludes underpasses.
    columns = float(np.mean(z[~train]) * outline.area)
    return dict(
        volume_check=reference,
        train_cells=int(train.sum()),
        validation=stats(~train),
        reference_columns_estimate_m3=columns,
        bands={str(round(h, 3)): stats(~train & (old_h == h)) for h in np.unique(old_h[~train])},
        before=baseline.report(kept[0].osm_id),
        after=new.report(kept[0].osm_id),
    )


if __name__ == "__main__":
    folder = Path(sys.argv[3])
    folder.mkdir(exist_ok=True, parents=True)
    report = {key: compare(key, Path(path), folder) for key, path in zip(("berlin", "plaza"), sys.argv[1:3])}
    (folder / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n")
