"""Compare first/ and repeat/ captures from two independent city builds."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

import numpy as np

from run import pixels, read, review, save


def geometry(path):
    """Compare MapGen's position/index buffer views independently of material ordering."""
    data = path.read_bytes()
    end = 20 + struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:end])
    signatures = {}
    pbr = set()
    for mesh in doc["meshes"]:
        digest = hashlib.sha256()
        for primitive in mesh["primitives"]:
            for index in (primitive["attributes"]["POSITION"], primitive["indices"]):
                view = doc["bufferViews"][doc["accessors"][index]["bufferView"]]
                start = end + 8 + view.get("byteOffset", 0)
                digest.update(data[start:start + view["byteLength"]])
            material = doc["materials"][primitive["material"]]
            if ("normalTexture" in material and "occlusionTexture" in material
                    and "metallicRoughnessTexture" in material["pbrMetallicRoughness"]):
                pbr.add(primitive["material"])
        signatures[mesh["name"]] = digest.hexdigest()
    return signatures, len(pbr)


def motion(folder):
    delta = np.abs(pixels(folder / "control0.png") - pixels(folder / "control12.png"))
    return dict(mae=float(delta.mean()), changed=float((delta.max(axis=2) > 20).mean()),
                any_change=float((delta.max(axis=2) > 0).mean()))


def compare(reference, candidate):
    plan = read(reference / "first/plan.json")
    problems, samples, signatures = [], [], []
    for folder in (reference, candidate):
        first, repeat = folder / "first", folder / "repeat"
        state = read(first / "state.json")
        if state["mode"] != "render" or read(first / "plan.json") != plan:
            raise ValueError("Expected matching rendered plans")
        if read(repeat / "plan.json") != plan:
            raise ValueError("Repeat plan changed")
        rerun = review(plan, read(repeat / "state.json"), repeat, first)
        problems.extend(f"{folder.name} repeat: {p}" for p in rerun["problems"])
        mesh, pbr = geometry(folder / "map.glb")
        signatures.append(mesh)
        control = motion(first)
        if not control["any_change"]:
            problems.append(f"{folder.name} frozen control")
        samples.append(dict(build=folder.name, pbr=pbr, triangles=state["triangles"],
                            cars=state["cars"], water=state["water"], control=control,
                            draws=[f["draws"] for f in state["frames"]],
                            cpu_ms=[f["cpu_ms"] for f in state["frames"]],
                            repeat=rerun["differences"], quality=read(folder / "map.json")["quality"]["findings"]))
    result = review(plan, state, candidate / "first", reference / "first")
    problems.extend(result["problems"])
    old, new = signatures
    changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    if changed != (["Water"] if plan["site"] == "val" else []):
        problems.append(f"unexpected geometry delta {changed}")
    a, b = samples
    if (b["pbr"] <= a["pbr"] if plan["site"] == "scl" else b["pbr"] != a["pbr"]):
        problems.append("unexpected PBR count")
    if a["quality"] != b["quality"]:
        problems.append("quality findings changed")
    if (reference / "track.csv").read_bytes() != (candidate / "track.csv").read_bytes():
        problems.append("rail profile changed")
    return dict(site=plan["site"], samples=samples, changed_meshes=changed,
                differences=result["differences"], problems=problems)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    report = compare(args.reference, args.candidate)
    save(args.candidate / "audit.json", report)
    print(report["site"], report["problems"])
    raise SystemExit(int(bool(report["problems"])))
