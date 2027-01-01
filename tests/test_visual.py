"""Regresión de geometría y materiales sin consultas de red."""

from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import Polygon, box

from mapgen import boats, dockside, harbour, scene, vehicles, waterscape
from mapgen.gltf import MeshBuilder

from .test_mapgen import LAT, LON, read_glb
from .test_realismo import WaterFetcher
from .test_vehiculos import _all, _winding_ok


@pytest.mark.parametrize("kind", vehicles.CAR_SPECS)
@pytest.mark.parametrize("detail", ("high", "ultra"))
def test_coachwork(kind, detail):
    parts = vehicles.build(kind, 1, detail=detail)
    pos = _all(parts)
    length, width = vehicles.SIZES[kind]
    assert np.isfinite(pos).all()
    assert np.ptp(pos[:, 0]) == pytest.approx(length, abs=0.08)
    assert np.ptp(pos[:, 1]) <= width + 0.1
    assert pos[:, 2].min() == pytest.approx(0, abs=0.001)
    assert pos[:, 2].max() == pytest.approx(vehicles.HEIGHTS[kind], abs=0.06)
    assert all(_winding_ok(m) for m in parts.values())
    assert 1000 < sum(m.triangle_count for m in parts.values()) < 3500
    assert ("tinted" in parts) == (detail == "ultra")
    assert {"headlights", "taillights", "rubber", "alloy"} <= set(parts)


def test_water_partitions():
    sea = box(0, 0, 600, 500)
    docks = [box(0, -20, 150, 0)]
    features = [SimpleNamespace(tags={"natural": "beach"}, geom=box(550, -20, 600, 0))]
    parts = dict(waterscape.surfaces([{"kind": "sea", "geom": sea, "level": 3}], features, docks, True))
    assert set(parts) == {"WaterSea", "WaterCoast", "WaterPort"}
    assert sum(body["geom"].area for body in parts.values()) == pytest.approx(sea.area)
    assert all(body["level"] == 3 for body in parts.values())


def test_export_water(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", WaterFetcher)
    out = tmp_path / "water.glb"
    scene.generate(
        scene.Options(lat=LAT, lon=LON, radius=200, output=str(out), resolution=2, visual="high", traffic=True, night_lights=True)
    )
    glb = read_glb(out)
    mats = {m["name"]: m for m in glb["materials"]}
    assert "normalTexture" in mats["WaterLake"]
    assert any(n["name"] == "Water" for n in glb["nodes"])
    water = next(m for m in glb["meshes"] if m["name"] == "Water")
    for prim in water["primitives"]:
        attrs = prim["attributes"]
        assert glb["accessors"][attrs["TEXCOORD_1"]]["count"] == glb["accessors"][attrs["POSITION"]]["count"]


@pytest.mark.parametrize("kind", ["bulk", "cargo", "container", "small"])
def test_ship(kind):
    mean = np.array([210] * 3)
    ship = harbour.Ship((0, 0), (1, 0), 145, 24, (0.4, 0.32, 0.26), [], kind)
    mesh, boxes = MeshBuilder(), MeshBuilder()
    harbour.ship_mesh(mesh, boxes, ship, 0, 3, mean, mean, detail="ultra")
    pos = mesh.arrays()[0]
    assert np.isfinite(pos).all()
    assert abs(pos[pos[:, 2] == 0, 1]).max() < 12
    assert _winding_ok(mesh)
    assert boxes.empty == (kind != "container")


def test_gear_and_cranes():
    mean = np.array([210] * 3)
    water = box(-100, 0, 100, 100)
    terminals = [box(-100, -100, 100, 0)]
    cranes = [((0, 0), (0, 1))]
    img = np.zeros((100, 200, 3), np.uint8)

    def refine():
        return dockside.refine_cranes(cranes, img, water.bounds, water, terminals)

    assert refine() == cranes
    img[54:90, [107, 113], :] = 190
    assert refine()[0][0] == (10, 0)
    mesh = MeshBuilder()
    harbour.crane_mesh(mesh, (0, 0), (0, 1), 2, (0.8, 0.3, 0.2), mean, detail="ultra")
    dockside.berth(mesh, np.array([0.0, 0.0]), np.array([0.0, 1.0]), 2, water, mean)
    stacks = [((i * 15, -60), (1, 0), (0.6, 0.3, 0.1), 2) for i in range(-5, 6)]
    flat = lambda p: np.zeros(len(p))
    assert dockside.yard_gear(mesh, stacks, terminals, terminals[0], flat, mean) == {}
    assert dockside.yard_gear(mesh, stacks, terminals, Polygon(), flat, mean) == {"tractor": 1}
    assert _winding_ok(mesh)
    boxes = MeshBuilder()
    harbour.container_mesh(boxes, stacks, flat, mean, detail="ultra")
    assert _winding_ok(boxes)
    assert min(boxes.arrays()[0][:, 2]) == 0


@pytest.mark.parametrize("kind", boats.SHAPES)
def test_boats(kind):
    assert boats.boat(kind, 0, True)["props"].triangle_count > boats.boat(kind, 0)["props"].triangle_count


def test_shared_geometry_keeps_independent_transforms(tmp_path):
    from mapgen.gltf import Material, Node, write_glb

    mesh = vehicles.build("hatch", 0, detail="high")["paint"]
    rows = np.array([[0, 0, 0, 0, 1, 1], [1500, 0, 0, 1, 1, 1]])
    path = tmp_path / "fleet.glb"
    write_glb(str(path), [Node("Traffic_hatch", [(mesh, 0)], rows)], [Material("paint")])
    doc = read_glb(path)
    assert len(doc["meshes"]) == 2
    assert doc["meshes"][0]["primitives"] == doc["meshes"][1]["primitives"]
    attrs = [n["extensions"]["EXT_mesh_gpu_instancing"]["attributes"] for n in doc["nodes"] if "mesh" in n]
    assert len({a["TRANSLATION"] for a in attrs}) == 2


def test_berth_supports_and_rtg():
    mean = np.array([210] * 3)
    area = box(-60, -60, 60, 60)
    water = box(-60, 0, 60, 60)
    assert dockside.inside_map([((0, 0), (0, 1)), ((59, 0), (0, 1))], area, water) == [((0, 0), (0, 1))]
    stacks = [((0, i * 2.79), (1, 0), (0.3, 0.6, 0.4), 3) for i in range(-3, 3)]
    mesh = MeshBuilder()
    assert dockside.yard_gantry(mesh, stacks, [area], Polygon(), lambda p: np.zeros(len(p)), mean) == 1
    assert _winding_ok(mesh)


@pytest.mark.parametrize(
    "length,beam,rgb,kind",
    [
        (13, 4, (0.9, 0.9, 0.9), "yacht"),
        (19, 7, (0.2, 0.3, 0.15), "tug"),
        (24, 5, (0.2, 0.3, 0.15), "fishing"),
        (190, 32, (0.98, 0.93, 0.92), "cruise"),
        (140, 27, (0.7, 0.23, 0.15), "tanker"),
    ],
)
def test_vessel_variants(length, beam, rgb, kind):
    assert dockside.vessel_kind("small" if length < 30 else "bulk", length, beam, np.tile(rgb, (150, 1))) == kind
    ship = harbour.Ship((0, 0), (1, 0), length, beam, rgb, [], kind)
    mesh = MeshBuilder()
    harbour.ship_mesh(mesh, MeshBuilder(), ship, 0, 3, np.array([210] * 3), None, detail="ultra")
    assert _winding_ok(mesh)


@pytest.mark.parametrize("country,side", [("GB", "left"), ("JP", "left"), ("AU", "left"), ("CL", "right"), ("US", "right")])
def test_driver_follows_traffic(country, side):
    from mapgen.rules import load_rules

    fleet = vehicles.Fleet(load_rules(overrides={"country": country, "driving_side": side}))
    for kind in ("taxi", "sedan"):
        tone = fleet.taxi if kind == "taxi" else 0
        pos = vehicles.build(kind, tone, detail="ultra", curb_side=fleet.curb_side)["rubber"].arrays()[0]
        cowl = vehicles.CAR_SPECS[kind][7]
        wheel = pos[np.abs(pos[:, 0] - (cowl - .39)) < .02]
        assert len(wheel) and np.all(wheel[:, 1] * fleet.curb_side < 0)


@pytest.mark.parametrize("prefix", ["Traffic_car", "ParkedCars"])
@pytest.mark.parametrize("detail", ["high", "ultra"])
def test_paired_ranges_share_standard_model(tmp_path, prefix, detail):
    from mapgen.gltf import Material, Node, write_glb

    near = vehicles.build("sedan", 0, detail=detail)["paint"]
    far = vehicles.build("sedan", 0, detail="full")["paint"]
    rows = np.array([[x, 0, 0, 0, 1, 1] for x in (0, 20, 40, 65, 95, 140)])
    levels = list(scene.vehicle_levels(Node(prefix + "_sedan_1", [(near, 0)], rows), [(far, 0)], True))
    path = tmp_path / "lod.glb"
    write_glb(str(path), levels, [Material("paint")])
    doc = read_glb(path)
    nodes = doc["nodes"]
    assert len(nodes) >= 4
    for a, b in zip(nodes[::2], nodes[1::2]):
        assert a["extras"]["mapgen_range"] == b["extras"]["mapgen_range_begin"] == 38
        assert a["extras"]["mapgen_margin"] == b["extras"]["mapgen_margin"] > 0
        assert a["extensions"] == b["extensions"]
        assert doc["meshes"][b["mesh"]]["primitives"] == doc["meshes"][nodes[1]["mesh"]]["primitives"]
    assert all(np.ptp(n.instances[:, 0]) <= 36 for n in levels)


def test_street_plane_removes_building_but_keeps_hills():
    from mapgen.terrain import street_ground

    y, x = np.mgrid[:101, :101]
    streets = (x % 20 == 0) | (y % 20 == 0)
    built = (abs(x - 50) < 9) & (abs(y - 50) < 9)
    flat = x * 0.03
    raised = flat + 16 * built
    fixed = street_ground(raised, 2, built, streets)
    assert np.max(fixed - flat) <= 1.01
    assert np.all(fixed <= raised)
    hill = 0.3 * x + 0.15 * y
    assert np.array_equal(street_ground(hill, 2, built, streets), hill)
    assert np.array_equal(street_ground(raised, 2, built, np.zeros_like(streets)), raised)


def test_water_scale_and_common_edge():
    sea = [{"kind": "sea", "geom": box(-1000, 0, 1000, 900), "level": 0}]

    def port(size):
        yard = box(-size, -size, size, 0)
        return dict(waterscape.surfaces(sea, [], [yard], True))

    small, large = port(20), port(200)
    assert large["WaterPort"]["geom"].area == pytest.approx(small["WaterPort"]["geom"].area * 100)
    edge = large["WaterPort"]["geom"].intersection(large["WaterSea"]["geom"]).representative_point()
    colors = [waterscape.gradient(k, v, np.asarray(edge.coords)) for k, v in large.items()]
    assert np.allclose(*colors)
    dock = SimpleNamespace(tags={"harbour": "yes"}, geom=box(-60, 0, 60, 30))
    wall = SimpleNamespace(tags={"man_made": "breakwater"}, geom=box(-500, 40, 500, 42))
    parts = dict(waterscape.surfaces(sea, [dock], [box(-100, -100, 100, 0)], True))
    assert parts["WaterPort"]["geom"].equals(dock.geom)
    parts = dict(waterscape.surfaces(sea, [wall], [box(-100, -100, 100, 0)], True))
    assert parts["WaterPort"]["geom"].bounds[3] <= 40


def test_intermodal_terminal_is_not_a_perimeter_rail():
    from mapgen.geo import Projection
    from mapgen.osm import parse_osm

    element = {"type": "way", "tags": {"railway": "container_terminal", "man_made": "container_terminal"},
               "geometry": [{"lat": y, "lon": x} for x, y in [(0, 0), (0, .001), (.001, .001), (0, 0)]]}
    features = parse_osm({"elements": [element]}, Projection(0, 0))
    assert len(harbour.yards(features)) == 1
    area = box(-100, -60, 100, 30)
    assert not dockside.inside_map([((0, 0), (0, 1))], area, box(-100, 0, 100, 30))


def test_street_correction_preserves_adjoining_slope_and_open_edges():
    from mapgen.terrain import street_ground

    y, x = np.mgrid[:151, :221]
    streets = (x % 10 == 0) | (y % 10 == 0)
    built = ~streets
    hill = np.maximum(x - 105, 0) * 0.75
    mesa = (abs(x - 55) < 6) & (abs(y - 55) < 6)
    z = hill + 17.0 * mesa
    fixed = street_ground(z, 4, built, streets)
    assert fixed[55, 55] < 2
    np.testing.assert_array_equal(fixed[:, 105:], hill[:, 105:])
    # Sin calles al este no hay evidencia suficiente para tocar el borde.
    np.testing.assert_array_equal(street_ground(z, 4, built, streets & (x < 55)), z)


def test_wave_mask_stays_fixed_at_banks_and_survives_tiles():
    from mapgen.gltf import split_by_tiles

    geom = box(-20, -20, 20, 30).difference(box(-3, -3, 3, 3))
    xy = np.array([[-20, 0], [-3, 0], [0, 14], [20, 0], [3, 0]], dtype=float)
    pos = np.column_stack([xy, np.full(len(xy), 12.12)])
    source = MeshBuilder()
    source.add(pos, [0, 0, 1], [0, 1, 2, 2, 4, 3], xy / 18)
    for quality, code in [("high", 0.5), ("ultra", 1.0)]:
        mesh = MeshBuilder()
        waterscape.append_waves(mesh, source, geom, quality)
        xyz, _, uv, _, _ = mesh.arrays()
        np.testing.assert_allclose(xyz, pos)
        np.testing.assert_allclose(uv[:, :2], xy / 18)
        np.testing.assert_allclose(uv[:, 2], [0, 0, 1, 0, 0])
        pieces = split_by_tiles(mesh, 30)
        assert len(pieces) == 2
        for part in pieces.values():
            p, _, tex, _, _ = part.arrays()
            np.testing.assert_allclose(tex[p[:, 1] == 14, 2:], [[1, code]])


def test_wave_spacing_and_large_map_fallback():
    bodies = [{"geom": box(0, 0, 200, 200), "level": 0}]
    assert waterscape.wave_spacing(bodies, "medium") is None
    assert waterscape.wave_spacing(bodies, "ultra") < waterscape.wave_spacing(bodies, "high")
    assert waterscape.wave_spacing([{"geom": box(0, 0, 1000, 1000), "level": 0}], "high") is None


def test_water_far_lod_preserves_tile_edges_island_and_elevation():
    from mapgen import tiles
    from mapgen.gltf import Node
    import shapely

    pos = np.array([[x, y, 2.12] for y in range(13) for x in range(13)])
    idx = []
    for y in range(12):
        for x in range(12):
            if 4 <= x < 8 and 4 <= y < 8:
                continue
            i = y * 13 + x
            idx.extend([i, i + 1, i + 13, i + 1, i + 14, i + 13])
    mesh = MeshBuilder()
    mesh.add(pos, [0, 0, 1], idx, np.column_stack([pos[:, :2], np.ones((len(pos), 2))]))
    near = Node("Water", [(mesh, 0)])
    far = tiles.far_version([near])[0].primitives[0][0]
    xyz, _, tex, _, indices = far.arrays()
    assert tex.shape[1] == 2 and far.triangle_count < mesh.triangle_count / 2
    tris = xyz[indices].reshape(-1, 3, 3)
    assert np.all(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])[:, 2] > 0)
    assert shapely.coverage_union_all(shapely.polygons(tris[:, :, :2])).equals(
        box(0, 0, 12, 12).difference(box(4, 4, 8, 8)))
    assert set(xyz[xyz[:, 0] == 0, 1]) == set(range(13))
    np.testing.assert_allclose(xyz[:, 2], 2.12)


@pytest.mark.parametrize("prefix", ["Trees_", "Grass_", "Lamps_Street_", "SignPoles_", "RoofGear_tank_", "BusShelters_"])
def test_sectors_share_only_the_same_static_model(tmp_path, prefix):
    from mapgen.gltf import Material, Node, write_glb

    def triangle(height):
        mesh = MeshBuilder()
        mesh.add([[0, 0, 0], [1, 0, 0], [0, 0, height]], [0, -1, 0], [0, 1, 2])
        return mesh

    a, b = triangle(1), triangle(2)
    rows = np.array([[0, 0, 0, 0, 1, 1], [350, 0, 0, 1, 2, 3]])
    variants = [[(a, 0), (b, 1)], [(a, 1), (b, 1)], [(b, 1), (a, 0)], [(b, 0), (b, 1)]]
    nodes = [Node(f"{prefix}{i}", prims, rows, extras={"mapgen_range": 75 + i})
             for i, prims in enumerate(variants)]
    path = tmp_path / "sectors.glb"
    write_glb(str(path), nodes, [Material("leaves", alpha_cutoff=0.5), Material("soft", blend=True)])
    doc = read_glb(path)
    assert len(doc["meshes"]) == len(variants)
    assert [m["alphaMode"] for m in doc["materials"]] == ["MASK", "BLEND"]
    for i, node in enumerate(nodes):
        parent = next(n for n in doc["nodes"] if n["name"] == node.name)
        sectors = [doc["nodes"][j] for j in parent["children"]]
        assert [s["mesh"] for s in sectors] == [i, i]
        assert [s["name"] for s in sectors] == [node.name + "_00", node.name + "_01"]
        assert all(s["extras"]["mapgen_range"] == 75 + i for s in sectors)
        attrs = [s["extensions"]["EXT_mesh_gpu_instancing"]["attributes"] for s in sectors]
        for field in ("TRANSLATION", "ROTATION", "SCALE"):
            assert attrs[0][field] != attrs[1][field]


def test_grass_sharing_keeps_ranges_and_lod_policy(tmp_path):
    from mapgen.gltf import Material, Node, write_glb

    mesh = MeshBuilder()
    mesh.add([[0, 0, 0], [1, 0, 0], [0, 0, 1]], [0, -1, 0], [0, 1, 2])
    rows = np.array([[0, 0, 0, 0, 1, 1], [400, 0, 0, 0, 1, 1]])
    node = Node("Grass_test", [(mesh, 0)], rows)
    path = tmp_path / "grass.glb"
    write_glb(str(path), [node], [Material("grass")])
    doc = read_glb(path)
    sectors = [n for n in doc["nodes"] if "mesh" in n]
    assert len(sectors) == 2
    assert all(n["extras"] == {"mapgen_range": 80.0, "mapgen_shadow": False} for n in sectors)
    assert (tmp_path / "grass.glb.import").read_text().count('"generate/lods": 2') == 1

    baked = tmp_path / "baked.glb"
    write_glb(str(baked), [node], [Material("grass")], instancing=False)
    assert len(read_glb(baked)["meshes"]) == 2


def test_shared_primitive_does_not_link_unrelated_instance_families(tmp_path):
    from mapgen.gltf import Material, Node, write_glb

    mesh = MeshBuilder()
    mesh.add([[0, 0, 0], [1, 0, 0], [0, 0, 1]], [0, -1, 0], [0, 1, 2])
    rows = np.array([[0, 0, 0, 0, 1, 1], [400, 0, 0, 0, 1, 1]])
    static = ["Lamps_Street", "Benches", "Bollards"]
    independent = ["Pedestrians_walk", "Traffic_bus", "Boats_test", "ContactShadows_Objects_Traffic",
                   "LampsAnimated", "TrafficLights", "Other"]
    nodes = [Node(name, [(mesh, 0)], rows) for name in static + independent]
    path = tmp_path / "mixed.glb"
    write_glb(str(path), nodes, [Material("props")])
    doc = read_glb(path)
    seen = set()
    for name in static + independent:
        parent = next(n for n in doc["nodes"] if n["name"] == name)
        indices = {doc["nodes"][i]["mesh"] for i in parent["children"]}
        assert len(indices) == (1 if name in static else 2)
        assert seen.isdisjoint(indices)
        seen.update(indices)
