"""python examples/residential_metrics.py /path/to/output/*-{before,final}.glb"""

import json
from pathlib import Path
import struct
import sys


def metrics(path):
    with path.open("rb") as stream:
        stream.seek(12)
        length, kind = struct.unpack("<I4s", stream.read(8))
        assert kind == b"JSON"
        scene = json.loads(stream.read(length))
    stats = json.loads(path.with_suffix(".json").read_bytes())["stats"]
    primitives = [p for mesh in scene["meshes"] for p in mesh["primitives"]]

    def triangles(prefix):
        return sum(
            scene["accessors"][p["indices"]]["count"] // 3
            for mesh in scene["meshes"]
            if mesh["name"].startswith(prefix)
            for p in mesh["primitives"]
        )

    return dict(
        total=triangles(""),
        materials=len(scene["materials"]),
        primitives=len(primitives),
        buildings=triangles("Buildings"),
        details=triangles("Details"),
        trees=stats["trees"],
        cars=stats.get("parked_cars", 0),
        people=stats.get("pedestrians", 0),
    )


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(Path(name).stem, metrics(Path(name)))
