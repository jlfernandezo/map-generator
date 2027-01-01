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
