"""Build a camera plan once, using the reference rail profile."""
import argparse
import json
from pathlib import Path

import numpy as np


def route(path, site):
    s, x, y, z = np.loadtxt(path, delimiter=",").T
    start = s[np.argmin(x*x + z*z)] - 50

    def eye(distance):
        return [float(np.interp(start + distance, s, axis)) + offset
                for axis, offset in zip((x, y, z), (0, 2.3, 0))]

    fixed = ([-60, 1, 20], [-90, -5, -30]) if site == "val" else ([55, 3, -25], [62, 2, -85])
    if site == "port":
        fixed = ([132, 27, 112], [-24, -9, -14])
    views, probes = [], []
    # Constant acceleration from rest to 60 km/h over 12 seconds.
    for t in (0, 6, 12):
        d = 0.5 * (60 / 3.6 / 12) * t**2
        a, b = eye(d), eye(d + 22)
        views.append(dict(id=f"cab{t}", eye=a, target=b, seconds=t, kmh=t*5))
        probes.append({"id": f"sight{t}", "mesh": "*", "from": a, "to": b})
        if t != 6:
            views.append(dict(id=f"control{t}", eye=fixed[0], target=fixed[1], seconds=t))
    for i in range(10):
        a, b = eye(i*10), eye((i+1)*10)
        dx, dz = b[0] - a[0], b[2] - a[2]
        side = np.array([-dz, 0, dx]) / np.hypot(dx, dz)
        for lateral in (-1.4, 0, 1.4):
            for height in (0.8, 2.3, 4):
                shift = side * lateral + [0, height - 2.3, 0]
                probes.append({"id": f"clearance{i}_{lateral}_{height}", "mesh": "*",
                               "from": (a + shift).tolist(), "to": (b + shift).tolist()})
    return dict(seed=1, site=site, views=views, probes=probes, sun=[-50, 30, 0],
                textures=[], grounded={}, limits=dict(cpu_ms=5, draws=1500, triangles=1500000,
                                                      mae=3, changed=0.03))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", choices=["val", "scl", "port"])
    parser.add_argument("track", type=Path)
    args = parser.parse_args()
    print(json.dumps(route(args.track, args.site), indent=2))
