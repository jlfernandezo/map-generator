import io
import base64
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from shapely import STRtree
from shapely.geometry import box, mapping

from mapgen.geo import Projection
from mapgen.residential_panels import panels
from mapgen.residential_survey import (
    match_heights,
    candidates,
    cameras,
    assess,
    compile_rules,
    rectify,
)

proj = Projection(0, 0)
poly = box(-6, 0, 6, 16)
target = SimpleNamespace(geom=poly, tags={"height": "15", "building": "apartments"})
targets = {"way/1": target}


def test_height_overlap_units_and_conflicts():
    g = box(*proj.to_geo(-6, 0)[::-1], *proj.to_geo(6, 16)[::-1])
    row = dict(geometry=mapping(g), properties={"roof": 50})

    def match(rows):
        return match_heights(targets, {"features": rows}, proj, "roof", 0.3048)

    assert match([row])["way/1"] == {"height": 15.24, "iou": 1}
    assert not match([row, row])
    assert not match([dict(row, properties={"roof": -5})])
    assert not match([dict(row, geometry=mapping(box(1, 1, 2, 2)))])


def test_reject_unlicensed_and_occluded():
    index = STRtree([poly])
    props = {
        "pers:interior_orientation": {"field_of_view": 360},
        "quality:horizontal_accuracy": 1,
        "view:azimuth": 0,
        "geovisio:producer": "agency",
    }
    items = [
        dict(
            id=str(i),
            geometry={"coordinates": proj.to_geo(x, -10)[::-1]},
            properties=props,
        )
        for i, x in enumerate([-4, 0, 4])
    ]
    assert not cameras({"features": items}, proj, index)
    props["license"] = "etalab-2.0"
    cams = cameras({"features": items}, proj, index)
    rows = list(candidates(targets, index, cams, {}))
    assert len(rows) == 1 and len(rows[0][2]) == 3
    assert not list(candidates(targets, STRtree([poly, box(-5, -6, 5, -5)]), cams, {}))
    assert not list(
        candidates({"way/1": SimpleNamespace(geom=poly, tags={})}, index, cams, {})
    )
    rgb = np.zeros((128, 256, 3), np.uint8)
    rgb[:, 110:146] = 255
    crop = rectify(rgb, rows[0][1], cams["1"])
    assert crop[:, 96].mean() == 255 and crop[:, 0].mean() == 0


def test_missing_height_stays_absent(tmp_path):
    row = dict(
        type="way",
        id=1,
        tags={"building": "apartments", "building:levels": "5"},
        geometry=[
            dict(zip(["lat", "lon"], proj.to_geo(*p))) for p in poly.exterior.coords
        ],
    )
    rules, audit = compile_rules(
        {"elements": [row]}, proj, {"features": []}, {"features": []}, tmp_path
    )
    assert not rules["tags"]
    assert audit["way/1"]["height_m"] is None


def test_repetition_needs_two_views():
    pytest.importorskip("scipy")
    rgb = np.full((240, 192, 3), 197, np.uint8)
    assert not assess([rgb, rgb])
    for y in [36, 84, 132, 180]:
        for x in [26, 74, 122]:
            rgb[y : y + 22, x : x + 18] = 40
    score, _, _, features, _ = assess([rgb, np.roll(rgb, 3, axis=1)])
    assert score > 0.95 and features["pitch"] == 3 and len(features["openings"]) == 12


def test_wall_must_still_match():
    buf = io.BytesIO()
    Image.new("RGB", (192, 196)).save(buf, format="PNG")
    spec = dict(
        center=proj.to_geo(0, 0),
        width=12,
        height=15,
        wall_normal=[0, -1],
        credits=[{}],
        wall_png=base64.b64encode(buf.getvalue()),
    )
    assert len(list(panels(poly, proj, 0, 15, None, [spec]))) == 1
    assert not list(panels(poly, proj, 0, 15, lambda a, b: True, [spec]))
    assert not list(
        panels(poly, proj, 0, 15, None, [dict(spec, center=proj.to_geo(5, 0))])
    )


def test_control_cannot_affect_fit(tmp_path, monkeypatch):
    import uuid
    import mapgen.residential_survey as survey

    pytest.importorskip("scipy")
    row = dict(
        type="way",
        id=1,
        tags=target.tags,
        geometry=[
            dict(zip(["lat", "lon"], proj.to_geo(*p))) for p in poly.exterior.coords
        ],
    )
    props = {
        "pers:interior_orientation": {"field_of_view": 360},
        "quality:horizontal_accuracy": 1,
        "view:azimuth": 0,
        "geovisio:producer": "agency",
        "license": "etalab-2.0",
    }
    items = [
        dict(
            id=str(uuid.UUID(int=i + 1)),
            geometry={"coordinates": proj.to_geo(x, -10)[::-1]},
            properties=props,
        )
        for i, x in enumerate([-4, 0, 4])
    ]
    for item in items:
        Image.new("RGB", (256, 128)).save(tmp_path / (item["id"] + ".jpg"))
    rgb = np.full((240, 192, 3), 197, np.uint8)
    for y in [36, 84, 132, 180]:
        for x in [26, 74, 122]:
            rgb[y : y + 22, x : x + 18] = 40

    def fit(control):
        views = iter([rgb, rgb, control])
        monkeypatch.setattr(survey, "rectify", lambda *args: next(views))
        return compile_rules(
            {"elements": [row]}, proj, {"features": []}, {"features": items}, tmp_path
        )

    a, positive = fit(rgb)
    b, blank = fit(np.zeros_like(rgb))
    assert a == b and len(a["buildings"]["volumes"]) == 1
    assert "height" not in a["tags"]["way/1"]
    assert positive["way/1"]["views"][0]["control"] > 0.95
    assert blank["way/1"]["views"][0]["control"] == 0
