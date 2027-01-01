"""Door evidence, isolated big-box scope, geometry and detail budgets."""

import json
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import Polygon, box

from mapgen import iconic, layers, supermarkets
from mapgen.geo import Projection
from mapgen.osm import Feature

STORE = {"shop": "supermarket", "building": "retail"}


@pytest.mark.parametrize("case,count", [("chile", 1), ("berlin", 1), ("london", 2)])
def test_osm_doors(case, count):
    data = json.loads((Path(__file__).parents[1] / "examples" / "supermarkets" / (case + ".json")).read_text())
    way, *nodes = data["elements"]
    origin = way["geometry"][0]
    proj = Projection(origin["lat"], origin["lon"])
    poly = Polygon([proj.to_local(**p) for p in way["geometry"]]).simplify(0.15)
    ctx = supermarkets.Context(data, proj, [])
    height, _ = layers.building_heights(way["tags"], way["id"], poly.area)
    assert iconic.kind(way["tags"], None, height, poly.area, "") == "supermarket"
    pieces, info = supermarkets.decorate(poly, 0, height, way["tags"], road=(10, 90), doors=ctx.by_way[way["id"]])
    assert pieces.counts == {"entrances": count}
    assert len(info["accesses"]) == count
    for node in nodes:
        if node["tags"]["entrance"] == "main":
            point = proj.to_local(node["lat"], node["lon"])
            assert any(a["mapped"] and np.linalg.norm(point - np.array(a["xy"])) < 0.2 for a in info["accesses"])


def test_mixed_use_and_height_priority():
    for extra in (
        {"building": "mall"},
        {"building": "apartments"},
        {"building:part": "yes"},
        {"building": "yes", "building:levels": "5"},
        {"building": "retail", "building:levels": "5"},
        {"shop": "mall"},
        {"shop": "convenience"},
    ):
        assert not supermarkets.applies(STORE | extra, 3000)
    assert layers.building_heights(STORE | {"height": "7.3 m", "building:levels": "2"}, 1, 9000)[0] == 7.3
    for shop in ("doityourself", "department_store", "furniture", "wholesale", "hypermarket"):
        assert iconic.kind(STORE | {"shop": shop}, "mall", 19, 3300, "jp") == "supermarket"


def test_bays_face_outwards_and_keep_loading_separate():
    poly = box(0, 0, 80, 60)
    doors = [("loading", (10, 60)), ("main", (24, 0)), ("service", (50, 60))]
    for outline in (poly, poly.reverse()):
        pieces, result = supermarkets.decorate(outline, 0, 12, STORE, (5, 90), doors, night=True)
        assert [a["facing"] for a in result["accesses"]] == [180, 0, 0]
        assert pieces.counts == {"entrances": 1, "loading_doors": 1, "service_doors": 1}
        assert sum(m.triangle_count for m in (pieces.solid, pieces.trim, pieces.glass)) < 180
        for mesh in (pieces.solid, pieces.trim, pieces.glass):
            vertices = mesh.arrays()[0]
            assert np.isfinite(vertices).all() and vertices[:, 2].max() <= 12


def test_parking_street_and_low_detail():
    poly = box(0, 0, 80, 60)
    lot = Feature("paved", box(0, 63, 80, 80), {"amenity": "parking"})
    ctx = supermarkets.Context({"elements": []}, Projection(0, 0), [lot])
    full, info = supermarkets.decorate(poly, 0, 8, STORE, (5, -10), parking=ctx.parking(poly))
    assert info["accesses"][0]["source"] == "parking"
    assert info["accesses"][0]["facing"] == 0
    low, info = supermarkets.decorate(poly, 0, 8, STORE, (40, -10), detailed=False)
    assert low.trim.triangle_count == 2 and low.solid.triangle_count < full.solid.triangle_count
    assert info["accesses"][0]["source"] == "street"
    assert info["accesses"][0]["facing"] == 180
    blocked, _ = supermarkets.decorate(poly, 0, 8, STORE, free=lambda x, y: False)
    assert not blocked.counts
