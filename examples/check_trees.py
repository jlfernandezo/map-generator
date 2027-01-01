"""Read check_trees.gd world triangles. Requires python-fcl and numpy."""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import fcl
import numpy as np


def mesh(tri):
    a = fcl.BVHModel()
    a.beginModel(len(tri), 3 * len(tri))
    a.addSubModel(
        tri.reshape(-1, 3).astype(float), np.arange(len(tri) * 3).reshape(-1, 3)
    )
    a.endModel()
    return fcl.CollisionObject(a)


def data(root, far):
    for path in sorted(root.glob("*.glb.list")):
        if ("_lod." in path.name) != far:
            continue
        blob = np.memmap(path.with_suffix(".bin3"), mode="r", dtype="<f4").reshape(
            -1, 3, 3
        )
        pos = 0
        for line in path.read_text().splitlines():
            name, mat, _k, n, x, _y, z = json.loads(line)
            yield name, mat, (round(x, 2), round(z, 2)), blob[pos : pos + n]
            pos += n
        assert pos == len(blob)


def read(root, far):
    trees = defaultdict(list)
    obstacles = defaultdict(list)
    for name, mat, coord, faces in data(root, far):
        if name.startswith("Trees_"):
            part = "wood" if mat == "Bark" else "crown"
            trees[coord, part].append(faces)
        elif name.startswith("DistantGrove"):
            for group in faces.reshape(-1, 14, 3, 3):
                cen = group[8:].reshape(-1, 3).mean(0)
                coord = tuple(np.round(cen[[0, 2]].astype(float), 2))
                trees[coord, "wood"].append(group[8:])
                trees[coord, "crown"].append(group[:8])
        elif (
            name.startswith(
                (
                    "Buildings_",
                    "Details_",
                    "Walls",
                    "RoofGear",
                    "Windows",
                    "Facade",
                    "Entrances",
                    "Fences",
                    "Barriers",
                    "HouseFront_",
                    "FrontFences_",
                    "QuayWalls",
                    "PlatformRoofs",
                    "Traffic_",
                    "ParkedCars_",
                )
            )
            and mat != "Leaves"
        ):
            obstacles[mat or name].append(faces)
    return trees, obstacles


def intersection(a, b):
    """Strict non-coplanar crossing. Ignore edge grazes and faces extending only below ground."""
    a, b = a.astype(float), b.astype(float)

    def plane(t):
        n = np.cross(t[1] - t[0], t[2] - t[0])
        return n / max(np.linalg.norm(n), 1e-12)

    na, nb = plane(a), plane(b)
    direction = np.cross(na, nb)
    if np.linalg.norm(direction) < 1.0e-8:
        return
    direction /= np.linalg.norm(direction)

    def cut(t, origin, norm):
        dist = (t - origin) @ norm
        if dist.max() <= 1.0e-5 or dist.min() >= -1.0e-5:
            return
        i = np.where((dist > 0) != np.roll(dist > 0, -1))[0]
        j = (i + 1) % 3
        return t[i] + (t[j] - t[i]) * (dist[i] / (dist[i] - dist[j]))[:, None]

    u = cut(a, b[0], nb)
    v = cut(b, a[0], na)
    if u is None or v is None:
        return
    begin = max(min(u @ direction), min(v @ direction))
    end = min(max(u @ direction), max(v @ direction))
    if end - begin < 0.001:
        return
    p = u[0] + direction * (begin - u[0] @ direction)
    q = p + direction * (end - begin)
    if max(p[1], q[1]) < 0.001:
        return
    return np.round([p, q], 4).tolist()


def check(root, far):
    trees, obs = read(root, far)
    solid = {k: np.concatenate(f) for k, f in obs.items()}
    groups = {k: mesh(f) for k, f in solid.items()}
    result = []
    for (coord, part), geometry in trees.items():
        m = mesh(np.concatenate(geometry))
        for k, b in groups.items():
            res = fcl.CollisionResult()
            if fcl.collide(
                m,
                b,
                fcl.CollisionRequest(num_max_contacts=1024, enable_contact=True),
                res,
            ):
                tree = np.concatenate(geometry)
                for contact in res.contacts:
                    segment = intersection(tree[contact.b1], solid[k][contact.b2])
                    if segment:
                        result.append((coord, part, k, segment))
                        break
    path = root / ("far.json" if far else "near.json")
    path.write_text(json.dumps(result, indent=1))
    print(
        root.name,
        path.name,
        len({k[0] for k in trees}),
        len({k[0] for k in result}),
        Counter((p, k) for _, p, k, _ in result),
        result[:1],
        flush=True,
    )

    assert trees and not result


if __name__ == "__main__":
    for folder in sys.argv[1:]:
        for far in (False, True):
            check(Path(folder), far)
