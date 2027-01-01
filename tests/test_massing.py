import json

import numpy as np
import pytest
import shapely
from shapely.geometry import box, LineString

from examples.massing.export import CASES, HERE, export
from mapgen import geo, massing, osm, rules
from mapgen.gltf import MeshBuilder
from mapgen.massing import Solid, envelope

AREA = box(-70, -70, 70, 70)


def load(key):
    return osm.parse_osm(json.loads((HERE / (key + ".json")).read_text()), geo.Projection(*CASES[key]))


def test_terraces_and_two_towers_do_not_duplicate_interior_faces():
    base = box(0, 0, 50, 30)
    left, right = box(0, 2, 12, 24), box(30, 12, 50, 27)
    solids = [Solid(base, 0, 9), Solid(left, 0, 22), Solid(right, 9, 33)]
    bands = envelope(base, solids, maximum=33)
    assert [(b.bottom, b.top) for b in bands] == [(0, 9), (9, 22), (22, 33)]
    assert len(bands[1].footprint.geoms) == 2
    plan = massing.Plan(bands, "test", 3, 3)
    assert plan.report(1)["volume_m3"] == 9 * base.area + 13 * left.area + 24 * right.area
    walls, roofs = MeshBuilder(), MeshBuilder()
    massing.build(plan, osm.Feature("building", base), 0, 0, walls, roofs, "office",
                  (.6, .6, .6), lambda v: v[:, :2] / 4, (.3, .3, .3))
    v, n, uv, _, indices = roofs.arrays()
    a, b, c = v[indices.reshape(-1, 3)].transpose(1, 0, 2)
    assert np.cross(b - a, c - a)[:, 2].sum() / 2 == pytest.approx(base.area)
    assert np.allclose(uv, v[:, :2] / 4)
    assert (n[:, 2] > 0).all()
    assert envelope(base, solids, maximum=32) == []
    assert envelope(base, solids[1:]) == []
    assert envelope(base, [*solids, Solid(box(-1, 0, 2, 3), 0, 10)]) == []


def test_clearance_and_rail_delegation():
    whole = box(0, 0, 20, 10)
    parts = [Solid(box(0, 0, 10, 10), 0, 12), Solid(box(10, 0, 20, 10), 6, 19)]
    plan = massing.Plan(envelope(whole, parts), "test", 3, 2)
    assert plan.bands[0].footprint.area == 100
    m = MeshBuilder()
    massing.build(plan, osm.Feature("building", whole), 0, 0, MeshBuilder(), m, "office",
                  (.6, .6, .6), lambda v: v[:, :2], (.3, .3, .3))
    v, n, *_ = m.arrays()
    assert np.all(v[n[:, 2] < 0, 2] == 6) and np.any(n[:, 2] < 0)
    features = load("berlin") + [osm.Feature("rail", LineString([(-60, 0), (60, 0)]))]
    assert not massing.collect(features, AREA)[1]


@pytest.mark.parametrize("key,height,cuts", [("berlin", 115, 9), ("plaza", 149, 4), ("alden", 19.2, 4)])
def test_mapped_envelopes(key, height, cuts):
    features = load(key)
    kept, plans = massing.collect(features, AREA)
    assert len(kept) == 1
    plan = plans[id(kept[0].geom)]
    assert len(plan.bands) == cuts
    assert plan.bands[-1].top == pytest.approx(height)
    assert plan.source == ("osm_heights" if key == "plaza" else "osm_levels_estimated")
    assert kept[0].geom.equals(shapely.union_all([b.footprint for b in plan.bands]))
    assert not massing.collect(features, box(-5, -5, 5, 5))[1]
    assert all(a.top == b.bottom for a, b in zip(plan.bands, plan.bands[1:]))


def test_ignore_single_prism_incomplete_and_conflicts():
    assert not massing.collect(load("swiss"), AREA)[1]
    assert rules.load_rules(None)["buildings"]["iconic"]["setback_share"] == 0
    fs = load("plaza")
    assert not massing.collect(fs[:-1], AREA)[1]
    part = next(f for f in fs if f.kind == "building_part")
    for k, v in (("height", "nan"), ("min_height", "-2"), ("roof:shape", "gabled"), ("mapgen:volume", "custom")):
        old = part.tags
        part.tags = dict(old, **{k: v})
        assert not massing.collect(fs, AREA)[1]
        part.tags = old


def test_generate_with_details_off(tmp_path):
    info = export("plaza", tmp_path, ["--no-facade-details", "--no-roof-details"])
    assert info["stats"]["buildings"] == 1
    assert info["stats"]["massing"][0]["height_m"] == 149
    assert (tmp_path / "plaza.glb").read_bytes()[:4] == b"glTF"


def test_landmark_pipeline_keeps_envelope(tmp_path):
    info = export("berlin", tmp_path, landmarks=True)
    assert info["stats"]["massing"][0]["parts"] == 30
    assert info["stats"]["massing"][0]["height_m"] == 115
