import json
import shutil

import numpy as np
import pytest
from shapely.geometry import box

from mapgen import asset_library as assets, cli, scene, stations
from .test_mapgen import FakeFetcher, LAT, LON, read_glb


def test_catalog_complete_and_valid():
    manifest = json.loads((assets.ROOT / "manifest.json").read_text())
    assert set(manifest["models"]) == set(assets.TYPES.values()) == {p.stem for p in assets.ROOT.glob("*.glb")}
    for key in manifest["models"]:
        parts, row = assets.validate(assets.ROOT, key)
        assert parts[0][0].triangle_count == row["triangles"]


@pytest.mark.parametrize("fault", ["missing", "checksum", "bounds", "license", "animations", "triangles", "manifest"])
def test_rejected_assets_fall_back(tmp_path, fault):
    path = tmp_path / "bench.glb"
    shutil.copy(assets.ROOT / path.name, path)
    data = json.loads((assets.ROOT / "manifest.json").read_text())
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
    meta = json.loads(out.with_suffix(".json").read_text())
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
    meta = json.loads(out.with_suffix(".json").read_text())
    assert meta["stats"]["asset_library"]["bench"]["copies"] == 1
    assert meta["stats"]["platform_furniture"] >= 1
    assert meta["furniture"]["benches"][0][1] >= .9


@pytest.mark.parametrize("change", ["uv", "orm", "animation"])
def test_new_checksum_does_not_bypass_content_checks(tmp_path, change):
    import hashlib
    import struct

    data = json.loads((assets.ROOT / "manifest.json").read_text())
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
