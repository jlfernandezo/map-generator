"""Cielo y bruma: nubes y niebla de distancia según clima, estación, ciudad, valle, mar y altura."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np

from mapgen import atmosphere, cli
from mapgen.gltf import MeshBuilder, Node, Material, write_glb
from mapgen.rules import load_rules

RULES = load_rules()


def _describe(code="temperate", **kw):
    args = dict(lat=-33.4, lon=-70.6, elevation=500.0, climate_code=code, rules=RULES)
    args.update({k: kw.pop(k) for k in list(kw) if k in args})
    return atmosphere.describe(args.pop("lat"), args.pop("lon"), args.pop("elevation"), args.pop("climate_code"), args.pop("rules"), **kw)


def test_deterministic_and_complete():
    a, b = _describe("mediterranean", urban=True, built_fraction=0.3), _describe("mediterranean", urban=True, built_fraction=0.3)
    assert a == b
    assert set(a) >= {"clouds", "haze", "latitude", "seed", "why"}
    assert 0.0 <= a["clouds"]["coverage"] <= 1.0 and a["clouds"]["kind"] in atmosphere_kinds()
    fog = a["haze"]["depth_fog"]
    assert 0.5 <= fog["max"] <= 0.85 and fog["end_m"] > 0 and 0.4 < fog["curve"] <= 1.2
    assert _describe("mediterranean", lat=-33.0)["seed"] != a["seed"]  # otro lugar, otro cielo


def atmosphere_kinds():
    return {"cumulus", "stratus", "cirrus"}


def test_seasons_follow_the_climate_and_hemisphere():
    # Mediterráneo del hemisferio sur: llueve en julio, seco en enero.
    assert atmosphere.wetness(-33.0, 7, "mediterranean") > 0.9 > 0.1 > atmosphere.wetness(-33.0, 1, "mediterranean")
    # Sabana: llueve en el verano local.
    assert atmosphere.wetness(-15.0, 1, "tropical_dry") > 0.9 and atmosphere.wetness(15.0, 1, "tropical_dry") < 0.1
    assert atmosphere.wetness(-33.0, 0, "temperate") == 0.5  # sin mes: promedio
    wet = _describe("mediterranean", rules=load_rules(overrides={"atmosphere": {"month": 7}}))
    dry = _describe("mediterranean", rules=load_rules(overrides={"atmosphere": {"month": 1}}))
    assert wet["clouds"]["coverage"] > dry["clouds"]["coverage"] + 0.3
    assert wet["clouds"]["kind"] == "stratus" and dry["clouds"]["kind"] == "cirrus"
    assert atmosphere.declination(6) > 20 and atmosphere.declination(12) < -20 and atmosphere.declination(0) == 0.0
    assert wet["sun_declination"] > 15


def test_haze_by_city_valley_coast_dust_and_altitude():
    rural = _describe("mediterranean")["haze"]
    city = _describe("mediterranean", urban=True, built_fraction=0.35, mean_height=30.0)["haze"]
    smog = _describe("mediterranean", urban=True, built_fraction=0.35, mean_height=30.0, enclosed=1.0)["haze"]
    assert rural["visibility_m"] > city["visibility_m"] > smog["visibility_m"]
    assert smog["depth_fog"]["max"] > rural["depth_fog"]["max"]
    coast = _describe("temperate", coast=True)["haze"]
    inland = _describe("temperate")["haze"]
    assert coast["visibility_m"] < inland["visibility_m"] and coast["humidity"] >= 0.75
    desert = _describe("arid_hot")["haze"]["colour"]
    assert desert[0] > desert[2] + 0.05  # polvo: ocre, no azul
    assert _describe("alpine", elevation=3000.0)["haze"]["visibility_m"] > _describe("alpine", elevation=0.0)["haze"]["visibility_m"]
    assert _describe("temperate", urban=False, built_fraction=0.9)["haze"]["city"] == 0.0


def test_rules_turn_each_part_off():
    assert "clouds" not in _describe(rules=load_rules(overrides={"atmosphere": {"clouds": False}}))
    assert "haze" not in _describe(rules=load_rules(overrides={"atmosphere": {"haze": False}}))
    assert _describe(rules=load_rules(overrides={"atmosphere": {"enabled": False}})) is None


def test_basin_sees_surrounding_hills():
    n, step = 31, 1000.0
    jj, ii = np.mgrid[0:n, 0:n]
    r = np.hypot(ii - 15, jj - 15) * step
    bowl = np.where(r > 6000, 1200.0, 0.0)
    assert atmosphere.basin(bowl, step, 0.0) == 1.0
    assert atmosphere.basin(np.zeros((n, n)), step, 0.0) == 0.0
    half = np.where((ii > 15) & (r > 6000), 1200.0, 0.0)  # cerros solo al este
    assert 0.3 < atmosphere.basin(half, step, 0.0) < 0.7


def test_glb_keeps_the_data_only_node(tmp_path: Path):
    data = _describe("temperate")
    mesh = MeshBuilder()
    mesh.add([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [0, 0, 1], [0, 1, 2], None, [1, 1, 1])
    out = tmp_path / "m.glb"
    write_glb(str(out), [Node("Ground", [(mesh, 0)]), atmosphere.node(data)], [Material("Ground")])
    blob = out.read_bytes()
    doc = json.loads(blob[20 : 20 + struct.unpack("<I", blob[12:16])[0]])
    found = [n for n in doc["nodes"] if n["name"] == atmosphere.NODE]
    assert found and "mesh" not in found[0] and found[0]["extras"][atmosphere.KEY]["haze"] == data["haze"]
    # Un nodo vacío sin datos sigue sin escribirse.
    write_glb(str(out), [Node("Ground", [(mesh, 0)]), Node("Empty")], [Material("Ground")])
    blob = out.read_bytes()
    doc = json.loads(blob[20 : 20 + struct.unpack("<I", blob[12:16])[0]])
    assert [n["name"] for n in doc["nodes"]] == ["Ground"]


def test_cli_flags():
    parser = argparse.ArgumentParser()
    cli._add_generate(parser.add_subparsers(dest="command"))
    plain = cli.options_from_args(parser.parse_args(["generate", "--", "-33.4", "-70.6"]))
    assert not (plain.rules or {}).get("atmosphere")
    opts = cli.options_from_args(parser.parse_args(["generate", "--sin-nubes", "--mes", "7", "--no-flatten", "--", "-33.4", "-70.6"]))
    assert opts.rules["atmosphere"] == {"clouds": False, "month": 7}
    assert opts.rules["terrain"]["flatten"]["enabled"] is False
    assert cli.options_from_args(parser.parse_args(["generate", "--no-haze", "--", "-33.4", "-70.6"])).rules["atmosphere"] == {"haze": False}


def test_godot_script_reads_the_map():
    text = (Path(__file__).parents[1] / "docs/godot/addons/mapgen/mapgen_environment.gd").read_text(encoding="utf-8")
    for needle in ("MapgenAtmosphere", "mapgen_atmosphere", "map_atmosphere", "FOG_MODE_DEPTH", "shader_type sky", "@export var clouds"):
        assert needle in text
