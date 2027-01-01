"""Check flat test scenes, Godot Y-up. Sidewalk occupancy is a review flag, not necessarily an obstruction."""

import shapely as sh
from check_trees import Path, data, json, np, read, sys
from regional_clearance import axes


def surface(root):
    faces = {}
    for n, mat, xy, t in data(root, False):
        for key in ("Roads", "Sidewalks", "Paths", "Platforms", "TreePits"):
            if n.startswith(key):
                faces.setdefault(key, []).append(t)
    out = {}
    for k, pieces in faces.items():
        t = np.concatenate(pieces)
        flat = t[np.ptp(t[:, :, 1], axis=1) < 0.04]
        if len(flat):
            polys = sh.polygons(flat[:, :, [0, 2]])
            out[k] = sh.union_all(polys[sh.area(polys) > 1e-6], grid_size=0.001)
            sh.prepare(out[k])
    return out


def below(t, level):
    # Project the clipped polygon of each 3D triangle, including both edge crossings.
    p = t[t[:, :, 1].min(axis=1) < level]
    if not len(p):
        return np.empty(0, object)
    a = p.copy().astype(float)
    b = np.roll(a, -1, axis=1)
    cut = (a[:, :, 1] < level) != (b[:, :, 1] < level)
    cross = np.full_like(a, np.nan)
    delta = b[cut] - a[cut]
    cross[cut] = a[cut] + delta * ((level - a[cut, 1]) / delta[:, 1])[:, None]
    a[a[:, :, 1] >= level] = np.nan
    pts = np.concatenate([a, cross], axis=1)[:, :, [0, 2]]
    mask = np.isfinite(pts[:, :, 0])
    pts[~mask] = np.repeat(
        pts[np.arange(len(pts)), mask.argmax(axis=1)], (~mask).sum(axis=1), axis=0
    )
    return sh.convex_hull(sh.multipoints(pts))


def audit(root, xml):
    surf = surface(root)
    meta = json.loads(root.with_suffix(".json").read_text())
    stems = np.array([[p[0], p[2]] for p in meta["trees"] if p[4] != "shrub"])
    rail = sh.union_all(axes(xml)) if root.name.startswith("AU") else None
    for far in (False, True):
        trees, _obs = read(root, far)
        reports = {}
        gap = 1e9
        for (xy, part), pieces in trees.items():
            nearest = np.linalg.norm(stems - xy, axis=1).min()
            if nearest > 0.04:
                assert not far
                continue
            t = np.concatenate(pieces)
            allp = sh.convex_hull(sh.multipoints(t[:, :, [0, 2]]))
            if rail is not None:
                repro = sh.convex_hull(sh.multipoints(t[:, :, [0, 2]] * [1, -1]))
                gap = min(gap, sh.distance(rail, repro).min())
            for k, poly in surf.items():
                if k == "TreePits" or not np.any(sh.intersects(poly, allp)):
                    continue
                base = sh.intersects_xy(poly, *xy)
                low = below(t, 4.2 if k == "Roads" else 2.4)
                flag = "high"
                if np.any(sh.intersects(poly, low)):
                    flag = "low"
                    if base:
                        flag = (
                            "pit"
                            if sh.intersects_xy(surf.get("TreePits"), *xy)
                            else "base"
                        )
                reports.setdefault(k + "-" + part + "-" + flag, []).append(xy)
        name = "walkfar" if far else "walknear"
        (root / (name + ".json")).write_text(json.dumps(reports))
        print(
            root.name,
            name,
            {k: len(v) for k, v in sorted(reports.items())},
            round(gap, 4) if rail is not None else "",
            flush=True,
        )

        assert gap >= 3.60
        assert not any(
            k.startswith("Roads-")
            and not k.endswith("-high")
            or "-crown-" in k
            and not k.endswith("-high")
            for k in reports
        )


if __name__ == "__main__":
    for folder in sys.argv[2:]:
        audit(Path(folder), sys.argv[1])
