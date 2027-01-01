import json
from pathlib import Path

import numpy as np
import pytest
from shapely.affinity import rotate
from shapely.geometry import box

from mapgen import scene, volumes
from mapgen.geo import Projection

from .test_mapgen import FakeFetcher

RULES = json.loads((Path(__file__).parents[1] / "examples/cruz_del_sur.json").read_text())
SPEC = RULES["buildings"]["volumes"]["tower"]


def generate(out, lat, lon, rules):
    proj = Projection(lat, lon)
    coords = [proj.to_geo(x, y) for x, y in box(-19, -19, 19, 19).exterior.coords]
    way = {
        "type": "way",
        "id": 83,
        "tags": {"building": "office", "height": "75", "building:levels": "21", "roof:shape": "flat"},
        "geometry": [{"lat": y, "lon": x} for y, x in coords],
    }

    class Local(FakeFetcher):
        def post_form(self, *args, **kwargs):
            return json.dumps({"elements": [way]}).encode()

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(scene, "Fetcher", Local)
        return scene.generate(
            scene.Options(
                lat=lat,
                lon=lon,
                radius=65,
                output=str(out),
                resolution=2,
                flat=True,
                download_textures=False,
                trees=False,
                ml_buildings=False,
                photos=False,
                landmarks=False,
                roads=False,
                rules={"context": "urban", **rules},
            )
        )


@pytest.mark.parametrize("lat,lon", [(-33.41, -70.58), (51.51, -0.12), (35.68, 139.76)])
def test_volume_export(tmp_path, lat, lon):
    out = tmp_path / "tower.glb"
    result = generate(out, lat, lon, RULES)
    assert result["stats"]["volume_buildings"] == result["stats"]["buildings"] == 1
    assert b"VolumeGlass" in out.read_bytes()


def test_rotated_taper():
    poly = rotate(box(-20, -10, 20, 10), 37)
    spec = {
        "bays": [9, 6],
        "sections": [{"size": [1, 1]}, {"size": [0.7, 0.8], "floors": 9}, {"size": [0.6, 0.6], "floors": 3}],
    }
    for mesh in volumes.build(poly, 5, 53, spec):
        pos, normals, _, _, idx = mesh.arrays()
        assert np.allclose(np.linalg.norm(normals, axis=1), 1)
        a, b, c = pos[idx].reshape(-1, 3, 3).transpose(1, 0, 2)
        assert np.all((np.cross(b - a, c - a) * normals[idx[::3]]).sum(axis=1) > 0)
        assert pos[:, 2].max() <= 53


def test_inverted():
    solid, glass = volumes.build(box(-19, -19, 19, 19), 0, 75, SPEC)
    p = solid.arrays()[0]
    assert p[p[:, 2] == 0, 0].max() == 7.5
    assert p[p[:, 2] == 75, 0].max() == 19
    assert glass.arrays()[0][:, 0].max() == pytest.approx(18.1)
    assert glass.triangle_count == (18 * 13 * 4 + 12) * 2
    with pytest.raises(ValueError):
        volumes.build(box(0, 0, 38, 38), 0, 75, dict(SPEC, bays=[13, 0]))
