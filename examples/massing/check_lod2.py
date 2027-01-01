"""Optional integration check for the CityJSON contract on a combined checkout."""

import struct, tempfile
from pathlib import Path
from examples.massing import export as ex
import json, numpy as np
from mapgen.geo import Projection

p = Projection(0, 9)
d = Path(tempfile.mkdtemp())
d.mkdir(exist_ok=True)
ex.HERE = d
ex.CASES["check"] = (0, 9)


def feature(i, tags, a, b):
    coords = [(a, 0), (b, 0), (b, 8), (a, 8), (a, 0)]
    return dict(
        type="way", id=i, tags=tags, geometry=[dict(zip(["lat", "lon"], p.to_geo(*pt))) for pt in coords]
    )


(d / "check.json").write_text(
    json.dumps(
        dict(
            elements=[
                feature(1, {"building": "commercial", "height": "7"}, 0, 10),
                feature(2, {"building:part": "yes", "height": "7"}, 0, 6),
                feature(3, {"building:part": "yes", "height": "4"}, 6, 10),
            ]
        )
    )
)
# Asymmetric measured step with vertical origin +103 m, two different roof planes.
profile = [(0, 0), (10, 0), (10, 3), (6, 3), (6, 6), (0, 6)]
xyz = [[x, y, z] for y in (0, 8) for x, z in profile]
rings = [list(range(6)), list(range(11, 5, -1))] + [
    [i, 6 + i, 6 + (i + 1) % 6, (i + 1) % 6] for i in range(6)
]
kinds = ["WallSurface"] * 2 + [
    "GroundSurface",
    "WallSurface",
    "RoofSurface",
    "WallSurface",
    "RoofSurface",
    "WallSurface",
]
geom = dict(
    type="Solid",
    lod="2.2",
    boundaries=[[[r] for r in rings]],
    semantics=dict(surfaces=[dict(type=k) for k in kinds], values=[list(range(len(kinds)))]),
)
(d / "step.json").write_text(
    json.dumps(
        dict(
            type="CityJSON",
            metadata=dict(referenceSystem="EPSG:25832"),
            vertices=(np.array(xyz) * 10).tolist(),
            transform=dict(scale=[0.1] * 3, translate=[500000, 0, 103]),
            CityObjects={"block": dict(type="Building", geometry=[geom])},
        )
    )
)
(d / "manifest.json").write_text(
    json.dumps(dict(file="step.json", url="https://example.org", source="test", license="CC0-1.0"))
)
samples = [[*p.to_geo(x, y), 6.4 if x < 6 else 3.5] for x in range(1, 10) if x != 6 for y in range(1, 8)]
(d / "rules.json").write_text(
    json.dumps(
        {
            "buildings": {
                "roof_observations": [dict(source="test", datum="roof_above_ground_m", samples=samples)]
            }
        }
    )
)
for name, flags, h in [
    ("osm", [], 7),
    ("survey", ["--rules", str(d / "rules.json")], 6.4),
    ("protected", ["--rules", str(d / "rules.json"), "--city-model", str(d / "manifest.json")], 6.4),
    ("city", ["--rules", str(d / "rules.json"), "--city-model", str(d / "manifest.json")], 6),
]:
    if name == "city":
        # The current importer intentionally protects multiple mapped building parts.
        # Verify an eligible single outline separately using the same CityJSON solid.
        path = d / "check.json"
        data = json.loads(path.read_text())
        data["elements"] = data["elements"][:1]
        path.write_text(json.dumps(data))
    r = ex.export("check", d / name, flags)
    assert r["stats"]["buildings"] == 1
    if name == "city":
        assert "massing" not in r["stats"] and r["city_model"]["matched"] == 1
    else:
        assert r["stats"]["massing"][0]["height_m"] == h
        if name == "protected":
            assert r["city_model"]["matched"] == 0
            assert r["city_model"]["objects"][0]["reason"] == "protected_or_clipped"
            assert (d / "survey/check.glb").read_bytes() == (d / "protected/check.glb").read_bytes()
    glb = (d / name / "check.glb").read_bytes()
    length = struct.unpack_from("<I", glb, 12)[0]
    doc = json.loads(glb[20 : 20 + length])
    heights = []
    for mesh in doc["meshes"]:
        if mesh["name"].startswith("Buildings_"):
            for prim in mesh["primitives"]:
                acc = doc["accessors"][prim["attributes"]["POSITION"]]
                buf = doc["bufferViews"][acc["bufferView"]]
                offset = 28 + length + buf.get("byteOffset", 0) + acc.get("byteOffset", 0)
                heights.extend(
                    np.ndarray(
                        (acc["count"], 3), "<f4", glb, offset, strides=(buf.get("byteStride", 12), 4)
                    )[:, 1]
                )
    assert np.isclose(max(heights), h)
    if name == "city":
        assert np.any(np.isclose(heights, 3))
    print(name, np.unique(heights), r.get("city_model"))
