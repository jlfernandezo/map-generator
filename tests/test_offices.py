import json

import numpy as np
import pytest
from shapely.geometry import Polygon, box

from examples.offices.compare import HERE, export
from mapgen import layers, offices, tiles
from mapgen.gltf import MeshBuilder, Node


@pytest.mark.parametrize("way,hits,piers,rails", [(1179710949, 4, 0, 24), (64388609, 4, 56, 0), (137880206, 2, 31, 0)])
def test_office_cli(tmp_path, way, hits, piers, rails):
    source = json.loads((HERE / f"{way}.json").read_text())
    out = tmp_path / "office.glb"
    assert export(source, out, HERE / "rules.json") == 0
    stats = json.loads(out.with_suffix(".json").read_text())["stats"]
    details = stats["building_details"]
    assert stats["buildings"] == 1
    assert details["office_levels"] == int(source["tags"]["building:levels"])
    assert (details["office_hits"], details["office_piers"], details["office_rails"]) == (hits, piers, rails)
    assert b"BuildingTrim" in out.read_bytes()


def test_evidence():
    tags = {"building": "office", "building:levels": "17", "building:material": "concrete"}
    assert offices.plan(tags, 65).levels == 17
    assert offices.finish(tags, {}) == 2
    assert offices.finish(tags, {"glass": True}) is None
    assert offices.finish({**tags, "mapgen:facade": "ribbon"}, None) is None
    assert offices.plan({**tags, "mapgen:floor_height": "4"}, 65).levels == 0
    for kind in ("apartments", "hospital", "mall", "tower", "church"):
        assert offices.plan({**tags, "building": kind}, 65) is None
    assert offices.plan({"building:part": "office"}, 65)
    assert offices.plan({"building": "commercial", "building:use": "office"}, 65)
    assert offices.plan({"building": "commercial"}, 65) is None


def test_invalid_and_conflicting_views():
    o = offices.plan({"building": "office", "building:levels": "999", "mapgen:office_screen": "NaN",
                      "mapgen:office_views": "1:40:12,0:41:15,inf:40:7,x,0:40:999999"}, 70)
    assert o.levels == o.screen == 0
    assert offices.match(o.observations, 359, 40) is None
    assert offices.match(o.observations[:1], 359, 40) == 12
    assert offices.match(o.observations, 0, 7) is None


@pytest.mark.parametrize("kind", ["concrete", "triangle", "metal"])
def test_runs_and_lod(kind):
    poly = Polygon([(0, 0), (30, 0), (30, 20), (13, 20), (0, 20)], [box(8, 7, 22, 13).exterior.coords])
    plan = offices.plan({"building": "office", "mapgen:office_views": "0:30:8,180:30:10,0:14:4",
                         "mapgen:office_pier": kind}, 40)
    walls, trim, blind = MeshBuilder(), MeshBuilder(), MeshBuilder()
    count = layers.add_walls(walls, poly, 4, 40, 4, [1]*3, 5, "office", 3, 4,
                             lambda a, b: a[1] == b[1] == 0, blind, exterior_run=plan.bind(trim, 4, 40))
    assert (count, plan.hits, plan.piers) == (1, 1, 7)
    pos, normals, _, _, idx = trim.arrays()
    assert pos[:, 1].min() >= 19.98
    a, b, c = pos[idx].reshape(-1, 3, 3).transpose(1, 0, 2)
    assert np.all((np.cross(b - a, c - a) * normals[idx[::3]]).sum(axis=1) > 0)
    xyz, _, uv, _, _ = walls.arrays()
    north = uv[xyz[:, 1] == 20]
    assert np.ptp(north[:, 0]) * layers.FACADE_BAYS == pytest.approx(8)
    assert np.ptp(north[:, 1]) * layers.FACADE_FLOORS == pytest.approx(9)
    far = tiles.far_version([Node("Buildings_0-col", [(walls, 0)]), Node("Details_0", [(trim, 1)])])
    assert len(far) == 1 and far[0].primitives == [(walls, 0)]


def test_budget():
    o = offices.plan({"building": "office", "mapgen:facade": "grid", "mapgen:office_screen": "5"}, 60)
    mesh = MeshBuilder()
    draw = o.bind(mesh, 4, 60)
    for _ in range(100):
        assert draw(np.array([[0, 0], [60, 0]]), 60, 21) == 21
    assert o.piers == offices.MAX_PIERS and o.rails == offices.MAX_RAILS
    assert len(mesh.arrays()[-1]) // 3 == 12 * (offices.MAX_PIERS + offices.MAX_RAILS)
