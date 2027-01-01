"""Recheck all the original holdouts. Run with a directory of EPT .npy extracts."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

import numpy as np
import shapely

from examples.massing.validate_roofs import CASES, HERE, compare, readings
from mapgen import geo, osm


def check(folder):
    controls = {}
    for key in ("columbia", "mstreet", "salesforce", "interchem", "apparel"):
        path = folder / f"{key}.npy"
        report = compare(key, path, folder)
        rows = report["silhouette"]
        for row in rows:
            assert row["adjusted"] >= row["osm"] - 1e-9, (key, row)
        controls[key] = {
            "profile_iou": rows,
            "validation": report["validation"],
            "bands": report["bands"],
            "observation": report["after"]["roof_observation"],
        }
        if key == "columbia":
            assert report["before"] == report["after"]
            # EPT stores adjusted GPS seconds for these 2021 flights. GPS-UTC was 18 s.
            cloud = np.load(path)
            proj = geo.Projection(*CASES[key])
            footprint = osm.parse_osm(json.loads((HERE / "columbia.json").read_text()), proj)[0].geom
            x, y, z, _, _ = readings(key, proj, path, footprint)
            inside = shapely.contains_xy(footprint, x, y)
            epoch = datetime(1980, 1, 6, tzinfo=timezone.utc)
            for flight in np.unique(cloud[inside, 4]):
                mask = inside & (cloud[:, 4] == flight)
                start = epoch + timedelta(seconds=float(cloud[mask, 5].min()) + 1e9 - 18)
                controls[key].setdefault("flight_checks", []).append({
                    "source_id": int(flight),
                    "first_utc": start.isoformat(),
                    "p99_agl_m": round(float(np.percentile(z[mask], 99)), 2),
                    "max_agl_m": round(float(z[mask].max()), 2),
                })
    return controls


if __name__ == "__main__":
    result = check(Path(sys.argv[1]))
    (HERE / "silhouettes.json").write_text(json.dumps(result, indent=2) + "\n")
