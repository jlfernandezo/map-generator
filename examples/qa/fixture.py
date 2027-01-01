from contextlib import redirect_stdout
from unittest.mock import patch

from mapgen import cli
from mapgen.geo import Projection


def generate(path):
    proj = Projection(-33.44, -70.65)

    def way(i, points, **tags):
        geometry = [dict(zip(("lat", "lon"), proj.to_geo(x, y))) for x, y in points]
        return dict(type="way", id=i, geometry=geometry, tags=tags)

    data = {"elements": [
        way(1, [(0, -100), (0, 100)], railway="rail"),
        way(2, [(-100, 0), (100, 0)], highway="residential"),
        way(3, [(12, 12), (28, 12), (28, 27), (12, 27), (12, 12)], building="yes", height="12"),
    ]}
    with (patch("mapgen.scene.fetch_osm", return_value=data),
          path.with_suffix(".summary.json").open("w", encoding="utf8") as summary,
          redirect_stdout(summary)):
        code = cli.main(["generate", "-33.44", "-70.65", "--radius", "65", "--flat",
                         "--offline", "--no-photos", "--no-ml-buildings", "--quiet",
                         "--no-download-textures", "--texture-size", "256",
                         "--cache-dir", str(path.parent / "cache"), "-o", str(path)])
    if code:
        raise RuntimeError("mapgen generate failed")
