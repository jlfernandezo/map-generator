"""Offline MapGen → Godot regression check. See README.md for the review workflow."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image

from fixture import generate

HERE = Path(__file__).resolve().parent


def scenario():
    views = [dict(id="front", eye=[20, 6, 12], target=[20, 6, -12])]
    probes = []
    for t in (0, 2, 4):
        z = 42 - 10 * t
        eye = [0, 2.7, z]
        target = [0, 2.7, z - 40]
        views.append(dict(id=f"cab{t}", eye=eye, target=target, seconds=t, kmh=36))
        probes.append({"id": f"occlusion{t}", "mesh": "*", "from": eye, "to": target})
    for x in (-1.5, -0.75, 0, 0.75, 1.5):
        for y in (0.9, 2, 3, 4.4):
            probes.append({"id": f"clearance{x}_{y}", "mesh": "*", "from": [x, y, 55], "to": [x, y, -55]})
    for name, mesh, x in (("road", "Roads*", 0.2), ("left", "RailSteel*", -0.72),
                          ("right", "RailSteel*", 0.72)):
        probes.append({"id": name, "mesh": mesh, "from": [x, 5, 0.1], "to": [x, -1, 0.1],
                       "height": [0, 0.12]})
    return dict(seed=1, sun=[-50, 30, 0], views=views, probes=probes,
                grounded={"Buildings*": 0.1}, textures=["Buildings_0_0-col/0", "Roads-col/0", "Ballast-col/0"],
                limits=dict(cpu_ms=3, draws=50, triangles=20000, mae=3, changed=0.03))


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf8")


def inspect(godot, model, out, plan, mode, addon=None):
    if "site" in plan and not addon:
        raise ValueError("City replays require --addon")
    version = subprocess.check_output([godot, "--version"], text=True, timeout=15).strip()
    if not version.startswith("4.5.1.stable"):
        raise ValueError(f"Expected Godot 4.5.1 stable, got {version}")
    save(out / "plan.json", plan)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "project.godot").write_text("config_version=5\n")
        if addon:
            local = Path(tmp) / "addons/mapgen"
            shutil.copytree(addon, local)
            # Give legacy shaders the same controllable clock as Gerstner.
            path = local / "water.gdshader"
            source = path.read_text()
            if "TIME * drift" in source:
                source = source.replace("uniform float chop", "uniform float wave_time;\nuniform float chop")
                path.write_text(source.replace("TIME * drift", "wave_time * drift"))
        flags = ["--headless"] if mode == "check" else ["--rendering-method", "forward_plus",
                                                      "--resolution", "480x270", "--disable-vsync"]
        subprocess.run([godot, "--path", tmp, "--audio-driver", "Dummy", "--fixed-fps", "60", *flags,
                        "--script", HERE / "inspect_scene.gd", "--", model, out, mode], check=True, timeout=150)
    state = read(out / "state.json")
    state.update(version=version, mode=mode)
    save(out / "state.json", state)
    return state


def pixels(path):
    with Image.open(path) as image:
        if image.size != (480, 270):
            raise ValueError(f"Unexpected resolution: {path}")
        return np.array(image.convert("RGB"), dtype=np.int16)


def review(plan, state, out, baseline=None):
    limits = plan["limits"]
    problems = []
    differences = {}
    for p in plan["probes"]:
        hit = state["hits"].get(p["id"])
        if "height" in p:
            lo, hi = p["height"]
            if not hit or not lo <= hit["y"] <= hi:
                problems.append(f"{p['id']} crossing/surface: {hit}")
        elif hit:
            problems.append(f"{p['id']} blocked by {hit['mesh']}")
    for mesh, top in plan["grounded"].items():
        heights = state["bases"][mesh]
        if not heights or max(heights) > top:
            problems.append(f"floating or missing {mesh}: {heights}")
    for surface in plan["textures"]:
        if not state["textures"].get(surface):
            problems.append(f"missing texture {surface}")
    if not 0 < state["triangles"] <= limits["triangles"]:
        problems.append("triangle budget")
    if state["mode"] == "render":
        if state.get("renderer") != "forward_plus" or not state.get("device"):
            problems.append("Forward+ required")
        if [f["id"] for f in state["frames"]] != [v["id"] for v in plan["views"]]:
            problems.append("incomplete replay")
        if "site" in plan:
            frames = state["frames"]
            if not state.get("cars") or frames[0]["traffic"] == frames[-1]["traffic"]:
                problems.append("inactive traffic")
            if plan["site"] in ("val", "port") and not state.get("water"):
                problems.append("missing water shader")
            for frame, view in zip(frames, plan["views"]):
                if frame["tick"] != round(view["seconds"] * 60):
                    problems.append(f"{frame['id']} clock drift")
    old = {}
    if baseline:
        if read(baseline / "review.json")["problems"]:
            raise ValueError("Baseline has unresolved problems")
        ref = read(baseline / "state.json")
        if plan != read(baseline / "plan.json") or any(
                ref.get(k) != state.get(k) for k in ("mode", "version", "renderer", "device")):
            raise ValueError("Different scenario, mode, engine or device")
        old = {f["id"]: f for f in ref["frames"]}
        if state["triangles"] > ref["triangles"] * 1.10:
            problems.append("triangle growth")
        if "albedos" in ref and "albedos" in state:
            # Repartitioning may move a material to another node or slot.
            missing = {k for k, count in ref["albedos"].items() if state["albedos"].get(k, 0) < count}
        else:
            missing = ref["textures"].keys() - state["textures"].keys()
        if missing:
            problems.append(f"lost textures {sorted(missing)}")
    for frame in state["frames"]:
        name = frame["id"]
        if baseline and frame.get("traffic") != old[name].get("traffic"):
            problems.append(f"{name} traffic drift")
        rgb = pixels(out / (name + ".png"))
        if rgb.std(axis=(0, 1)).max() < 3:
            problems.append(f"{name} blank")
        for metric, slack in (("draws", 2), ("cpu_ms", 0.5)):
            cap = limits[metric]
            if baseline:
                cap = min(cap, old[name][metric] * 1.2 + slack)
            if not 0 < frame[metric] <= cap:
                problems.append(f"{name} {metric} outside (0, {cap}]")
        if baseline:
            delta = np.abs(rgb - pixels(baseline / (name + ".png")))
            mae = float(delta.mean())
            changed = float((delta.max(axis=2) > 20).mean())
            differences[name] = dict(mae=mae, changed=changed)
            Image.fromarray(np.minimum(delta * 4, 255).astype("uint8")).save(out / (name + "-diff.png"))
            if mae > limits["mae"] or changed > limits["changed"]:
                problems.append(f"{name} image review")
    return dict(problems=problems, differences=differences)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["check", "render"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--addon", type=Path, help="Trusted docs/godot/addons/mapgen checkout")
    parser.add_argument("--glb", type=Path)
    parser.add_argument("--godot", default=os.getenv("GODOT", "godot"))
    args = parser.parse_args()
    plan = read(args.plan) if args.plan else scenario()
    if not args.glb and plan["seed"] != 1:
        parser.error("The mapgen generate fixture uses seed 1. Supply --glb for another seed.")
    names = [v["id"] for v in plan["views"]]
    if not names or len(set(names)) != len(names) or any(not re.fullmatch(r"\w+", n) for n in names):
        parser.error("Supply unique alphanumeric view names")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    model = args.glb.resolve() if args.glb else out / "map.glb"
    if not args.glb:
        generate(model)
    state = inspect(args.godot, model, out, plan, args.mode, args.addon)
    result = review(plan, state, out, args.baseline)
    save(out / "review.json", result)
    print(json.dumps(result, indent=2))
    return int(bool(result["problems"]))


if __name__ == "__main__":
    raise SystemExit(main())
