"""Opt-in integration tests. The input GLB is never edited in place."""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from run import read, review, scenario


def damaged_copy(src, dst):
    data = src.read_bytes()
    end = 20 + struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:end])
    nodes = {node["name"]: node for node in doc["nodes"]}
    building = nodes["Buildings_0_0-col"]
    building["translation"] = [-20, 2, 23]
    nodes["Roads-col"]["translation"] = [0, 1, 0]
    surface = doc["meshes"][building["mesh"]]["primitives"][0]
    del doc["materials"][surface["material"]]["pbrMetallicRoughness"]["baseColorTexture"]
    chunk = json.dumps(doc).encode()
    chunk += b" " * (-len(chunk) % 4)
    size = 20 + len(chunk) + len(data) - end
    dst.write_bytes(data[:8] + struct.pack("<II", size, len(chunk)) + b"JSON" + chunk + data[end:])


def run(mode, out, *args, expected=0):
    cmd = [sys.executable, Path(__file__).with_name("run.py"), mode, out, *args]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=200)
    assert result.returncode == expected, result.stdout + result.stderr
    return read(out / "review.json")


@pytest.mark.parametrize("mode", ["check", pytest.param("render", marks=pytest.mark.skipif(
    not os.getenv("QA_RENDER"), reason="requires Vulkan and a display"))])
def test_real_replay(tmp_path, mode):
    base = tmp_path / "base"
    assert not run(mode, base)["problems"]
    bad = tmp_path / "bad.glb"
    damaged_copy(base / "map.glb", bad)
    result = run(mode, tmp_path / "mutation", "--glb", bad, "--baseline", base, expected=1)
    for key in ["clearance", "occlusion", "road", "floating", "missing texture"]:
        assert any(key in problem for problem in result["problems"]), result
    if mode == "render":
        assert any("image review" in p for p in result["problems"])
        state = read(base / "state.json")
        state["frames"][0].update(draws=100, cpu_ms=10)
        flags = review(scenario(), state, base)["problems"]
        assert all(any(k in p for p in flags) for k in ("draws", "cpu_ms"))
    assert not run(mode, tmp_path / "clean", "--baseline", base)["problems"]


def test_city_plan_on_grade(tmp_path):
    from replay import route

    track = tmp_path / "track.csv"
    track.write_text("0,0,0,-100\n100,0,1,0\n200,0,2,100\n")
    plan = route(track, "scl")
    views = [v for v in plan["views"] if "kmh" in v]
    assert [v["kmh"] for v in views] == [0, 30, 60]
    assert [v["eye"][2] for v in views] == [-50, -25, 50]
    assert [v["eye"][1] for v in views] == pytest.approx([2.8, 3.05, 3.8])
    assert len(plan["probes"]) == 93


def test_unmasked_controls(tmp_path):
    """Optional negative controls on real, already rendered frames."""
    import shutil
    from PIL import Image, ImageOps
    from run import pixels

    if not os.getenv("QA_CITIES"):
        pytest.skip("set QA_CITIES to compare_cities.sh output")
    for name in ("1accaee-val", "3f16788-scl"):
        base = Path(os.environ["QA_CITIES"]) / name / "first"
        out = tmp_path / name
        shutil.copytree(base, out)
        plan = read(out / "plan.json")
        state = read(out / "state.json")
        assert not review(plan, state, out, base)["problems"]
        path = out / "control0.png"
        if name.endswith("scl"):
            # A desynchronised clock would be a false visual regression.
            shutil.copyfile(out / "control12.png", path)
            assert "control0 image review" in review(plan, state, out, base)["problems"]
        image = Image.fromarray(pixels(base / path.name).astype("uint8"))
        # Cover the moving sea or road with a local defect, only in the temporary copy.
        box = (0, 145, 110, 210) if name.endswith("val") else (170, 145, 280, 210)
        image.paste(ImageOps.invert(image.crop(box)), box)
        image.save(path)
        assert "control0 image review" in review(plan, state, out, base)["problems"]


def test_material_repartition_and_loss(tmp_path):
    from run import save

    plan = scenario()
    plan.update(probes=[], textures=[], grounded={})
    state = dict(mode="check", frames=[], triangles=1, textures={"Harbour/0": 256},
                 albedos={"ShipPaint": 1})
    save(tmp_path / "state.json", state)
    save(tmp_path / "plan.json", plan)
    save(tmp_path / "review.json", {"problems": []})
    state["textures"] = {"PortEquipment/1": 256}
    assert not review(plan, state, tmp_path, tmp_path)["problems"]
    state["albedos"] = {"Other": 1}
    assert review(plan, state, tmp_path, tmp_path)["problems"] == ["lost textures ['ShipPaint']"]
