import json
import sys

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box

from mapgen import recognize as rec
from mapgen import rules, volumes

from .test_volumes import generate

pytest.importorskip("cv2")


def mask():
    a = np.zeros((320, 320))
    a[40:150, 120:200] = 1
    a[150:280, 100:220] = 1
    return a


def test_rejection():
    img = Image.new("RGB", (320, 320))
    for a in (np.zeros((320, 320)), np.ones((320, 320)), np.roll(mask(), -50, axis=0)):
        with pytest.raises(rec.Unresolved):
            rec.observe(img, a)
    a = mask()
    a[40:280, 10:80] = 1
    with pytest.raises(rec.Unresolved):
        rec.observe(img, a)


def test_two_axes():
    img = Image.new("RGB", (320, 320))
    front = rec.observe(img, mask())
    side = rec.observe(img, mask()[::-1])
    spec = rec.profile(front, side)
    assert spec["envelope"][0] == pytest.approx([1, 2 / 3], abs=0.001)
    assert spec["envelope"][-1] == pytest.approx([2 / 3, 1], abs=0.001)
    mesh = volumes.envelope(box(0, 0, 40, 30), 10, 85, spec)
    p, n, _, _, _idx = mesh.arrays()
    assert np.allclose(np.linalg.norm(n, axis=1), 1)
    assert p[:, 2].min() == 10 and p[:, 2].max() == 85
    assert mesh.triangle_count == 772
    with pytest.raises(ValueError):
        volumes.envelope(box(0, 0, 40, 30), 10, 85, dict(spec, ratios=[2, None]))


def test_cli_to_map(tmp_path, monkeypatch):
    Image.new("RGB", (320, 320), "red").save(tmp_path / "way_83.png")
    out = tmp_path / "out"
    monkeypatch.setattr(rec, "segmenter", lambda _: lambda img: mask())
    monkeypatch.setattr(
        sys, "argv", ["recognize", "model", str(tmp_path), str(out), "--rectified"]
    )
    rec.main()
    report = json.loads((out / "report.json").read_text())["way_83"]
    assert report["after"]["mask_iou"] > 0.97
    assert Image.open(out / "way_83" / "comparison.png").size == (1936, 692)
    assert report["before"]["mask_iou"] < 0.9
    assert report["confidence"] == "low"
    cfg = json.loads((out / "rules.json").read_text())
    rules.load_rules(str(out / "rules.json"))
    path = tmp_path / "map.glb"
    stats = generate(path, -33.41, -70.58, cfg)["stats"]
    assert stats["volume_buildings"] == 1
    assert b"Elevation_way_83" in path.read_bytes()
    cfg["buildings"]["volumes"]["way_83"]["ratios"] = [2, None]
    assert generate(path, -33.41, -70.58, cfg)["stats"]["photo_fallback"] == 1


def test_uncertain_base(tmp_path):
    path = tmp_path / "way_1.png"
    Image.new("RGB", (320, 320)).save(path)
    a = mask()
    a[265:] = 0
    a[265:280, 155:165] = 1
    report, result = rec.process(path, lambda img: a, tmp_path, True)
    assert result is None and "base" in report["reason"]


def test_geo_matching():
    from shapely.geometry import mapping

    feature = {
        "id": "way/22",
        "geometry": mapping(box(-0.00015, 0.0009, 0.00015, 0.001)),
    }
    assert rec.associate((0, 0, 0), [feature])[0] == "way/22"
    assert rec.associate((0, 0, 90), [feature]) is None
    assert rec.associate((0, 0, 0), [feature, feature]) is None


def test_rhythm_from_elevation():
    tile = np.zeros((256, 128, 3), dtype=np.uint8)
    tile[:] = np.where(np.arange(256) % 16 < 8, 60, 200)[:, None, None]
    assert rec.rhythm(tile, 51)["level_height"] == pytest.approx(3.2, abs=0.11)
    assert not rec.rhythm(tile, 500)
