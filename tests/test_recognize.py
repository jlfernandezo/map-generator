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
    assert 12 < mesh.triangle_count < 100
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


def test_preserve_setbacks_and_texture_heights():
    w = np.ones((97, 2))
    w[24:, 0] = 0.65
    w[70:, 1] = 0.8
    mesh = volumes.envelope(box(0, 0, 40, 30), 2, 98, {"envelope": w})
    p, n, uv, _, _ = mesh.arrays()
    assert mesh.triangle_count == 44
    assert set(p[:, 2]) == {2, 25, 26, 71, 72, 98}
    front = n[:, 1] < 0
    assert np.allclose(uv[front, 1], (98 - p[front, 2]) / 96, atol=1e-6)
    rng = np.random.default_rng(2)
    w = rng.random((97, 2))
    knots = volumes._breakpoints(w, 0.005)
    for axis in (0, 1):
        assert (
            np.max(abs(np.interp(np.arange(97), knots, w[knots, axis]) - w[:, axis]))
            <= 0.005
        )


def test_projective_pitch_and_blank():
    from mapgen import corner

    t = np.arange(15) / 14
    y = 180 * t / (1 - 0.18 * t)
    x = np.arange(960) / 4
    curve = np.sum(np.exp(-(((x[:, None] - y) / 1.3) ** 2)), axis=1)
    stops, ratio, _ = corner.intervals([curve, curve], 240)
    assert len(stops) == 15
    assert ratio == pytest.approx(0.82, abs=0.01)
    assert corner.intervals([curve * 0, curve * 0], 240) is None
    assert corner.repeats(np.zeros((768, 512, 3))) is None


def test_oblique_corner_does_not_replace_map(tmp_path):
    from mapgen.elevation_review import render

    y, x = np.indices((320, 320))
    distance = abs(x - 160)
    roof = 30 + 0.5 * distance
    m = (distance <= 90) & (y >= roof) & (y <= 270)
    a = (y - roof) / (270 - roof)
    gray = np.where(
        m, 40 + 100 * (x % 10 < 2) + 110 * (abs(a * 12 - np.round(a * 12)) < 0.11), 0
    ).astype("uint8")
    path = tmp_path / "way_5.png"
    Image.fromarray(gray).convert("RGB").save(path)
    report, result = rec.process(path, lambda _: m, tmp_path, True)
    assert result is None
    assert report["corner"]["intervals"] == 12
    assert report["corner"]["base_to_roof"] == pytest.approx(1, abs=0.025)
    for angle in (0, 45, 90):
        view, count, _ = render(
            tmp_path / "way_5/walls.glb",
            {"height": 250, "top": 35, "centre": 160},
            (320, 320),
            azimuth=angle,
        )
        assert count == 48 and view.getbbox()


def test_mapped_facade_without_tower(tmp_path, monkeypatch):
    from shapely.geometry import mapping

    photos = tmp_path / "images"
    photos.mkdir()
    path = photos / "way_22.jpg"
    Image.new("RGB", (320, 320)).save(path)
    feature = {
        "id": "way/22",
        "properties": {"building": "apartments", "height": "51"},
        "geometry": mapping(box(-0.00015, 0.0009, 0.00015, 0.001)),
    }
    mapped = tmp_path / "map.geojson"
    mapped.write_text(json.dumps({"features": [feature]}))
    monkeypatch.setattr(rec, "segmenter", lambda _: lambda image: mask())
    monkeypatch.setattr(rec, "rhythm", lambda tile, height: {"level_height": 3.2})
    out = tmp_path / "results"
    args = ["unused", photos, out, "--footprints", mapped, "--rectified"]
    rec.main(list(map(str, args)))
    assert json.loads((out / "rules.json").read_text())["tags"] == {}
    monkeypatch.setattr(rec, "camera", lambda path: (0, 0, 0))
    rec.main(list(map(str, args)))
    result = json.loads((out / "rules.json").read_text())
    assert result["tags"] == {"way/22": {"mapgen:floor_height": "3.2"}}
    assert result["buildings"]["volumes"] == {}
    feature["properties"]["building:levels"] = "16"
    report, value = rec.process(path, lambda image: mask(), out, True, [feature])
    assert value is None and "facade_tags" not in report
    feature["properties"] = {"shop": "supermarket"}
    report, value = rec.process(path, lambda image: np.zeros((320, 320)), out, True, [feature])
    assert value is None and report["architecture"]["kind"] == "supermarket"
    assert "photo_rejection" in report


def test_civic_observation_preserves_mass_and_only_textures_confirmed_face(tmp_path, monkeypatch):
    from shapely.geometry import mapping

    photos = tmp_path / "photos"
    photos.mkdir()
    for name in ("south", "north", "south2"):
        Image.new("RGB", (320, 320), "orange").save(photos / (name + ".png"))
    feature = {
        "id": "way/83",
        "properties": {"building": "school", "height": "19", "roof:shape": "flat"},
        "geometry": mapping(box(-.000171, -.000171, .000171, .000171)),
    }
    mapped = tmp_path / "map.geojson"
    mapped.write_text(json.dumps({"features": [feature]}))
    mask = np.zeros((320, 320))
    mask[90:230, 20:300] = 1
    monkeypatch.setattr(rec, "segmenter", lambda _: lambda image: mask)
    monkeypatch.setattr(rec, "camera", lambda path: (.001, 0, 180) if path.stem == "north" else (-.001, 0, 0))
    out = tmp_path / "out"
    rec.main(list(map(str, ["unused", photos, out, "--footprints", mapped, "--rectified"])))
    result = json.loads((out / "rules.json").read_text())
    assert result["tags"]["way/83"]["mapgen:elevations"] == "north,south"
    result["tags"]["way/83"].update(feature["properties"])
    result["tags"]["way/83"]["building:levels"] = "5"
    stats = generate(out / "school.glb", 35.18, -83.38, result)["stats"]
    assert stats["building_details"]["observed_walls"] == 2
    assert "classroom_bays" not in stats["building_details"]
    assert not stats.get("volume_buildings")
    for kind in ("church", "hospital"):
        feature["properties"]["building"] = kind
        row, _ = rec.process(photos / "south.png", lambda _: mask, out, True, [feature])
        assert row["status"] == "wall_candidate"
    feature["properties"]["height"] = "9"
    row, _ = rec.process(photos / "south.png", lambda _: mask, out, True, [feature])
    assert row["status"] == "footprint"
