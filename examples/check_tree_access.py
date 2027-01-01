"""Check exported path and graph against Godot's world triangles for the Padang sample."""

import json
import sys
from pathlib import Path

import numpy as np
import shapely as sh
from check_surfaces import below, surface
from check_trees import data, read


def load(root, suffix=""):
    return json.loads((root.parent / (root.name + suffix + ".json")).read_text())


def obstacles(root):
    obstacles = []
    for n, _, _, faces in data(root, False):
        if n.startswith(
            (
                "Barriers",
                "Benches",
                "Buildings",
                "BusShelter",
                "CityDetails",
                "Details",
                "Lamps",
                "PropColliders",
                "Sign",
                "WasteBins",
                "Tunnel",
                "Roads",
                "Platform",
                "FrontFences",
                "Walls",
            )
        ):
            obstacles.extend(below(faces, 2.5))
    return sh.STRtree(obstacles)


def check(before, root):
    meta = load(root)
    previous = load(before)
    assert previous["furniture"].get("traffic") == meta["furniture"].get("traffic")
    old = {tuple(t): e for t, e in zip(previous["trees"], previous["tree_evidence"])}
    current = {tuple(t): e for t, e in zip(meta["trees"], meta["tree_evidence"])}
    assert all(current.get(t) == evidence for t, evidence in old.items())
    graph = load(root, "_grafo")
    original = load(before, "_grafo")
    assert [e for e in graph["edges"] if e["car"]] == [
        e for e in original["edges"] if e["car"]
    ]
    audit = meta["tree_passages"]
    retained = {p["id"]: p for p in audit if p["reason"] == "lateral_route"}
    drawn = {
        e.get("id"): t
        for e, t in zip(meta["tree_evidence"], meta["trees"])
        if e["position"] == "inventory"
    }
    if root.name == "SGcsv":
        assert len(drawn) == 9 and set(retained) == {
            f"HT 2015-{i}" for i in range(263, 267)
        }
        for p in audit:
            assert (p["id"] in drawn) == (p["id"] in retained)
    if not retained:
        print(root.name, "No bypass. Vehicle edges unchanged.")
        return
    paving = surface(root)["Paths"]
    built = obstacles(root)
    for far in (False, True):
        near, _ = read(root, far)
        low = sh.STRtree(
            np.concatenate([below(np.concatenate(f), 2.5) for f in near.values()])
        )
        for ident, item in retained.items():
            site = sh.Point(item["position"])
            if ident in drawn:
                stem = drawn[ident]
                assert site.distance(sh.Point(stem[0], stem[2])) < 0.008
            edge = next(e for e in graph["edges"] if e["id"] == item["edge"])
            old = next(e for e in original["edges"] if e["id"] == item["edge"])
            assert edge["mapped_points"] == old["points"]
            route = next(
                r
                for r in meta["roads"]
                if r["id"] == item["way"] and "mapped_points" in r
            )
            metrics = []
            for row in (route, edge):
                points = row["points"]
                assert (
                    points[0] == row["mapped_points"][0]
                    and points[-1] == row["mapped_points"][-1]
                )
                new = [
                    (x, z)
                    for x, y, z in points
                    if [x, y, z] not in row["mapped_points"]
                ]
                assert len(new) % 4 == 0
                section = min(
                    (sh.LineString(new[i : i + 4]) for i in range(0, len(new), 4)),
                    key=lambda part: part.distance(site),
                )
                assert paving.covers(section)
                metrics.append(
                    [
                        section.distance(paving.boundary),
                        section.distance(built.geometries[built.nearest(section)]),
                        section.distance(low.geometries[low.nearest(section)]),
                    ]
                )
            gap = np.min(metrics, axis=0)
            print(
                ident,
                "far" if far else "near",
                "edge / fixtures+colliders / trees",
                np.round(gap, 4),
                "clear m",
                round(2 * min(gap), 4),
                flush=True,
            )
            assert min(gap) >= 0.60


if __name__ == "__main__":
    check(*map(Path, sys.argv[1:]))
