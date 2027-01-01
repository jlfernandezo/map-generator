import numpy as np
import pytest
from shapely import box, Point

from mapgen import massing, massing_roofs as roofs
from mapgen.geo import Projection
from mapgen.gltf import MeshBuilder
from mapgen.osm import Feature

PROJ = Projection(5, 13)
A, B = box(0, 0, 10, 10), box(10, 0, 20, 10)
SOLIDS = [massing.Solid(A, 0, 15), massing.Solid(B, 0, 30)]


def survey(left=13, right=26, datum="roof_above_ground_m", extent=10):
    samples = [
        [*PROJ.to_geo(x + dx, y), height]
        for dx, height in [(0, left), (10, right)]
        for x in range(1, extent)
        for y in range(1, 10)
    ]
    return roofs.observations([dict(source="scan", datum=datum, samples=samples)], PROJ)


@pytest.mark.parametrize(
    "rows",
    [
        survey(datum="NAVD88"),
        survey(right=35),
        survey(left=2),
        survey(extent=3),
        survey() + survey(right=24),
        survey(right=np.nan),
    ],
)
def test_uncertain_surveys_retain_osm(rows):
    assert roofs.reconcile(SOLIDS, rows) == (SOLIDS, None)


def test_support_not_displaced():
    parts = SOLIDS + [massing.Solid(box(1, 1, 2, 2), 15, 19)]
    assert roofs.reconcile(parts, survey()) == (parts, None)


def test_roof_is_not_a_tip_and_textures_share_axes():
    parent = Feature("building", A.union(B), {"height": "30"})
    parts = [
        Feature("building_part", g, {"height": str(h), "building:levels": str(h // 3), "roof:material": m})
        for g, h, m in [(A, 15, "glass"), (B, 30, "grass")]
    ]
    plan = massing.from_parts(parent, parts, survey(), [(Point(15, 5), 10)])
    report = plan.report(1)
    assert report["height_m"] == 26 and report["osm_height_m"] == 30
    assert report["tip_m"] is None and report["estimated_guardrail"]
    assert plan.pitch == 2.6
    assert report["volume_m3"] == 3900
    mesh = MeshBuilder()
    assert roofs.guardrail(mesh, plan.lookout.footprint, plan.lookout.top) > 0
    assert np.max(mesh.arrays()[0][:, 2]) < 30
    assert massing.from_parts(parent, parts, survey(), [(Point(15, 5), 1)]).lookout is None
    surfaces = {}

    def uv(v):
        return v[:, :2] / 4

    def finish(tags):
        mesh = surfaces.setdefault(tags["roof:material"], MeshBuilder())
        return mesh, uv, (0.4, 0.4, 0.4)

    flat = MeshBuilder()
    massing.build(
        plan, parent, 0, 0, MeshBuilder(), flat, "office", (0.6, 0.6, 0.6), uv, (0.4, 0.4, 0.4), finish
    )
    assert set(surfaces) == {"grass", "glass"}
    for surface in surfaces.values():
        v, _, tex, _, indices = surface.arrays()
        assert np.allclose(tex, uv(v))
        a, b, c = v[indices.reshape(-1, 3)].transpose(1, 0, 2)
        assert np.cross(b - a, c - a)[:, 2].sum() / 2 == pytest.approx(100)


def test_only_unanimous_part_colour_is_shared():
    parent = Feature("building", A.union(B), {"height": "30"})
    parts = [Feature("building_part", g, {"height": str(h), "building:colour": "tan"})
             for g, h in [(A, 15), (B, 30)]]
    assert massing.from_parts(parent, parts).wall_colour == "tan"
    parts[-1].tags["building:colour"] = "blue"
    assert massing.from_parts(parent, parts).wall_colour is None
