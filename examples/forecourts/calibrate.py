"""Estimate column centres from manually identified underside corners and column heads."""
import json
from pathlib import Path

import numpy as np

from mapgen.geo import Projection


def rules(data, obs):
    roof = next(e for e in data["elements"] if e["type"] == "way" and e["id"] == obs["way"])
    proj = Projection(data["lat"], data["lon"])
    rows, target = [], []
    for index, u, v in obs["controls"]:
        pt = roof["geometry"][index]
        x, y = proj.to_local(pt["lat"], pt["lon"])
        rows.extend([[x, y, 1, 0, 0, 0, -u*x, -u*y], [0, 0, 0, x, y, 1, -v*x, -v*y]])
        target.extend([u, v])
    solution, _, rank, _ = np.linalg.lstsq(rows, target, rcond=None)
    if rank < 8:
        raise ValueError("Need four non-collinear control points")
    transform = np.append(solution, 1).reshape(3, 3)
    locations = []
    for u, v in obs["columns"]:
        x, y, w = np.linalg.solve(transform, [u, v, 1])
        if abs(w) < 1e-9:
            raise ValueError("Unstable projection")
        lat, lon = proj.to_geo(x/w, y/w)
        locations.append(f"{lat:.8f},{lon:.8f}")
    return {"tags": {f"way/{roof['id']}": {"mapgen:photo_pillars": ";".join(locations),
                                            "mapgen:pillar_colour": obs["colour"]}}}


if __name__ == "__main__":
    root = Path(__file__).parent
    for name, obs in json.loads((root / "photo/controls.json").read_text()).items():
        data = json.loads((root / (name + ".json")).read_text())
        (root / "photo" / (name + ".json")).write_text(json.dumps(rules(data, obs), indent=2) + "\n")
