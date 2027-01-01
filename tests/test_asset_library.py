import json
import shutil

import numpy as np
import pytest
from shapely.geometry import box

from mapgen import asset_library as assets, cli, scene, stations
from .test_mapgen import FakeFetcher, LAT, LON, read_glb


def test_catalog_complete_and_valid():
    manifest = json.loads((assets.ROOT / "manifest.json").read_text(encoding="utf8"))
    assert set(manifest["models"]) == set(assets.TYPES.values()) == {p.stem for p in assets.ROOT.glob("*.glb") if not p.stem.endswith("_far")}
    for key in manifest["models"]:
        parts, row = assets.validate(assets.ROOT, key)
        far, _ = assets.validate(assets.ROOT, key, far=True)
        assert far[0][0].triangle_count <= 160
        assert parts[0][0].triangle_count == row["triangles"]


@pytest.mark.parametrize("fault", ["missing", "checksum", "bounds", "license", "animations", "triangles", "manifest"])
def test_rejected_assets_fall_back(tmp_path, fault):
    path = tmp_path / "bench.glb"
    shutil.copy(assets.ROOT / path.name, path)
    data = json.loads((assets.ROOT / "manifest.json").read_text(encoding="utf8"))
    if fault == "missing":
        path.unlink()
    elif fault == "checksum":
        path.write_bytes(path.read_bytes()[:-4])
    elif fault == "manifest":
        data = None
    else:
        data["models"]["bench"][fault] = {"bounds": [[0, 0, 0], [1, 1, 1]], "license": "unknown",
                                         "animations": ["walk"], "triangles": 10}[fault]
    (tmp_path / "manifest.json").write_text(json.dumps(data))
    library = assets.Library([], tmp_path)
    assert library.select("bench", 1) is None
    assert library.notes and not library.used and library.remaining == assets.BUDGET


def test_budget_and_context():
    library = assets.Library([])
    assert library.select("lamp_street", 1) is None
    assert library.select("lamp_park", 60)
    assert library.select("lamp_heritage", 10) is None
    assert library.select("bench", 2)
    assert library.used["lamp_park"]["copies"] == 60
    assert library.used["bench"]["generic"]


def test_station_furniture_requires_clear_surface():
    xy = np.array([[0., 0.], [1.9, 0.], [4., 0.], [8., 0.]])
    platforms = [(box(-2, -2, 2, 2), lambda x, y: x * .01 + .9, {}),
                 (box(3, -2, 5, 2), lambda x, y: x * 0 + 5, {}),
                 (box(7, -2, 9, 2), lambda x, y: x * 0 + .9, {"layer": "1"})]
    z = stations.platform_seats(platforms, xy, np.zeros(4), (-.8, .8, -.2, .2), np.zeros(4))
    assert z == pytest.approx([.908, 0., 0., 0.])


@pytest.mark.parametrize("mode", ["high", "own", "disabled", "medium"])
def test_generate_cli(tmp_path, monkeypatch, mode):
    monkeypatch.setattr(scene, "Fetcher", FakeFetcher)
    out = tmp_path / "map.glb"
    args = ["generate", str(LAT), str(LON), "-r", "160", "-o", str(out), "--flat", "--no-trees",
            "--no-buildings", "--no-photos", "--no-download-textures", "--texture-size", "128",
            "--visual", "medium" if mode == "medium" else "high"]
    if mode == "own":
        shutil.copy(assets.ROOT / "bench.glb", tmp_path)
        args += ["--models", str(tmp_path)]
    elif mode == "disabled":
        rules = tmp_path / "rules.json"
        rules.write_text('{"asset_library": false}')
        args += ["--rules", str(rules)]
    assert cli.main(args) == 0
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf8"))
    assert meta["furniture"]["benches"]
    assert ("bench" in meta["stats"].get("asset_library", {})) == (mode == "high")
    names = [m["name"] for m in read_glb(out)["materials"]]
    assert any("modular_street_seating" in n for n in names) == (mode in ("high", "own"))


def test_generated_station_bench(tmp_path, monkeypatch):
    from .test_mapgen import _square, _node

    data = {"elements": [
        {"type": "way", "id": 1, "tags": {"railway": "rail"},
         "geometry": [_node(LAT, LON - .001), _node(LAT, LON + .001)]},
        {"type": "way", "id": 2, "tags": {"railway": "platform"},
         "geometry": _square(LAT + .00002, LON - .00005, .0001)},
        {"type": "node", "id": 3, "tags": {"amenity": "bench"}, "lat": LAT + .00007, "lon": LON},
    ]}
    monkeypatch.setattr(scene, "fetch_osm", lambda *args, **kwargs: data)
    out = tmp_path / "station.glb"
    assert cli.main(["generate", str(LAT), str(LON), "-r", "35", "-o", str(out), "--flat", "--offline",
                     "--no-trees", "--no-buildings", "--no-download-textures", "--texture-size", "128",
                     "--visual", "ultra"]) == 0
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf8"))
    assert meta["stats"]["asset_library"]["bench"]["copies"] == 1
    assert meta["stats"]["platform_furniture"] >= 1
    assert meta["furniture"]["benches"][0][1] >= .9


@pytest.mark.parametrize("change", ["uv", "orm", "animation"])
def test_new_checksum_does_not_bypass_content_checks(tmp_path, change):
    import hashlib
    import struct

    data = json.loads((assets.ROOT / "manifest.json").read_text(encoding="utf8"))
    raw = (assets.ROOT / "bench.glb").read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20:20 + size])
    if change == "uv":
        del doc["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
    elif change == "orm":
        doc["materials"][0]["occlusionTexture"]["index"] = 1
    else:
        doc["animations"] = [{"name": "spin"}]
    chunk = json.dumps(doc).encode()
    chunk += b" " * (-len(chunk) % 4)
    body = chunk + raw[20 + size:]
    new = struct.pack("<4sIII4s", b"glTF", 2, len(body) + 20, len(chunk), b"JSON") + body
    (tmp_path / "bench.glb").write_bytes(new)
    data["models"]["bench"]["sha256"] = hashlib.sha256(new).hexdigest()
    (tmp_path / "manifest.json").write_text(json.dumps(data))
    library = assets.Library([], tmp_path)
    assert library.select("bench", 1) is None
    assert library.notes and "SHA-256" not in library.notes[0]


def test_distance_budget_and_shared_texture():
    lib = assets.Library([])
    assert lib.select("lamp_park", 1)
    assert lib.select("lamp_heritage", 1)
    assert lib.budget()["texture_bytes_estimate"] == assets.TEXTURE_BYTES
    lib.far_remaining = 89
    assert lib.select("waste_bin", 1) is None
    lib.far_remaining = assets.FAR_BUDGET
    lib.texture_remaining = 0
    assert lib.select("planter", 1) is None
    assert lib.remaining == assets.BUDGET - 3600


def test_missing_far_rejects_entire_pair(tmp_path):
    for name in ("manifest.json", "bench.glb"):
        shutil.copy(assets.ROOT / name, tmp_path)
    lib = assets.Library([], tmp_path)
    assert lib.select("bench", 1) is None
    assert not lib.used and not lib.far and "bench_far" in lib.notes[0]


@pytest.mark.parametrize("instancing", [True, False])
def test_sector_pairs_have_matching_placements_and_no_distance_gap(tmp_path, instancing):
    from mapgen.gltf import Node, write_glb

    lib = assets.Library([])
    rows = np.array([[x, 0., 0., .3, 1., 1.] for x in (0, 5, 8, 65, 67, 105)])
    (mesh, mat), = lib.select("bench", len(rows))
    materials = [mat]
    lib.bind("bench", 0, materials, 1.)
    nodes = list(lib.levels([Node("Benches", [(mesh, 0)], rows)], instancing))
    assert len(nodes) == 8
    np.testing.assert_array_equal(np.vstack([n.instances for n in nodes[::2]]), rows)
    for near, far in zip(nodes[::2], nodes[1::2]):
        assert np.array_equal(near.instances, far.instances)
        assert np.ptp(near.instances[:, 0]) <= 18
        assert near.extras["mapgen_range"] == far.extras["mapgen_range_begin"] == 28
        assert not far.extras["mapgen_shadow"] and far.extras["mapgen_range"] > 28
        assert far.primitives[0][0].triangle_count < mesh.triangle_count / 8
    out = tmp_path / "pairs.glb"
    write_glb(str(out), nodes, materials, instancing=instancing)
    doc = read_glb(out)
    assert len(doc["nodes"]) == len(nodes)
    assert len(doc["images"]) == (4 if mat.normal_image else 2)
    if instancing:
        assert len({m["primitives"][0]["indices"] for m in doc["meshes"]}) == 2


def test_osm_pillar_planter_and_backless_bench(tmp_path, monkeypatch):
    features = [{"emergency": "fire_hydrant", "fire_hydrant:type": "pillar"},
                {"emergency": "fire_hydrant", "fire_hydrant:type": "underground"},
                {"man_made": "planter", "length": "1.3"},
                {"amenity": "bench", "backrest": "no"}, {"amenity": "bench"}]
    data = {"elements": [dict(type="node", id=i+1, lat=LAT, lon=LON + (i-2)*.00005, tags=tags)
                         for i, tags in enumerate(features)]}
    monkeypatch.setattr(scene, "fetch_osm", lambda *args, **kwargs: data)
    out = tmp_path / "items.glb"
    assert cli.main(["generate", str(LAT), str(LON), "-r", "35", "-o", str(out), "--flat", "--offline",
                     "--no-trees", "--no-buildings", "--no-download-textures", "--texture-size", "128",
                     "--instancing", "--visual", "high"]) == 0
    meta = json.loads(out.with_suffix(".json").read_text(encoding="utf8"))
    used = meta["stats"]["asset_library"]
    assert all(used[k]["copies"] == 1 for k in ("bench_simple", "bench", "hydrant", "planter_long"))
    assert len(meta["furniture"]["benches"]) == 2
    assert meta["stats"]["asset_budget"]["far_triangles"] == sum(v["far_triangles"] * v["copies"] for v in used.values())
    assert len([n for n in read_glb(out)["nodes"] if "mapgen_prop" in n.get("extras", {})]) == 2 * len(used)
