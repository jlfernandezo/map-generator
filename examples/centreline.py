"""Passage envelope across every segment of the mapped pedestrian lines."""

from check_surfaces import Path, below, json, np, read, sh, sys

for folder in sys.argv[1:]:
    root = Path(folder)
    meta = json.loads(root.with_suffix(".json").read_text())
    lines = [
        sh.LineString([(x, z) for x, _, z in line["points"]])
        for line in meta["roads"]
        if line["kind"] == "path" and not line["bridge"] and len(line["points"]) > 1
    ]
    if not lines:
        print(root.name, "no path")
        continue
    index = sh.STRtree(lines)
    stems = np.array([[p[0], p[2]] for p in meta["trees"] if p[4] != "shrub"])
    for far in (False, True):
        geom, _ = read(root, far)
        least = 100000
        unresolved = []
        for (xy, k), pieces in geom.items():
            if np.linalg.norm(stems - xy, axis=1).min() > 0.04:
                continue
            poly = below(np.concatenate(pieces), 2.4)
            if not len(poly):
                continue
            value = sh.distance(index.geometries[index.nearest(poly)], poly).min()
            least = min(least, value)
            if value < 0.60:
                unresolved.append((xy, k, round(float(value), 3)))
        print(
            root.name,
            "far" if far else "near",
            round(float(least), 4),
            unresolved[:10],
            len(unresolved),
            flush=True,
        )
        assert not unresolved
