import json
import sys

import numpy as np
import pytest
from PIL import Image

from mapgen import fusion, gltf, recognize


def test_fit_pinhole():
    pytest.importorskip("scipy")
    pts = np.vstack([fusion.corners(20, 76), fusion.corners(16, 12)])
    camera = [0.69, 0.38, 96, 1100, 410, 600, 1.7]
    pixels = fusion.project(pts, camera)
    fitted, error = fusion.camera_fit(pixels[:, :2], pts, 76, 40)
    assert error < 0.001
    assert np.allclose(fitted, camera, rtol=0.0001)


def test_estimate_shared_supports():
    pytest.importorskip("scipy")
    views = []
    for az in (0.45, 0.8, 1.1):
        cam = [az, 0.4, 92, 1000, 400, 600, 1.7]
        lines = []
        for j in range(1, 10):
            bottom = (-0.38 if j <= 5 else 0.38) * 14
            points = [[bottom, -6.6, 4], [(j / 10 - 0.5) * 30, -14.6, 12]]
            lines.append(fusion.project(points, cam)[:, :2])
        views.append((cam, np.array(lines)))
    (width, z), info = fusion.support_fit(views, 12, 30, 10, 0.8)
    assert width == pytest.approx(14, abs=0.02)
    assert z == pytest.approx(4, abs=0.02)
    assert info["median_px"] < 0.01
    with pytest.raises(recognize.Unresolved):
        fusion.support_fit(views[:1], 12, 30, 10, 0.8)


def test_consensus_without_ground():
    a = np.ones(97)
    a[:6] = 0.1
    w, start, keep = fusion.consensus([a, a, a * 0.3])
    assert start == 6 and np.allclose(w, 1)
    assert keep.tolist() == [True, True, False]
    with pytest.raises(recognize.Unresolved):
        fusion.consensus([a])


@pytest.mark.parametrize("sides", [0, 4, 8])
def test_photo_batch(tmp_path, monkeypatch, sides):
    pytest.importorskip("cv2")
    mask = np.zeros((320, 320))
    mask[30:280, 90:230] = 1
    monkeypatch.setattr(recognize, "segmenter", lambda _: lambda img: mask)
    out = tmp_path / "out"
    for i, color in enumerate(["red", "blue"]):
        Image.new("RGB", (320, 320), color).save(tmp_path / f"{i}.png")
    monkeypatch.setattr(
        sys, "argv", ["fusion", "model", str(tmp_path), str(out), "--sides", str(sides)]
    )
    fusion.main()
    data = json.loads((out / "fusion.json").read_text())
    assert data["mode"] == "envelope" and data["surfaces"] == 1
    mesh, _ = gltf.load_glb(str(out / "model.glb"))[0]
    p, n, uv, _, idx = mesh.arrays()
    assert np.allclose(np.linalg.norm(n, axis=1), 1)
    assert np.all((uv >= 0) & (uv <= 1))
    assert np.all((p * n).sum(axis=1) >= -1e-6)
    assert len(idx) == 3 * data["triangles"]


def test_identical_views_do_not_count_twice(tmp_path):
    report = {}
    for name in ["one", "two"]:
        Image.new("RGB", (64, 64), "green").save(tmp_path / f"{name}.jpg")
        report[name] = {"envelope": []}
    with pytest.raises(recognize.Unresolved):
        fusion.fuse(tmp_path, tmp_path, report)
