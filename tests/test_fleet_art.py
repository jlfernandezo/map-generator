"""Contratos de dimensiones, niveles y selección de la flota internacional."""

import numpy as np
import pytest

from mapgen import scene, streetlife
from mapgen import vehicles as v
from mapgen.gltf import Material, Node, write_glb
from mapgen.rules import load_rules

from .test_mapgen import LAT, LON, read_glb
from .test_realismo import UrbanFetcher
from .test_vehiculos import _all, _winding_ok


@pytest.mark.parametrize("kind", ["van", "truck", "semi", "moto"])
@pytest.mark.parametrize("detail", ["high", "ultra"])
def test_near(kind, detail):
    parts = v.build(kind, 3, detail=detail)
    p = _all(parts)
    assert np.isfinite(p).all() and all(_winding_ok(m) for m in parts.values())
    assert np.ptp(p[:, 0]) == pytest.approx(v.SIZES[kind][0], abs=0.08)
    assert np.ptp(p[:, 1]) <= v.SIZES[kind][1] + 0.1
    assert p[:, 2].min() == pytest.approx(0)
    assert p[:, 2].max() == pytest.approx(v.HEIGHTS[kind], abs=0.02)
    assert len(parts) <= 6 and sum(m.triangle_count for m in parts.values()) < 3400
    assert ("tinted" in parts) == (kind != "moto" and detail == "ultra")
    if kind != "moto":
        other = v.build(kind, 3, detail=detail, curb_side=1)
        assert np.array_equal(parts["rubber"].arrays()[0], other["rubber"].arrays()[0]) == (detail == "high")


def test_cycle():
    for n in (1, 2, 6):
        near = streetlife.bike_rack(n, 1, True)["props"]
        far = streetlife.bike_rack(n, 1)["props"]
        assert _winding_ok(near)
        assert far.triangle_count < near.triangle_count <= 1050 * n
        p = near.arrays()[0]
        assert np.abs(p[:, 0]).max() <= streetlife.rack_half_length(n)
        assert np.abs(p[:, 1]).max() <= streetlife.RACK_DEPTH


@pytest.mark.parametrize("country", ["ZZ", "GB", "US"])
def test_cargo_selection(country):
    opts = {"country": country, "vehicles": {"semi_share": {"motorway": {"industrial": 1}}}}
    fleet = v.Fleet(load_rules(overrides=opts))
    for i in range(30):
        assert fleet.pick((i,), "motorway", "industrial", 0, 1)[0] == "semi"
        assert fleet.pick((i,), "motorway", "", 0, 1)[0] == "truck"
        assert fleet.pick((i,), "service", "industrial", 0, 1)[0] == "truck"
        assert fleet.pick((i,), "motorway", "industrial", 1, 0)[0] == "bus"
        assert fleet.pick((i,), "motorway", "industrial", 0, 0)[0] != "semi"
        assert fleet.parked((i,))[0] != "semi"


def test_custom_scale_and_far(tmp_path, monkeypatch):
    monkeypatch.setattr(scene, "Fetcher", UrbanFetcher)
    monkeypatch.setattr(v.Fleet, "parked", lambda self, key: ("wagon", 0))
    for name, detail in (("car_wagon_1", "high"), ("car_wagon_1_far", "low")):
        mesh = v.build("wagon", 0, detail=detail)["paint"]
        pos, nrm, uv, col, idx = mesh.arrays()
        external = type(mesh)()
        external.add(pos * 100, nrm, idx, uv, col)
        write_glb(str(tmp_path / (name + ".glb")), [Node(name, [(external, 0)])], [Material(name)])
    out = tmp_path / "city.glb"
    scene.generate(
        scene.Options(
            lat=LAT,
            lon=LON,
            radius=200,
            output=str(out),
            resolution=3,
            models_dir=str(tmp_path),
            visual="ultra",
            parked_cars=True,
            instancing=True,
            download_textures=False,
            texture_size=128,
            trees=False,
            buildings=False,
            rules={"vehicles": {"model_scale": {"car_wagon_1": 0.01}}},
        )
    )
    doc = read_glb(out)
    counts = {}
    for node in doc["nodes"]:
        if node["name"].startswith("ParkedCars_wagon_1") and "mesh" in node:
            mesh = doc["meshes"][node["mesh"]]
            pos = doc["accessors"][mesh["primitives"][0]["attributes"]["POSITION"]]
            assert pos["max"][0] - pos["min"][0] == pytest.approx(4.65, abs=0.1)
            counts[node["name"].split("_")[-1]] = pos["count"]
    assert counts["near"] > counts["far"]


@pytest.mark.parametrize("kind", ["sedan", "wagon", "hatch", "pickup", "suv", "moto", "van", "truck", "semi"])
@pytest.mark.parametrize("detail", ["high", "ultra"])
def test_equipment_changes_geometry_without_extra_surfaces(kind, detail):
    plain = v.build(kind, 0, detail=detail)
    option = v.build(kind, 2, detail=detail)
    assert set(plain) == set(option)
    assert _all(plain).shape != _all(option).shape
    assert all(_winding_ok(m) for m in option.values())
    assert sum(m.triangle_count for m in option.values()) < 3400
    length, width = v.SIZES[kind]
    pos = _all(option)
    assert np.ptp(pos[:, 0]) == pytest.approx(length, abs=0.08)
    assert np.ptp(pos[:, 1]) <= width + 0.1
    assert pos[:, 2].min() == pytest.approx(0)
    assert pos[:, 2].max() == pytest.approx(v.HEIGHTS[kind], abs=0.06)
    assert np.array_equal(_all(v.build(kind, 0)), _all(v.build(kind, 2)))
