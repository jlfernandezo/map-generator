"""Audit instantaneous rectangular envelopes in the CSV from traffic_capture.gd."""
import json
import sys
from collections import Counter

import numpy as np

from mapgen.vehicles import SIZES


def contacts(frame, moving):
    # frame columns: tick, id, edge, x, y, z, tangent x/z, half length, speed, half width.
    i, j = np.triu_indices(len(frame), 1)
    delta = frame[i, 3:6] - frame[j, 3:6]
    reach = np.hypot(frame[:, 8], frame[:, 10])
    close = ((i < moving) & (np.abs(delta[:, 1]) < 1.5) &
             (delta[:, 0]**2 + delta[:, 2]**2 < (reach[i] + reach[j])**2))
    i, j, delta = i[close], j[close], delta[close][:, [0, 2]]
    u, v = frame[i, 6:8], frame[j, 6:8]
    for axis in (u, v):
        axis /= np.linalg.norm(axis, axis=1)[:, None]
    c = np.abs((u * v).sum(1))
    s = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    length, width = frame[:, 8], frame[:, 10]

    def inside(a, b, direction):
        forward = np.abs((delta * direction).sum(1))
        lateral = np.abs(delta[:, 0] * direction[:, 1] - delta[:, 1] * direction[:, 0])
        return ((forward < length[a] + length[b]*c + width[b]*s) &
                (lateral < width[a] + length[b]*s + width[b]*c))

    hit = inside(i, j, u) & inside(j, i, v)
    return [(int(frame[a, 1]), int(frame[b, 1])) for a, b in zip(i[hit], j[hit])]


def audit(meta, trace):
    parked = [[0, -i-1, -1, x, y, z, np.cos(yaw), -np.sin(yaw), 2.3, 0, .9]
              for i, (x, y, z, yaw) in enumerate(meta["furniture"].get("parked_cars", []))]
    rows = np.loadtxt(trace, delimiter=",", converters={10: lambda kind: SIZES[kind][1]/2}, encoding="utf8")
    counts = Counter()
    first = {}
    for frame in np.split(rows, np.flatnonzero(np.diff(rows[:, 0])) + 1):
        for pair in contacts(np.vstack((frame, parked)) if parked else frame, len(frame)):
            counts[pair] += 1
            first.setdefault(pair, int(frame[0, 0]))
    print("pairs", len(counts), "samples", sum(counts.values()), "parked", sum(n for (_, j), n in counts.items() if j < 0))
    print("mean active", len(rows)/1200, "moving", np.count_nonzero(rows[:, 9] > .1)/1200)
    for pair, count in counts.items():
        print("pair", *pair, "first_tick", first[pair], "samples", count)
    for car in np.unique(rows[:, 1]):
        edges = rows[rows[:, 1] == car, 2].astype(int)
        print(int(car), edges[np.r_[True, np.diff(edges) != 0]].tolist())
    return bool(counts)


if __name__ == "__main__":
    with open(sys.argv[1]) as source:
        overlap = audit(json.load(source), sys.argv[2])
    if overlap and "--fail-on-overlap" in sys.argv[3:]:
        raise SystemExit(1)
