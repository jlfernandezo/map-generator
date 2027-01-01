"""Generate controlled street GLBs for side-by-side review, in local metres."""

import sys
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Polygon, box

from mapgen import gltf, layers, streets
from mapgen.osm import Feature
from mapgen.rules import load_rules
from mapgen.terrain import HeightField


def sample(case):
    x, y = np.meshgrid(np.arange(-48, 49, 2), np.arange(-48, 49, 2))
    z = (
        0.28 * np.cos(x / 2.7) * np.cos(y / 3.5) + x * 0.04
        if case == 1
        else np.zeros_like(x, dtype=float)
    )
    hf = HeightField(-48, -48, 2, 2, z)
    rules = load_rules(
        overrides={"decals": {"enabled": False}, "bus_lanes": {"colour": "red"}}
    )
    features = []

    def add(points, **tags):
        features.append(Feature("road", LineString(points), tags, len(features) + 1))

    main = {
        "highway": "primary",
        "oneway": "yes",
        "lanes": "3",
        "bus:lanes": "yes|yes|designated",
        "sidewalk": "both",
    }
    if case == 0:
        for a, b in zip(
            [(-47, -11), (-13, -11), (10, 10)], [(-13, -11), (10, 10), (47, 10)]
        ):
            add([a, b], **main)
    elif case == 1:
        add([(-47, -5), (47, 5)], **main)
    elif case == 2:
        add(
            [(-47, -6), (-6, -6), (9, 4), (47, 4)],
            highway="secondary",
            sidewalk="separate",
            cycleway="lane",
        )
        for dy in (-7, 7):
            add(
                [(-47, -6 + dy), (-6, -6 + dy), (9, 4 + dy), (47, 4 + dy)],
                highway="footway",
                footway="sidewalk",
                width="2",
            )
    else:
        add([(-47, 0), (0, 0), (47, 0)], **main)
        add([(0, -47), (0, 0), (0, 47)], highway="residential")
    out = streets.build_streets(
        features, hf, box(-48, -48, 48, 48), rules, [], Polygon(), 8
    )
    return out, hf


def export(folder, case):
    st, hf = sample(case)
    ground = layers.build_terrain(
        hf, layers.Chunk(0, 0, -48, -48, 48, 48, 0), 0, 48, 0, 48
    )
    mats = []
    nodes = []
    for name, mesh, color in [
        ("Grass", ground, (0.15, 0.34, 0.075)),
        ("Roads", st.meshes["Roads"], (0.12, 0.135, 0.155)),
        ("Sidewalks", st.meshes["Sidewalks"], (0.66, 0.63, 0.56)),
        ("ColouredLanes", st.meshes["ColouredLanes"], (1, 1, 1)),
        ("Markings", st.meshes["Markings"], (1, 1, 1)),
    ]:
        if not mesh.empty:
            nodes.append(gltf.Node(name, [(mesh, len(mats))]))
            mats.append(gltf.Material(name, color=(*color, 1)))
    gltf.write_glb(str(folder / f"{case}.glb"), nodes, mats)
    print(
        case,
        round(st.sidewalks.area, 2),
        [(n, m.triangle_count) for n, m in st.meshes.items() if not m.empty],
    )


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir(exist_ok=True, parents=True)
    for index in range(4):
        export(output, index)
