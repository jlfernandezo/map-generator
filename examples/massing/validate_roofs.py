"""Build an AGL survey and validate the fitted bands on disjoint spatial cells."""

import json
import sys
from pathlib import Path

import numpy as np
import shapely

from examples.massing.export import HERE, CASES
from mapgen import geo, massing, massing_roofs, osm


def readings(key, proj, path, outline):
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
        return x.ravel(), y.ravel(), z.ravel(), None, "Geoportal Berlin / Gebäudehöhen (Laserscan)"
    from pyproj import Transformer

    a = np.load(path)
    cx, cy = Transformer.from_crs(4326, 3857, always_xy=True).transform(*CASES[key][::-1])
    lon, lat = Transformer.from_crs(3857, 4326, always_xy=True).transform(a[:, 0] + cx, a[:, 1] + cy)
    x, y = proj.to_local(lat, lon)
    from examples.massing.download_lidar import SURVEYS

    if SURVEYS[key] == "NY_NewYorkCity":
        ground = np.median(a[a[:, 3] == 2, 2])
        return x, y, a[:, 2] - ground, None, "USGS NY_NewYorkCity EPT / local classified ground"
    # Common local reference from the first swath only, independent roof returns on the second.
    tracks = np.unique(a[:, 4])
    assert len(tracks) >= 2
    fit = a[:, 4] == tracks[0]
    curb = (a[:, 3] == 2) & fit & shapely.contains_xy(outline.buffer(6), x, y)
    assert curb.sum() >= 10
    base = np.median(a[curb, 2])
    return x, y, a[:, 2] - base, fit, f"USGS WA_KingCo_1_2021 / swath {tracks[0]:g} / ground {base:.2f}"


def bin_cells(x, y, z, outline, mask):
    valid = mask & shapely.contains_xy(outline, x, y) & (z > 2)
    cells = {}
    for a, b, h in zip(x[valid], y[valid], z[valid]):
        cells.setdefault((int(np.floor(a)), int(np.floor(b))), []).append(h)
    x, y, z = np.asarray([(a + 0.5, b + 0.5, np.median(v)) for (a, b), v in sorted(cells.items())]).T
    inside = shapely.contains_xy(outline, x, y)
    return x[inside], y[inside], z[inside]


def plot_transition(before, after, x, y, z):
    """Plan view. Same held-out samples on both models, cropped to the southern podium."""
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 950 363">',
        '<rect width="100%" height="100%" fill="#fafafa"/>',
    ]
    for col, (plan, label) in enumerate([(before, "Límite OSM"), (after, "Límite estimado")]):
        dx = 285 + 475 * col
        svg.append(f'<text x="{dx-247}" y="26" font-family="sans-serif" font-size="19">{label}</text>')
        crop = shapely.box(-27, -33, 17, -7)
        for band in plan.bands:
            shade = "#d7cabb" if band.top < 60 else "#607690"
            for poly in massing.layers.polygons_of(crop.intersection(band.footprint), 0):
                pts = " ".join(f"{dx+10*a:.1f},{10-10*b:.1f}" for a, b in poly.exterior.coords)
                svg.append(f'<polygon points="{pts}" stroke="white" stroke-width="1" fill="{shade}"/>')
        for a, b, h in zip(x, y, z):
            if b >= -7:
                continue
            color = "#923614" if h < 55 else "#092449" if h > 100 else "#feb61f"
            svg.append(f'<circle cx="{dx+10*a}" cy="{10-10*b}" r="2.8" fill="{color}"/>')
    svg.append("</svg>")
    (HERE / "plaza_boundary.svg").write_text("\n".join(svg) + "\n")


def silhouette(x, y, reference, before, after):
    """Compare the upper envelope on identical held-out columns from 12 viewing axes."""
    rows = []
    for angle in range(0, 180, 15):
        theta = np.deg2rad(angle)
        projected = np.floor(x * np.cos(theta) + y * np.sin(theta) + 1e-8)
        bins, ix = np.unique(projected, return_inverse=True)

        def profile(values):
            result = np.zeros(len(bins))
            np.maximum.at(result, ix, values)
            return result

        observed = profile(reference)
        row = {"angle": angle}
        for name, h in (("osm", before), ("adjusted", after)):
            p = profile(h)
            row[name] = float(np.minimum(observed, p).sum() / np.maximum(observed, p).sum())
        rows.append(row)
    return rows


def compare(key, path, folder):
    proj = geo.Projection(*CASES[key])
    raw = json.loads((HERE / (key + ".json")).read_text())
    fs = osm.parse_osm(raw, proj)
    area = shapely.box(-70, -70, 70, 70)
    kept, plans = massing.collect(fs, area)
    outline = kept[0].geom
    baseline = plans[id(outline)]
    x, y, z, track, source = readings(key, proj, path, outline)
    if track is not None:
        train_data = bin_cells(x, y, z, outline, track)
        test_data = bin_cells(x, y, z, outline, ~track)
        x, y, z = np.hstack([train_data, test_data])
        train = np.arange(len(x)) < len(train_data[0])
    else:
        x, y, z = bin_cells(x, y, z, outline, True)
        block = 1 if key in ("berlin", "plaza") else 6
        train = (np.floor(x / block) + np.floor(y / block)) % 2 == 0
    lat, lon = proj.to_geo(x[train], y[train])
    samples = [[round(a, 8), round(b, 8), round(h, 3)] for a, b, h in zip(lat, lon, z[train])]
    rows = [dict(source=source, datum="roof_above_ground_m", samples=samples)]
    (folder / (key + ".rules.json")).write_text(json.dumps({"buildings": {"roof_observations": rows}}))
    measured = massing_roofs.observations(rows, proj)
    _, revised = massing.collect(fs, area, measured, massing_roofs.viewpoints(raw, proj))
    new = revised[id(outline)]
    print(key, new.observation)
    if key == "plaza":
        plot_transition(baseline, new, x[~train], y[~train], z[~train])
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
                column_iou=float(np.minimum(h[use], actual).sum() / np.maximum(h[use], actual).sum()),
                median_m=float(np.median(h[use])),
                mae_m=float(np.mean(abs(delta))),
                relative_bias_pct=100 * float(delta.sum() / actual.sum()),
            )
        return report

    # Reference as vertical columns to grade. The solid model separately excludes underpasses.
    columns = float(np.mean(z[~train]) * outline.area)
    return dict(
        silhouette=silhouette(x[~train], y[~train], z[~train], old_h[~train], new_h[~train]),
        volume_check=reference,
        fit_source=source,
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
    for name in sys.argv[4:]:
        report[Path(name).stem] = compare(Path(name).stem, Path(name), folder)
    (folder / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n")
