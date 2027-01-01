"""Generate controlled GLBs on the first 2 km of the Puerto–Limache alignment."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

from mapgen import props
from mapgen.geo import Projection
from mapgen.gltf import Material, MeshBuilder, Node, write_glb


def corridor_fixture(folder, route):
    """Use the normal corridor CLI with a fixed offline response for Overpass."""
    from mapgen import cli, fetch

    points = route["geometry"]["coordinates"][:20]
    path = folder / "track.geojson"
    path.write_text(json.dumps({"type": "LineString", "coordinates": points}))
    elements = [dict(type="way", id=1, tags={"railway": "rail"},
                     geometry=[dict(lat=y, lon=x) for x, y in points])]
    for i, (x, y) in enumerate(points):
        for j in range(8):
            elements.append(dict(type="node", id=100 + 8 * i + j, lat=y + 0.00005 * (j + 1), lon=x,
                                 tags={"natural": "tree", "leaf_type": "broadleaved"}))
    with patch.object(fetch.Fetcher, "post_form", return_value=json.dumps({"elements": elements}).encode()):
        status = cli.main(["corridor", "--path", str(path), "--output", str(folder),
                           "--cache-dir", str(folder / "cache"), "--instancing", "--flat", "--offline",
                           "--no-download-textures", "--texture-size", "128", "--backdrop", "0",
                           "--far-buildings", "0", "--chunk-along", "1000", "--corridor-width", "60"])
    if status:
        raise SystemExit(status)
    return json.loads((folder / "corredor.json").read_text())["pieces"][0]


def build(folder, corridor=False):
    folder.mkdir(parents=True, exist_ok=True)
    route = Path(__file__).parents[2] / "ejemplos/metro_valparaiso.geojson"
    route = json.loads(route.read_text(encoding="utf-8"))
    lon, lat = np.array(route["geometry"]["coordinates"]).T
    xy = np.column_stack(Projection(lat[0], lon[0]).to_local(lat, lon))
    distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]

    def along(s):
        return np.column_stack([np.interp(s, distance, axis) for axis in xy.T])

    if corridor:
        piece = corridor_fixture(folder, route)
        x, _, z = piece["offset"]
        camera = along(np.linspace(0, piece["to_m"], 101)) - [x, -z]
        (folder / "camera.json").write_text(json.dumps(camera.tolist()))
        return

    (folder / "camera.json").write_text(json.dumps(along(np.arange(0, 2020, 20)).tolist()))
    rng = np.random.default_rng(42)
    model = MeshBuilder()
    props.blob(model, [0, 0, 4], [2, 2, 3], rng, (0.3, 0.6, 0.2))
    for name, n, width in [("rail", 1000, 40), ("dense", 12000, 300)]:
        s = rng.uniform(0, 2000, n)
        lateral = (along(s + 1) - along(s))[:, ::-1] * [1, -1]
        pos = along(s) + lateral * (rng.uniform(6, width, n) * rng.choice([-1, 1], n))[:, None]
        rows = np.column_stack([pos, np.zeros(n), rng.uniform(0, 6, n), rng.uniform(.8, 1.2, (n, 2))])
        write_glb(str(folder / f"{name}.glb"), [Node("Trees_test", [(model, 0)], rows)], [Material("Leaves")])


if __name__ == "__main__":
    build(Path(sys.argv[1]), "--corridor" in sys.argv[2:])
