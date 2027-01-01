"""Geometría, navegación y coste de los cascos civiles."""

from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import LineString, box

from mapgen import boats, colliders, vessels
from mapgen.gltf import Material, write_glb
from tests.test_vehiculos import _winding_ok


@pytest.mark.parametrize("kind", vessels.SPECS)
def test_models(kind):
    length, beam, draft = vessels.SPECS[kind]
    counts = []
    for enhanced in [False, True]:
        parts = [m for m in boats.boat(kind, 0, enhanced).values() if not m.empty]
        xyz = np.vstack([m.arrays()[0] for m in parts])
        assert all(_winding_ok(m) for m in parts)
        assert np.isfinite(xyz).all()
        assert np.max(abs(xyz[:, 0])) <= length / 2 + 0.1
        assert np.max(abs(xyz[:, 1])) <= beam / 2 + 0.1
        assert xyz[:, 2].min() == pytest.approx(-draft)
        counts.append(sum(m.triangle_count for m in parts))
    assert counts[0] < 850 and counts[0] < counts[1] < 17500


@pytest.mark.parametrize("kind", vessels.SPECS)
def test_berth(kind):
    l, b, d = vessels.SPECS[kind]
    water = box(0, 0, 3 * l, 3 * b + 25)
    line = LineString([(0, 0), (3 * l, 0)])
    tags = {"mooring": "yes", "seamark:berth:category": kind}

    def plan(tags):
        return boats.plan([("line", line, tags)], water, [], water)

    results = plan(tags)
    assert results
    for row in results:
        assert row[-1] == kind
        assert water.buffer(-0.5).covers(boats.footprint(*row))
        assert abs(np.sin(row[2])) < 1e-6
    assert not plan({**tags, "depth": str(d)})
    assert not plan({**tags, "maxlength": str(0.98 * l)})
    assert not plan({**tags, "maxwidth": str(0.98 * b)})


def test_context():
    line = LineString([(1, 0), (40, 0)])
    zone = SimpleNamespace(geom=box(0, -1, 45, 8), tags={"seamark:harbour:category": "fishing;marina"})
    result = vessels.contextual_moorings([("line", line, {})], [zone], [])
    assert vessels.berth(result[0][2]) == "fishing"
    assert vessels.contextual_moorings([], [zone], []) == []
    assert vessels.berth({"seamark:harbour:category": "ferry;fishing"}) is None


def test_pivot_and_collisions(tmp_path):
    area = box(-500, -500, 500, 500)
    surface = [("WaterRiver", {"geom": area})]
    terrain = SimpleNamespace(sample=lambda x, y: 0.02 * x - 0.01 * y + 2.0)
    mesh = [(m, 0) for m in boats.boat("container", 0, True).values()]
    far = [(m, 0) for m in boats.boat("container", 0).values()]
    nodes = list(
        vessels.float_nodes(
            "Ships_container_0", mesh, far, (1, 2, 0), vessels.SPECS["container"], surface, terrain, 10.0
        )
    )
    assert nodes[0].placement == nodes[1].placement == (1, 2, 2.12, 0)
    assert nodes[0].extras["mapgen_vessel"]["slope"] == pytest.approx([0.02, -0.01])
    assert nodes[0].extras["mapgen_range"] == nodes[1].extras["mapgen_range_begin"]
    assert len(colliders.boxes(nodes)) == 1
    write_glb(str(tmp_path / "cargo.glb"), nodes, [Material("steel")])


def test_detected_cargo_moves_with_hull(tmp_path, monkeypatch):
    """La detección es simulada. El generador y la escritura del GLB son los reales."""
    from mapgen import harbour, scene
    from mapgen.osm import Feature
    from tests.test_mapgen import LAT, LON, FakeFetcher, read_glb

    lake = box(-109, -109, 109, 109)
    detected = harbour.Ship((13.0, 11.0), (0.0, 1.0), 150.0, 22.0, (0.4, 0.5, 0.6), [], "container")
    duplicate = harbour.Ship((14.0, 11.0), (0.0, 1.0), 150.0, 22.0, (0.4, 0.5, 0.6), [], "container")
    dry = harbour.Ship((102.0, 11.0), (0.0, 1.0), 150.0, 22.0, (0.4, 0.5, 0.6), [], "bulk")
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    monkeypatch.setattr(scene, "parse_osm", lambda *_: [Feature("water", lake, {"natural": "water"}, 1)])
    monkeypatch.setattr(scene, "fetch_moorings", lambda *_: [])
    monkeypatch.setattr(harbour, "find_ships", lambda *_: [detected, duplicate, dry])
    out = tmp_path / "detected.glb"
    summary = scene.generate(
        scene.Options(
            lat=LAT,
            lon=LON,
            radius=110,
            output=str(out),
            visual="high",
            texture_size=128,
            instancing=True,
            resolution=2.0,
            download_textures=False,
        )
    )
    assert summary["stats"]["ships"] == 1
    doc = read_glb(out)
    nodes = [n for n in doc["nodes"] if n["name"].startswith("Ships_")]
    assert len(nodes) == 2
    near, far = nodes
    assert near["translation"] == far["translation"]
    assert near["translation"][::2] == [13.0, -11.0]
    assert near["rotation"][1] == pytest.approx(np.sqrt(0.5))
    assert len(doc["meshes"][near["mesh"]]["primitives"]) == 2


def test_generic_fishing_limits_and_shore():
    line = LineString([(0, 0), (135, 0)])
    water = box(0, 0, 135, 26).difference(box(52, 0, 58, 20))
    tags = {"mooring": "fishing", "maxlength": "8.3", "maxdraft": "0.55"}
    rows = boats.plan([("line", line, tags)], water, [], water)
    assert {row[-1] for row in rows} == {"skiff"}
    for row in rows:
        assert water.buffer(-0.5).covers(boats.footprint(*row))
    assert not boats.plan([("line", line, dict(tags, depth=".44"))], water, [], water)
    assert {boats._berth_shape({"harbour": "fishing"}, 30, 50, key, 2) for key in range(60)} == {
        "skiff",
        "seiner",
        "fishing",
    }


def test_service_and_navigation_tags():
    for service, expected in [
        ("research_vessel", "research"),
        ("pilot_boat", "pilot"),
        ("water_taxi", "passenger"),
        ("purse_seiner", "seiner"),
    ]:
        assert vessels.berth({"mooring": service}) == expected
    assert vessels.berth({"leisure": "fishing", "man_made": "pier"}) is None
    assert vessels.berth({"mooring": "no"}) is None


def test_working_gear_cost():
    for kind, close, distant in (("fishing", 9642, 304), ("seiner", 9580, 202), ("tug", 8994, 288)):
        for enhanced, budget in ((False, distant), (True, close * 1.03)):
            meshes = boats.boat(kind, 0, enhanced)
            assert sum(mesh.triangle_count for mesh in meshes.values()) <= budget
