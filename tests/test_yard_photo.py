import json

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box, Polygon

from mapgen import container_yard, yard_photo
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder


def test_manifest_requires_credit_resolution_and_coverage(tmp_path):
    proj = Projection(39., -1.)
    s, w = proj.to_geo(-50, -50)
    n, e = proj.to_geo(50, 50)
    meta = dict(image="test.jpg", date="2024-01", bbox=[w, s, e, n], attribution="test")
    path = tmp_path / "test.json"
    path.write_text(json.dumps(meta))
    bounds = (-50, -50, 50, 50)
    Image.new("RGB", (100, 100)).save(tmp_path / "test.jpg")
    with pytest.raises(ValueError):
        yard_photo.load(path, proj, bounds)
    Image.new("RGB", (250, 250)).save(tmp_path / "test.jpg")
    assert yard_photo.load(path, proj, bounds)[2]["m_per_pixel"] == .4
    with pytest.raises(ValueError):
        yard_photo.load(path, proj, (-60, -50, 50, 50))
    path.write_text(json.dumps(dict(meta, attribution="")))
    with pytest.raises(ValueError):
        yard_photo.load(path, proj, bounds)


def test_rows_perpendicular_to_terminal_and_shared_budget():
    site = box(0, 0, 140, 80)
    image = np.full((320, 560, 3), 165, dtype=np.uint8)
    for i in range(48, 480, 14):
        image[32:280, i:i+9] = (132, 42, 42)
    stacks, report = container_yard.plan(
        [site, site], site, Polygon(), lambda xy: np.zeros(len(xy)),
        dict(max_containers=200, yard_triangles=200), image, site.bounds)
    assert report["rows"][0]["axis_degrees"] == 90
    assert report["compact_stacks"] == len(stacks) > 0
    assert not report["inventory"]
    assert len(set(s.center for s in stacks)) == len(stacks)
    mesh = MeshBuilder()
    container_yard.draw(mesh, stacks, np.array([220]*3))
    assert mesh.triangle_count <= 200 and report["capped"]
