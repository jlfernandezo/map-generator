"""Compare two directories produced by the CLI and render.gd."""
import hashlib
import io
import json
import struct
import sys
from pathlib import Path

from PIL import Image


def measure(path):
    with path.open("rb") as stream:
        stream.seek(12)
        size, kind = struct.unpack("<II", stream.read(8))
        assert kind == 0x4E4F534A
        doc = json.loads(stream.read(size))
        stream.read(8)
        base = stream.tell()
        geometry = hashlib.sha256()
        for mesh in doc["meshes"]:
            if mesh.get("name", "").startswith(("Terrain_", "GroundFade_")):
                continue
            for prim in mesh["primitives"]:
                for key in (prim["attributes"]["POSITION"], prim["indices"]):
                    view = doc["bufferViews"][doc["accessors"][key]["bufferView"]]
                    stream.seek(base + view.get("byteOffset", 0))
                    geometry.update(stream.read(view["byteLength"]))
        pixels = 0
        for index in {entry["bufferView"] for entry in doc["images"]}:
            view = doc["bufferViews"][index]
            stream.seek(base + view.get("byteOffset", 0))
            with Image.open(io.BytesIO(stream.read(view["byteLength"]))) as image:
                pixels += image.width * image.height
    stats = json.loads(path.with_suffix(".json").read_text())["stats"]
    lines = path.with_suffix(".vk").read_text().splitlines()
    calls = [line.split()[2] for line in lines if line.startswith("METRICS ")]
    assert len(calls) == (5 if path.stem.startswith("lon") else 3)
    return geometry.digest(), (stats["triangles"], f"{path.stat().st_size/1e6:.2f}",
            f"{pixels * 4 * 4/3 / 2**20:.1f}", "/".join(calls))


if __name__ == "__main__":
    before, after = map(Path, sys.argv[1:])
    print("| Ciudad / perfil | Triángulos | GLB MB | Texturas MiB | Draw calls por vista |")
    print("|---|---:|---:|---:|---:|")
    for location in ("val", "lon"):
        for level in ("low", "high", "ultra"):
            name = location + level
            graph = name + "_grafo.json"
            assert (before / graph).read_bytes() == (after / graph).read_bytes()
            rows = [measure(folder / (name + ".glb")) for folder in (before, after)]
            assert rows[0][0] == rows[1][0], f"Non-terrain geometry changed in {name}"
            rows = [row[1] for row in rows]
            print(f"| {location} {level} |", " | ".join(f"{a} → {b}" for a, b in zip(*rows)), "|")
