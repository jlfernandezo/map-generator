"""Compare a local candidate against a baseline and isolated snapshots without regenerating."""
import argparse
from pathlib import Path
import re

import numpy as np

from audit import geometry
from run import pixels, read, review, save


def evidence(pair):
    sha, directory = pair
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Pass a full commit SHA or local Git tree ID")
    root = Path(directory)
    revision = root / "revision"
    if revision.exists() and revision.read_text().strip() != sha:
        raise ValueError(f"Unexpected revision for {root}")
    folder = root / "first"
    state = read(folder / "state.json")
    if state["mode"] != "render":
        raise ValueError("Matrix needs rendered frames")
    meshes, pbr = geometry(root / "map.glb")
    findings = read(root / "map.json")["quality"]["findings"]
    summary = dict(sha=sha, triangles=state["triangles"], pbr=pbr, cars=state["cars"],
                   draws=[f["draws"] for f in state["frames"]],
                   cpu_ms=[f["cpu_ms"] for f in state["frames"]])
    return folder, state, meshes, findings, summary


def compare(baseline, isolated, candidate):
    if len({p[0] for p in [baseline, *isolated, candidate]}) != len(isolated) + 2:
        raise ValueError("Each snapshot must have a distinct revision")
    base, reference, original, quality, headline = evidence(baseline)
    plan = read(base / "plan.json")
    names = [f["id"] for f in reference["frames"]]
    rgb = {n: pixels(base / (n + ".png")) for n in names}
    changes = {n: np.zeros(img.shape[:2], bool) for n, img in rgb.items()}
    observed = {}
    rows = []
    for pair in [*isolated, candidate]:
        folder, state, meshes, findings, row = evidence(pair)
        if read(folder / "plan.json") != plan:
            raise ValueError(f"Camera plan changed in {folder}")
        result = review(plan, state, folder, base)
        delta = {k: meshes.get(k) for k in meshes.keys() | original.keys() if meshes.get(k) != original.get(k)}
        row.update(result, meshes=sorted(delta), new_findings=[f for f in findings if f not in quality],
                   removed_findings=[f for f in quality if f not in findings],
                   same_track=(folder.parent / "track.csv").read_bytes() == (base.parent / "track.csv").read_bytes())
        for name in names:
            changed = np.abs(rgb[name] - pixels(folder / (name + ".png"))).max(axis=2) > 20
            if pair == candidate:
                row["differences"][name]["outside_isolated_px"] = int((changed & ~changes[name]).sum())
            else:
                changes[name] |= changed
        if pair == candidate:
            row["novel_meshes"] = sorted(k for k, v in delta.items() if v not in observed.get(k, set()))
            row["missing_changes"] = sorted(observed.keys() - delta.keys())
        else:
            for key, value in delta.items():
                observed.setdefault(key, set()).add(value)
            rows.append(row)
    return dict(site=plan["site"], device=reference["device"], godot=reference["version"],
                baseline=headline, prior_findings=quality, isolated=rows, candidate=row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "isolated", "candidate"):
        parser.add_argument("--" + name, nargs=2, required=True, metavar=("SHA", "DIR"),
                            action="append" if name == "isolated" else "store")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = compare(args.baseline, args.isolated, args.candidate)
    save(args.output, report)
    print(report["site"], report["candidate"]["problems"])
